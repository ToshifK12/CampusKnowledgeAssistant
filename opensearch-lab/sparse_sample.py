"""Experiment B: approved v2-distill substitute, one local sparse ingestion/query test."""
import argparse
import copy
import json
import math
import time
from datetime import datetime, timezone

from ingest_openai_sample import LAB, request
from index_docs import MAPPING

MODEL_NAME = 'amazon/neural-sparse/opensearch-neural-sparse-encoding-v2-distill'
STATE = LAB / '.cache/experiment_b_state.json'
INDEX = 'campus-lab-sparse-v2-distill-v1'
PIPELINE = 'campus-lab-sparse-v2-distill-ingest-v1'
SOURCE = 'campus-lab-chunks-v1'


def save(state):
    STATE.parent.mkdir(parents=True,exist_ok=True)
    STATE.write_text(json.dumps(state,indent=2)+'\n')


def wait(task_id):
    deadline=time.monotonic()+600
    last=None
    while time.monotonic()<deadline:
        task=request('GET',f'/_plugins/_ml/tasks/{task_id}')
        if task.get('state')!=last:
            last=task.get('state');print('Local model task:',last,flush=True)
        if last=='COMPLETED':return task
        if last in ('FAILED','COMPLETED_WITH_ERROR','CANCELLED'):
            # Only this local-model task, not connector data.
            raise RuntimeError('Local sparse model task failed: '+str(task.get('error','unknown error'))[:1000])
        time.sleep(3)
    raise RuntimeError('Model task is still pending; check its ID before retrying.')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--deploy-sample',action='store_true')
    args=parser.parse_args()
    if not args.deploy_sample:
        print('Preview: roughly 269 MB model download; local CPU/memory use; zero OpenAI calls.')
        print('Registers/deploys v2-distill, creates a NEW sparse index, tests one source passage.')
        return
    state=json.loads(STATE.read_text()) if STATE.exists() else {}
    # The one-node lab has no dedicated ML node. Preserve memory/disk circuit breakers.
    request('PUT','/_cluster/settings',{'persistent':{'plugins.ml_commons.only_run_on_ml_node':False}})
    if 'model_id' not in state:
        if 'register_task_id' not in state:
            result=request('POST','/_plugins/_ml/models/_register',{
                'name':MODEL_NAME,'version':'1.0.0','model_format':'TORCH_SCRIPT'})
            state['register_task_id']=result['task_id'];save(state)
        task=wait(state['register_task_id'])
        state['model_id']=task['model_id'];save(state)
    model_id=state['model_id']
    if request('GET',f'/_plugins/_ml/models/{model_id}').get('model_state')!='DEPLOYED':
        if 'deploy_task_id' not in state:
            state['deploy_task_id']=request('POST',f'/_plugins/_ml/models/{model_id}/_deploy')['task_id'];save(state)
        wait(state['deploy_task_id'])
    print('Sparse model deployed.',flush=True)
    request('PUT',f'/_ingest/pipeline/{PIPELINE}',{
        'description':'Experiment B. Approved v2-distill substitute for asym-v1.',
        'processors':[{'sparse_encoding':{'model_id':model_id,'field_map':{'text':'sparse_embedding'},
                                          'prune_type':'max_ratio','prune_ratio':0.1}}]})
    import requests
    exists=requests.head('http://127.0.0.1:9200/'+INDEX,timeout=10)
    if exists.status_code==404:
        mapping=copy.deepcopy(MAPPING)
        mapping['settings']['index'].pop('knn')
        mapping['settings']['index']['default_pipeline']=PIPELINE
        mapping['mappings']['properties'].pop('embedding')
        mapping['mappings']['properties']['sparse_embedding']={'type':'rank_features'}
        request('PUT',f'/{INDEX}',mapping)
    elif not exists.ok:raise RuntimeError('Target index existence check failed.')
    source=request('GET',f'/{SOURCE}/_doc/469')['_source']
    document={k:v for k,v in source.items() if k!='embedding'}
    existing=requests.get(f'http://127.0.0.1:9200/{INDEX}/_doc/469',timeout=10)
    if existing.status_code==404:
        request('PUT',f'/{INDEX}/_doc/469?pipeline={PIPELINE}&refresh=true',document)
    elif not existing.ok:raise RuntimeError('Sample existence check failed.')
    stored=request('GET',f'/{INDEX}/_doc/469')['_source']
    vector=stored['sparse_embedding']
    if not vector or not all(isinstance(v,(int,float)) and math.isfinite(v) and v>0 for v in vector.values()):
        raise RuntimeError('Invalid stored sparse vector.')
    if {k:v for k,v in stored.items() if k!='sparse_embedding'}!=document:
        raise RuntimeError('Sample metadata changed.')
    question='Which earlier programming classes do I need before Computer and Digital Hardware?'
    result=request('POST',f'/{INDEX}/_search',{'size':5,'_source':['chunk_id','source_file','page','text'],
        'query':{'neural_sparse':{'sparse_embedding':{'query_text':question,'model_id':model_id}}}})
    if not result['hits']['hits']:raise RuntimeError('Sparse query returned no sample match.')
    report={'experiment':'B: one-passage local sparse sample','completed_at_utc':datetime.now(timezone.utc).isoformat(),
            'requested_model':'opensearch-neural-sparse-encoding-asym-v1',
            'actual_model':MODEL_NAME,'substitution_user_approved':True,'model_version':'1.0.0',
            'index':INDEX,'chunk_id':469,'page':source['page'],'source_file':source['source_file'],
            'ingest_processor':'sparse_encoding','query_type':'neural_sparse',
            'prune_type':'max_ratio','prune_ratio':0.1,'stored_terms':len(vector),
            'top_weighted_terms':sorted(vector.items(),key=lambda x:x[1],reverse=True)[:10],
            'query':question,'returned_chunk_ids':[h['_source']['chunk_id'] for h in result['hits']['hits']],
            'index_count':request('GET',f'/{INDEX}/_count')['count'],
            'paid_api_calls':0,'full_ingestion_completed':False,
            'limitation':'Single-document mechanics test only, not retrieval quality evaluation. Model may truncate long passages.'}
    (LAB/'experiment_b_sample.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))


if __name__=='__main__':
    try:main()
    except (RuntimeError,ValueError,KeyError) as exc:raise SystemExit(str(exc)) from None
