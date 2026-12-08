"""Generate/cache Experiment C's 30 prompted query embeddings locally."""
import hashlib
import json
import math
import time
from datetime import datetime, timezone

from dense_cpu import DenseCPU, MODEL, REVISION, QUERY_PROMPT, LAB

CACHE=LAB/'.cache/experiment_c_queries.json'


def valid(vector):
    return (isinstance(vector,list) and len(vector)==2048 and
            all(type(v) in (int,float) and math.isfinite(v) for v in vector) and
            abs(sum(v*v for v in vector)-1)<1e-3)


def save(data):
    temp=CACHE.with_suffix('.tmp');temp.write_text(json.dumps(data)+'\n');temp.replace(CACHE)


def main():
    questions=LAB/'eval_questions.json'
    rows=json.loads(questions.read_text())['questions']
    dataset_hash=hashlib.sha256(questions.read_bytes()).hexdigest()
    if CACHE.exists():
        cache=json.loads(CACHE.read_text())
        if (cache['model']!=MODEL or cache['revision']!=REVISION or cache['query_prompt']!=QUERY_PROMPT or
            cache['dataset_sha256']!=dataset_hash):raise ValueError('Query cache provenance mismatch.')
    else:
        cache={'model':MODEL,'revision':REVISION,'query_prompt':QUERY_PROMPT,
               'dataset_sha256':dataset_hash,'queries':{}}
    bench=LAB/'.cache/experiment_c_benchmark_vectors.json'
    if bench.exists():
        data=json.loads(bench.read_text())
        if data['model']==MODEL and data['revision']==REVISION:
            for row in rows:
                if row['question']==data['query']['text'] and row['id'] not in cache['queries']:
                    cache['queries'][row['id']]={'text':row['question'],'embedding':data['query']['embedding'],
                                                'origin':'reused prompted benchmark query'}
    CACHE.parent.mkdir(parents=True,exist_ok=True);save(cache)
    model=None;new=0;started=time.perf_counter()
    for number,row in enumerate(rows,1):
        entry=cache['queries'].get(row['id'])
        if entry:
            if entry['text']!=row['question'] or not valid(entry['embedding']):raise ValueError('Invalid cached query.')
            print(f"{number}/30 {row['id']} reused.",flush=True);continue
        if model is None:
            print('Loading CPU model for prompted query embeddings.',flush=True);model=DenseCPU()
        t=time.perf_counter();vector,tokens=model.encode(row['question'],query=True)
        cache['queries'][row['id']]={'text':row['question'],'embedding':vector,'model_tokens':tokens,
                                    'seconds':time.perf_counter()-t,'origin':'local CPU prompted query'}
        if not valid(vector):raise ValueError('Invalid generated query.')
        save(cache);new+=1
        print(f"{number}/30 {row['id']} encoded locally.",flush=True)
    report={'completed_at_utc':datetime.now(timezone.utc).isoformat(),'dataset_sha256':dataset_hash,
            'model':MODEL,'revision':REVISION,'dimensions':2048,'query_prompt':QUERY_PROMPT,
            'new_queries_this_run':new,'cached_queries_reused':len(rows)-new,'queries':len(rows),
            'elapsed_seconds':time.perf_counter()-started,'paid_api_calls':0}
    (LAB/'experiment_c_query_preparation.json').write_text(json.dumps(report,indent=2)+'\n')
    print('All query vectors ready. No paid calls or index writes.',flush=True)


if __name__=='__main__':main()
