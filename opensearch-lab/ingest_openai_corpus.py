"""Complete Experiment A in its new index; skip already embedded passages."""
import argparse
import hashlib
import json
import math
from datetime import datetime, timezone

import requests
from ingest_openai_sample import (BASE, LAB, SOURCE_INDEX, TARGET_INDEX, PIPELINE, STATE, request)


def read_index(index):
    response = request('POST', f'/{index}/_search?scroll=1m',
                       {'size':200, 'sort':['_doc'], 'query':{'match_all':{}}})
    documents = {}; scroll_id = response.get('_scroll_id')
    try:
        while response['hits']['hits']:
            for hit in response['hits']['hits']:
                documents[hit['_id']] = hit['_source']
            response = request('POST','/_search/scroll',{'scroll':'1m','scroll_id':scroll_id})
            scroll_id = response.get('_scroll_id',scroll_id)
    finally:
        if scroll_id: request('DELETE','/_search/scroll',{'scroll_id':[scroll_id]})
    return documents


def fingerprint(documents):
    return hashlib.sha256(json.dumps(documents,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def without_vector(document):
    return {k:v for k,v in document.items() if k!='embedding'}


def valid_vector(vector):
    return (isinstance(vector,list) and len(vector)==1536 and
            all(isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x) for x in vector)
            and any(vector))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write',action='store_true',help='Generate paid embeddings for missing passages.')
    args=parser.parse_args()
    source=read_index(SOURCE_INDEX); target=read_index(TARGET_INDEX)
    if len(source)!=967:raise ValueError('Source differs from the expected 967-passage snapshot; review first.')
    original_hash=fingerprint(source)
    if set(target)-set(source):raise ValueError('New index has unknown IDs; refusing to delete or overwrite them.')
    for identifier,doc in target.items():
        if without_vector(doc)!=without_vector(source[identifier]) or not valid_vector(doc.get('embedding')):
            raise ValueError('An existing target passage differs or has an invalid vector; review before continuing.')
    pending=[identifier for identifier in source if identifier not in target]
    print(f'Source: {len(source)}. Already embedded: {len(target)}. Remaining paid passage embeddings: {len(pending)}.',flush=True)
    if not args.write:
        print('Preview only; no settings or documents changed and no paid requests made.')
        return
    state=json.loads(STATE.read_text())
    pipeline={'description':'Experiment A. OpenAI embeddings generated during ingestion in batches of 16.',
              'processors':[{'text_embedding':{'model_id':state['model_id'],
                              'field_map':{'text':'embedding'},'batch_size':16}}]}
    request('PUT',f'/_ingest/pipeline/{PIPELINE}',pipeline)
    written=0
    for offset in range(0,len(pending),64):
        batch=pending[offset:offset+64];lines=[]
        for identifier in batch:
            lines.append(json.dumps({'create':{'_index':TARGET_INDEX,'_id':identifier}}))
            doc=without_vector(source[identifier]); assert 'embedding' not in doc
            lines.append(json.dumps(doc))
        response=requests.post(BASE+'/_bulk',params={'pipeline':PIPELINE},
            data='\n'.join(lines)+'\n',headers={'Content-Type':'application/x-ndjson'},timeout=(10,180))
        if not response.ok:raise RuntimeError(f'Bulk request failed (HTTP {response.status_code}); inspect target before rerunning.')
        result=response.json()
        failures=[item['create']['_id'] for item in result['items'] if item['create']['status']>=300]
        written+=len(batch)-len(failures)
        print(f'Newly indexed {written}/{len(pending)} passages.',flush=True)
        if failures:
            raise RuntimeError(f'Bulk item failures for IDs {failures}; partial progress remains, no automatic retries.')
    request('POST',f'/{TARGET_INDEX}/_refresh')
    final=read_index(TARGET_INDEX);source_after=read_index(SOURCE_INDEX)
    if fingerprint(source_after)!=original_hash:raise RuntimeError('Original index snapshot changed; investigate.')
    if set(source)!=set(final):raise RuntimeError('Final passage IDs do not match the original snapshot.')
    for identifier,doc in final.items():
        if without_vector(doc)!=without_vector(source[identifier]) or not valid_vector(doc.get('embedding')):
            raise RuntimeError('Final passage/vector verification failed.')
    report={'experiment':'A: full OpenSearch embed-at-ingest',
            'completed_at_utc':datetime.now(timezone.utc).isoformat(),
            'source_index':SOURCE_INDEX,'target_index':TARGET_INDEX,
            'source_count':len(source),'target_count':len(final),
            'new_passage_embeddings_this_run':written,'existing_passages_skipped':len(target),
            'model':'text-embedding-3-small','dimensions':1536,
            'ingest_processor':'text_embedding','processor_batch_size':16,
            'original_index_fingerprint_before':original_hash,
            'original_index_fingerprint_after':fingerprint(source_after),
            'all_text_and_metadata_match':True,'all_vectors_valid':True,
            'python_supplied_vectors':False,'postgres_accessed':False}
    (LAB/'experiment_a_ingestion.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))


if __name__=='__main__':
    try:main()
    except (ValueError,RuntimeError,KeyError) as exc:raise SystemExit(str(exc)) from None
    except requests.RequestException:raise SystemExit('Network failure; partial target progress may exist. No automatic retry.') from None
