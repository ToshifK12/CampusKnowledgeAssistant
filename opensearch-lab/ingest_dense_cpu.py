"""Resumable Experiment C CPU ingestion. Writes only its new lab index/cache."""
import argparse
import hashlib
import json
import math
import os
import time
from datetime import datetime, timezone

import requests
from dense_cpu import DenseCPU, MODEL, REVISION, LAB

BASE='http://127.0.0.1:9200'
SOURCE='campus-lab-chunks-v1'
TARGET='campus-lab-neural-embed-v1'
CACHE=LAB/'.cache/experiment_c_documents'
PROGRESS=LAB/'.cache/experiment_c_progress.json'


def call(method,path,body=None):
    r=requests.request(method,BASE+path,json=body,timeout=(10,90))
    if not r.ok:raise RuntimeError(f'Local OpenSearch request failed HTTP {r.status_code}; progress is resumable.')
    return r.json()


def scan(index):
    r=call('POST',f'/{index}/_search?scroll=1m',{'size':200,'sort':['_doc'],'query':{'match_all':{}}})
    sid=r.get('_scroll_id');docs={}
    try:
        while r['hits']['hits']:
            for hit in r['hits']['hits']:docs[hit['_id']]=hit['_source']
            r=call('POST','/_search/scroll',{'scroll':'1m','scroll_id':sid});sid=r.get('_scroll_id',sid)
    finally:
        if sid:call('DELETE','/_search/scroll',{'scroll_id':[sid]})
    return docs


def digest(doc):
    return hashlib.sha256(json.dumps(doc,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def text_hash(doc):
    return hashlib.sha256(doc['text'].encode()).hexdigest()


def metadata(doc):
    return {k:v for k,v in doc.items() if k!='embedding'}


def valid(vector):
    return (isinstance(vector,list) and len(vector)==2048 and
            all(type(v) in (float,int) and math.isfinite(v) for v in vector) and
            abs(sum(v*v for v in vector)-1)<1e-3)


def atomic_json(path,data):
    temporary=path.with_suffix('.tmp')
    temporary.write_text(json.dumps(data)+'\n');temporary.replace(path)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--write',action='store_true',help='Run potentially multi-hour local inference and index new vectors.')
    args=p.parse_args()
    source=scan(SOURCE)
    if len(source)!=967:raise ValueError('Expected the original 967-passage snapshot.')
    before=digest(source)
    h=requests.head(BASE+'/'+TARGET,timeout=10)
    if h.ok:target=scan(TARGET)
    elif h.status_code==404:target={}
    else:raise RuntimeError('Cannot inspect new index.')
    if set(target)-set(source):raise ValueError('Unexpected target IDs; no deletion or overwrite permitted.')
    for identifier,doc in target.items():
        if metadata(doc)!=metadata(source[identifier]) or not valid(doc.get('embedding')):
            raise ValueError('Existing target data differs from source; review before continuing.')
    pending=[identifier for identifier in source if identifier not in target]
    print(f'Original passages: {len(source)}. Already indexed: {len(target)}. Remaining: {len(pending)}.',flush=True)
    if not args.write:
        print('Preview only: no model load, index creation, or embedding work.');return
    CACHE.mkdir(parents=True,exist_ok=True)
    bench=LAB/'.cache/experiment_c_benchmark_vectors.json'
    if bench.exists():
        data=json.loads(bench.read_text())
        if data['model']!=MODEL or data['revision']!=REVISION:raise ValueError('Benchmark model revision differs.')
        for identifier,entry in data['documents'].items():
            path=CACHE/(identifier+'.json')
            if not path.exists():atomic_json(path,{**entry,'model':MODEL,'revision':REVISION})
    if h.status_code==404:
        call('PUT','/'+TARGET,{'settings':{'index':{'knn':True,'number_of_shards':1,'number_of_replicas':0}},
            'mappings':{'dynamic':'strict','properties':{
                'chunk_id':{'type':'long'},'document_id':{'type':'long'},'page':{'type':'integer'},
                'text':{'type':'text','similarity':'BM25'},'title':{'type':'text'},
                'url':{'type':'keyword'},'source_file':{'type':'keyword'},
                'embedding':{'type':'knn_vector','dimension':2048,
                    'method':{'name':'hnsw','engine':'lucene','space_type':'cosinesimil'}}}}})
    started=time.perf_counter();model=None;generated=0;reused=0
    state={'status':'running','pid':os.getpid(),'started_at_utc':datetime.now(timezone.utc).isoformat(),
           'model':MODEL,'revision':REVISION,'target_index':TARGET,'source_count':len(source),
           'completed_count':len(target),'remaining_count':len(pending),'generated_this_run':0,
           'reused_this_run':0,'source_fingerprint':before}
    atomic_json(PROGRESS,state)
    try:
        for number,identifier in enumerate(pending,1):
            doc=source[identifier];path=CACHE/(identifier+'.json')
            if path.exists():
                entry=json.loads(path.read_text())
                if (entry.get('model')!=MODEL or entry.get('revision')!=REVISION or
                    entry['text_sha256']!=text_hash(doc) or not valid(entry['embedding'])):
                    raise ValueError('Cached embedding does not match source/model.')
                vector=entry['embedding'];reused+=1
            else:
                if model is None:
                    print('Loading pinned dense model on CPU.',flush=True);model=DenseCPU()
                vector,tokens=model.encode(doc['text'])
                atomic_json(path,{'model':MODEL,'revision':REVISION,'text_sha256':text_hash(doc),
                                  'embedding':vector,'tokens':tokens})
                generated+=1
            if not valid(vector):raise ValueError('Embedding validation failed.')
            call('PUT',f'/{TARGET}/_create/{identifier}',{**metadata(doc),'embedding':vector})
            state.update(completed_count=len(target)+number,remaining_count=len(pending)-number,
                         generated_this_run=generated,reused_this_run=reused,
                         elapsed_seconds=time.perf_counter()-started,last_chunk_id=int(identifier))
            atomic_json(PROGRESS,state)
            print(f"Indexed {state['completed_count']}/967 (generated {generated}, cached {reused}).",flush=True)
        call('POST',f'/{TARGET}/_refresh')
        final=scan(TARGET)
        if set(final)!=set(source):raise RuntimeError('Final IDs do not match source.')
        for identifier,doc in final.items():
            if metadata(doc)!=metadata(source[identifier]) or not valid(doc.get('embedding')):
                raise RuntimeError('Final vector/metadata check failed.')
        after=digest(scan(SOURCE))
        if before!=after:raise RuntimeError('Original snapshot changed; investigate before evaluating.')
        state.update(status='completed',completed_at_utc=datetime.now(timezone.utc).isoformat(),
                     source_fingerprint_after=after,all_vectors_valid=True,all_text_and_metadata_match=True,
                     dimensions=2048,paid_api_calls=0,postgres_accessed=False,
                     full_ingestion_completed=True,elapsed_seconds=time.perf_counter()-started)
        atomic_json(PROGRESS,state)
        (LAB/'experiment_c_ingestion.json').write_text(json.dumps(state,indent=2)+'\n')
        print('Full ingestion and integrity checks completed.',flush=True)
    except BaseException as exc:
        state.update(status='interrupted' if isinstance(exc,KeyboardInterrupt) else 'failed',
                     error_type=type(exc).__name__,elapsed_seconds=time.perf_counter()-started)
        atomic_json(PROGRESS,state)
        raise


if __name__=='__main__':main()
