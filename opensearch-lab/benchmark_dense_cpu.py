"""Download/load Experiment C and time five documents plus one prompted query. No index writes."""
import hashlib
import json
import resource
import statistics
import time
from datetime import datetime, timezone
from pathlib import Path

import requests
from dense_cpu import DenseCPU, MODEL, REVISION, QUERY_PROMPT, LAB


def main():
    documents=[]
    for chunk_id in [469,467,985,993,73]:
        response=requests.get(f'http://127.0.0.1:9200/campus-lab-chunks-v1/_doc/{chunk_id}',timeout=20)
        response.raise_for_status();documents.append(response.json()['_source'])
    started=time.perf_counter()
    print('Downloading/loading pinned model on CPU (roughly 2.4 GB of weights).',flush=True)
    model=DenseCPU()
    load_seconds=time.perf_counter()-started
    print(f'Model loaded in {load_seconds:.1f}s. Warming up...',flush=True)
    model.encode('A short CPU warm-up passage.')
    samples=[];cache={}
    for doc in documents:
        start=time.perf_counter();vector,tokens=model.encode(doc['text']);seconds=time.perf_counter()-start
        samples.append({'chunk_id':doc['chunk_id'],'tokens':tokens,'seconds':seconds,
                        'text_sha256':hashlib.sha256(doc['text'].encode()).hexdigest()})
        cache[str(doc['chunk_id'])]={'text_sha256':samples[-1]['text_sha256'],'embedding':vector}
        print(f"Chunk {doc['chunk_id']}: {tokens} tokens, {seconds:.2f}s, {len(vector)} dimensions.",flush=True)
    question='What is the prerequisite for CSCI 161?'
    start=time.perf_counter();query_vector,query_tokens=model.encode(question,query=True);query_seconds=time.perf_counter()-start
    seconds=[s['seconds'] for s in samples]
    report={'experiment':'C: CPU feasibility benchmark only','completed_at_utc':datetime.now(timezone.utc).isoformat(),
            'model':MODEL,'revision':REVISION,'parameter_count':model.parameter_count,'device':'cpu',
            'dtype':'float32','threads':4,'dimensions':2048,'query_prompt':QUERY_PROMPT,
            'pooling':'masked mean','projection':'published 1024-to-2048 projection','normalized':True,
            'load_and_download_seconds':load_seconds,'samples':samples,'query_tokens':query_tokens,
            'query_seconds':query_seconds,'median_document_seconds':statistics.median(seconds),
            'mean_document_seconds':statistics.mean(seconds),'estimated_967_seconds_using_sample_mean':967*statistics.mean(seconds),
            'estimated_range_967_seconds_using_sample_min_max':[967*min(seconds),967*max(seconds)],
            'peak_process_rss_bytes':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            'index_created':False,'full_ingestion_completed':False,'paid_api_calls':0,
            'limitations':'Five nonrandom samples; runtime estimate excludes full-corpus token mix, indexing, throttling, and memory-pressure variation.'}
    (LAB/'.cache/experiment_c_benchmark_vectors.json').write_text(json.dumps({'model':MODEL,'revision':REVISION,'documents':cache,'query':{'text':question,'embedding':query_vector}})+'\n')
    (LAB/'experiment_c_benchmark.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))


if __name__=='__main__':main()
