"""Fill the approved substitute sparse index; no paid embedding services."""
import argparse
import json
import math
from datetime import datetime, timezone

import requests
from ingest_openai_sample import BASE, LAB, request
from ingest_openai_corpus import read_index, fingerprint
from sparse_sample import INDEX, PIPELINE, SOURCE, STATE, MODEL_NAME


def without_vector(doc):
    return {k:v for k,v in doc.items() if k not in ('embedding','sparse_embedding')}


def valid_sparse(vector):
    return (isinstance(vector,dict) and bool(vector) and
            all(isinstance(k,str) and type(v) in (float,int) and math.isfinite(v) and v>0
                for k,v in vector.items()))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write',action='store_true')
    args=parser.parse_args()
    source=read_index(SOURCE);target=read_index(INDEX)
    if len(source)!=967:raise ValueError('Unexpected source snapshot; review before ingestion.')
    original_hash=fingerprint(source)
    if set(target)-set(source):raise ValueError('Unknown target IDs; refusing to change existing passages.')
    for identifier,doc in target.items():
        if without_vector(doc)!=without_vector(source[identifier]) or not valid_sparse(doc.get('sparse_embedding')):
            raise ValueError('Existing sparse passage does not match its source; review it.')
    pending=[identifier for identifier in source if identifier not in target]
    print(f'Source: {len(source)}. Already sparse-encoded: {len(target)}. Remaining: {len(pending)}.',flush=True)
    if not args.write:
        print('Preview only. Full ingestion uses local CPU, no OpenAI calls.')
        return
    state=json.loads(STATE.read_text())
    if request('GET',f"/_plugins/_ml/models/{state['model_id']}").get('model_state')!='DEPLOYED':
        raise ValueError('Sparse model is not deployed; run the sample setup first.')
    # Keep model batch size 1 to limit inference memory on the 8 GB Mac.
    request('PUT',f'/_ingest/pipeline/{PIPELINE}',{
        'description':'Experiment B. Approved v2-distill substitute, small local inference batches.',
        'processors':[{'sparse_encoding':{'model_id':state['model_id'],'field_map':{'text':'sparse_embedding'},
                                          'prune_type':'max_ratio','prune_ratio':0.1,'batch_size':1}}]})
    written=0
    for offset in range(0,len(pending),4):
        batch=pending[offset:offset+4];lines=[]
        for identifier in batch:
            lines.append(json.dumps({'create':{'_index':INDEX,'_id':identifier}}))
            lines.append(json.dumps(without_vector(source[identifier])))
        response=requests.post(BASE+'/_bulk',params={'pipeline':PIPELINE},data='\n'.join(lines)+'\n',
                               headers={'Content-Type':'application/x-ndjson'},timeout=(10,180))
        if not response.ok:raise RuntimeError(f'Bulk failed HTTP {response.status_code}; partial progress remains.')
        result=response.json()
        failures=[i['create']['_id'] for i in result['items'] if i['create']['status']>=300]
        written+=len(batch)-len(failures)
        if failures:raise RuntimeError(f'Sparse inference failed for IDs {failures}; no automatic retry.')
        if written%32==0 or written==len(pending):print(f'Sparse-encoded {written}/{len(pending)} new passages.',flush=True)
    request('POST',f'/{INDEX}/_refresh')
    final=read_index(INDEX);after=read_index(SOURCE)
    if fingerprint(after)!=original_hash:raise RuntimeError('Original index snapshot changed; investigate.')
    if set(final)!=set(source):raise RuntimeError('Sparse corpus IDs differ from source.')
    for identifier,doc in final.items():
        if without_vector(doc)!=without_vector(source[identifier]) or not valid_sparse(doc.get('sparse_embedding')):
            raise RuntimeError('Sparse corpus verification failed.')
    sizes=[len(doc['sparse_embedding']) for doc in final.values()]
    report={'experiment':'B: full sparse corpus with approved substitute',
            'completed_at_utc':datetime.now(timezone.utc).isoformat(),
            'requested_model':'opensearch-neural-sparse-encoding-asym-v1','actual_model':MODEL_NAME,'version':'1.0.0',
            'source_index':SOURCE,'sparse_index':INDEX,'source_count':len(source),'sparse_count':len(final),
            'new_passages_this_run':written,'existing_passages_skipped':len(target),
            'min_sparse_terms':min(sizes),'max_sparse_terms':max(sizes),'mean_sparse_terms':sum(sizes)/len(sizes),
            'all_text_and_metadata_match':True,'all_sparse_vectors_valid':True,
            'source_fingerprint_before':original_hash,'source_fingerprint_after':fingerprint(after),
            'prune_type':'max_ratio','prune_ratio':0.1,'processor_batch_size':1,'paid_api_calls':0,
            'postgres_accessed':False,'limitation':'Sparse-model tokenizer may truncate long existing chunks. No re-chunking applied; truncation counts not measured.'}
    (LAB/'experiment_b_ingestion.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))


if __name__=='__main__':
    try:main()
    except (ValueError,RuntimeError,KeyError) as exc:raise SystemExit(str(exc)) from None
    except requests.RequestException:raise SystemExit('Network failure. Partial sparse progress may remain; preview before retry.') from None
