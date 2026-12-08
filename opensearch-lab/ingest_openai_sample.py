"""Experiment A: OpenSearch embeds exactly one copied passage; no full ingestion."""
import argparse
import copy
import hashlib
import json
import os
import time
from pathlib import Path

import requests
from dotenv import dotenv_values
from index_docs import MAPPING

LAB = Path(__file__).resolve().parent
BASE = 'http://127.0.0.1:9200'
SOURCE_INDEX = 'campus-lab-chunks-v1'
TARGET_INDEX = 'campus-lab-ingest-openai-v1'
PIPELINE = 'campus-lab-openai-text-embedding-v1'
STATE = LAB / '.cache' / 'experiment_a_state.json'
RESULT = LAB / 'experiment_a_sample.json'


def request(method, path, body=None):
    response = requests.request(method, BASE + path, json=body, timeout=(10, 90))
    if not response.ok:
        # No body/credential logging: connector responses may contain sensitive details.
        try:
            error_type = response.json().get('error', {})
            error_type = error_type.get('type', 'request_error') if isinstance(error_type, dict) else 'request_error'
        except ValueError:
            error_type = 'request_error'
        raise RuntimeError(f'OpenSearch HTTP {response.status_code}: {error_type}; operation stopped.')
    return response.json()


def save_state(state):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, indent=2)+'\n')


def wait_task(task_id):
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        task = request('GET', f'/_plugins/_ml/tasks/{task_id}')
        if task['state'] == 'COMPLETED':
            return task
        if task['state'] in ('FAILED', 'COMPLETED_WITH_ERROR', 'CANCELLED'):
            raise RuntimeError('ML task failed. No error payload printed to avoid exposing connector data.')
        time.sleep(2)
    raise RuntimeError('ML task wait timed out. Do not blindly retry an embedding request.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write-sample', action='store_true', help='Create connector/model/pipeline and embed one passage (paid).')
    args = parser.parse_args()
    if not args.write_sample:
        print('Preview: --write-sample configures ML Commons and embeds chunk 467 into a NEW index.')
        print('One paid passage embedding; source index and PostgreSQL remain unchanged.')
        return
    config = {**dotenv_values(LAB.parent / '.env'), **dotenv_values(LAB / '.env'), **os.environ}
    key = config.get('OPENAI_API_KEY', '').strip()
    if not key:
        raise ValueError('Missing OPENAI_API_KEY in local environment configuration.')
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    baseline = request('GET', f'/{SOURCE_INDEX}/_count')['count']
    source = request('GET', f'/{SOURCE_INDEX}/_doc/467')['_source']
    fingerprint = hashlib.sha256(source['text'].encode()).hexdigest()
    # This setting changes only the isolated lab cluster, trusting one exact endpoint.
    request('PUT', '/_cluster/settings', {'persistent': {
        'plugins.ml_commons.trusted_connector_endpoints_regex': [r'^https://api\.openai\.com/v1/embeddings$'],
    }})
    if 'connector_id' not in state:
        connector = {
            'name': 'campus-lab-openai-embedding', 'description': 'Experiment A. Key supplied from dotenv at runtime',
            'version': 1, 'protocol': 'http',
            'parameters': {'model': 'text-embedding-3-small'},
            'credential': {'openAI_key': key},
            'client_config': {'max_retry_times': 0, 'connection_timeout': 10000, 'read_timeout': 60000},
            'actions': [{
                'action_type':'predict', 'method':'POST', 'url':'https://api.openai.com/v1/embeddings',
                'headers': {'Authorization': 'Bearer ${credential.openAI_key}', 'Content-Type':'application/json'},
                'request_body': '{"input": ${parameters.input}, "model": "${parameters.model}", "dimensions": 1536, "encoding_format": "float"}',
                'pre_process_function': 'connector.pre_process.openai.embedding',
                'post_process_function': 'connector.post_process.openai.embedding',
            }],
        }
        state['connector_id'] = request('POST','/_plugins/_ml/connectors/_create', connector)['connector_id']
        save_state(state)
        print('Created OpenAI connector; credential values were not written to source or state files.',flush=True)
    if 'model_id' not in state:
        result = request('POST','/_plugins/_ml/models/_register', {
            'name':'campus-lab-openai-text-embedding-3-small','function_name':'remote',
            'description':'Experiment A embed-at-ingest','connector_id':state['connector_id']})
        if 'task_id' in result and 'model_id' not in result:
            result = wait_task(result['task_id'])
        state['model_id'] = result['model_id']; save_state(state)
    model_id = state['model_id']
    model = request('GET',f'/_plugins/_ml/models/{model_id}')
    if model.get('model_state') != 'DEPLOYED':
        deployment = request('POST',f'/_plugins/_ml/models/{model_id}/_deploy')
        if 'task_id' in deployment: wait_task(deployment['task_id'])
    print('Remote model registered/deployed; no local model weights downloaded.',flush=True)
    request('PUT',f'/_ingest/pipeline/{PIPELINE}', {
        'description':'Experiment A: OpenSearch generates embeddings during ingestion',
        'processors':[{'text_embedding':{'model_id':model_id,'field_map':{'text':'embedding'},'batch_size':1}}]})
    exists = requests.head(BASE+'/'+TARGET_INDEX,timeout=10)
    if exists.status_code == 404:
        mapping = copy.deepcopy(MAPPING)
        mapping['settings']['index']['default_pipeline'] = PIPELINE
        request('PUT',f'/{TARGET_INDEX}',mapping)
    elif not exists.ok:
        raise RuntimeError('Could not inspect the target lab index.')
    existing = requests.get(BASE+f'/{TARGET_INDEX}/_doc/467',timeout=10)
    if existing.ok:
        print('Sample already exists; refusing to trigger another paid embedding.')
        return
    if existing.status_code != 404:raise RuntimeError('Sample existence check failed.')
    document = {field:value for field,value in source.items() if field != 'embedding'}
    assert 'embedding' not in document
    print('Sending passage text WITHOUT a vector; ingest pipeline will request one paid embedding.',flush=True)
    request('PUT',f'/{TARGET_INDEX}/_doc/467?pipeline={PIPELINE}&refresh=true',document)
    stored = request('GET',f'/{TARGET_INDEX}/_doc/467')['_source']
    vector = stored['embedding']
    if len(vector)!=1536:raise RuntimeError('Unexpected stored embedding length.')
    if stored['text']!=source['text']:raise RuntimeError('Text changed during ingestion.')
    after = request('GET',f'/{SOURCE_INDEX}/_count')['count']
    if after != baseline:raise RuntimeError('Source index count changed; investigate before proceeding.')
    report = {'experiment':'A: one-passage embed-at-ingest sample','source_index':SOURCE_INDEX,
              'new_index':TARGET_INDEX,'pipeline':PIPELINE,'chunk_id':467,'source_file':source['source_file'],
              'page':source['page'],'text_sha256':fingerprint,'embedding_dimensions':len(vector),
              'vector_supplied_by_python':False,'source_index_count_before':baseline,
              'source_index_count_after':after,'target_index_count':request('GET',f'/{TARGET_INDEX}/_count')['count'],
              'full_ingestion_completed':False,'model':'text-embedding-3-small'}
    RESULT.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))


if __name__=='__main__':
    try: main()
    except (ValueError,KeyError,RuntimeError) as exc:raise SystemExit(str(exc)) from None
    except requests.RequestException:raise SystemExit('Network failure; check state before retrying a paid sample.') from None
