"""Evaluate Experiment C using only cached local queries; compare saved best baselines."""
import hashlib
import json
from datetime import datetime,timezone

from opensearchpy import OpenSearch
from eval import load_questions,metrics,verify_evidence
from search import vector_search
from native_hybrid import native_hybrid_search,pipeline_id,pipeline_body
from ingest_dense_cpu import TARGET,valid,metadata
from dense_cpu import LAB,MODEL,REVISION,QUERY_PROMPT

METHODS=['C: dense vector','C: native 0.5/0.5','C: native 0.7/0.3']


class TargetClient:
    def __init__(self,client):self.client=client
    def search(self,**kwargs):
        kwargs['index']=TARGET
        response=self.client.search(**kwargs)
        if response.get('timed_out') or response.get('_shards',{}).get('failed',0):
            raise RuntimeError('Incomplete search response; scoring stopped.')
        return response
    def get(self,**kwargs):
        kwargs['index']=TARGET
        return self.client.get(**kwargs)


def write_report(result):
    lines=['# Experiment C: OpenSearch dense model retrieval results','',
           f"Completed (UTC): {result['completed_at_utc']}",'',
           'Actual model: opensearch-project/opensearch-neural-embed-v1, pinned revision '+REVISION+'.',
           'The model runs outside OpenSearch on native macOS CPU, not as an ML Commons local model.',
           'All 967 passages use published mean pooling, projection, normalization, and 2,048 dimensions.',
           'Queries use the published instruction prompt; documents use no prompt.',
           'Same 30 questions and designated evidence labels as the saved baselines.',
           'No paid APIs, generated answers, BGE reranking, or changes to original indexes.','',
           '## Comparison','',
           'Each cell is **Recall@5 / MRR@20**. Dense hybrid weights are keyword/vector; sparse weights are keyword/sparse.','',
           '| Method | Exact-style (20) | Paraphrased (10) | Overall (30) |',
           '|---|---:|---:|---:|']
    for name in result['comparison_summary']['all']:
        cells=[]
        for group in ['exact','paraphrased','all']:
            score=result['comparison_summary'][group][name]
            cells.append(f"{score['recall_at_5']:.2%} / {score['mrr_at_20']:.4f}")
        lines.append('| '+name+' | '+' | '.join(cells)+' |')
    lines+=['','## Settings and run cost','',
            'One shard, cosine Lucene HNSW. Vector k=20; all result lists limited to 20.',
            'Native hybrid: min_max normalization, arithmetic_mean, pagination_depth=20, weights fixed before evaluation.',
            'Existing lab pipelines are checked and used explicitly; no index default pipeline is changed.',
            'Original dense baseline is the earlier copied-OpenAI index, not Experiment A regenerated vectors.',
            'Sparse baseline uses approved v2-distill 1.0.0, not asym-v1.',
            'The baselines are saved earlier runs, not simultaneous reruns.',
            'Document ingestion took about 200.6 minutes; 962 embeddings were generated and five benchmark vectors reused.',
            'This is a single observed runtime, not a controlled latency benchmark.',
            'Query vectors are cached locally. The query-preparation report records elapsed time and reuse.',
            'Model downloads and CPU time consume resources but no paid API is called.','',
            '## Limitations','',
            'This small development set is not held out. One designated evidence chunk is judged per question;',
            'alternate valid passages may count as misses, and several questions share chunks.',
            'Ten paraphrases correspond to only ten of the twenty original questions, so group comparisons also change question mix.',
            'Candidate depth, model/tokenizer choice, vector dimensionality, and HNSW construction affect results.',
            'The CPU implementation rejects inputs over 8,192 model tokens rather than silently truncating them.',
            'Sparse baseline tokenizer truncation was not quantified; this comparison does not isolate its impact.',
            'Retrieval metrics are not factual-answer accuracy or proof of general superiority.',
            'Optional asym-v1 custom deployment was skipped: the checked repository lacked a complete ready-to-register document/query package.',
            'No commits or pushes are performed by these scripts.','',
            'Raw rankings: experiment_c_eval.json. CPU timing: experiment_c_benchmark.json.',
            'Ingestion integrity: experiment_c_ingestion.json. Baselines: eval_results_native.json and experiment_b_eval.json.']
    (LAB/'experiment_c_results.md').write_text('\n'.join(lines)+'\n')


def main():
    rows=load_questions();dataset_hash=hashlib.sha256((LAB/'eval_questions.json').read_bytes()).hexdigest()
    dense=json.loads((LAB/'eval_results_native.json').read_text())
    sparse=json.loads((LAB/'experiment_b_eval.json').read_text())
    cache=json.loads((LAB/'.cache/experiment_c_queries.json').read_text())
    for data in [dense,sparse,cache]:
        if data['dataset_sha256']!=dataset_hash:raise ValueError('Dataset fingerprint mismatch.')
    if cache['model']!=MODEL or cache['revision']!=REVISION or cache['query_prompt']!=QUERY_PROMPT:
        raise ValueError('Query model/prompt mismatch.')
    for row in rows:
        entry=cache['queries'][row['id']]
        if entry['text']!=row['question'] or not valid(entry['embedding']):raise ValueError('Query cache incomplete/invalid.')
    ingested=json.loads((LAB/'experiment_c_ingestion.json').read_text())
    if not ingested.get('full_ingestion_completed'):raise ValueError('CPU corpus ingestion incomplete.')
    client=OpenSearch(hosts=[{'host':'127.0.0.1','port':9200}],timeout=60,max_retries=0)
    target=TargetClient(client);records=[]
    try:
        if client.count(index=TARGET)['count']!=967:raise ValueError('Target corpus incomplete.')
        verify_evidence(target,rows)
        mapping=client.indices.get_mapping(index=TARGET)[TARGET]['mappings']['properties']['embedding']
        if mapping['dimension']!=2048:raise ValueError('Wrong target vector dimensions.')
        for weights in [(0.5,0.5),(0.7,0.3)]:
            pid=pipeline_id(weights)
            actual=client.transport.perform_request('GET','/_search/pipeline/'+pid)[pid]
            if actual['phase_results_processors']!=pipeline_body(weights)['phase_results_processors']:
                raise ValueError('Native pipeline configuration differs from expected.')
        for number,row in enumerate(rows,1):
            vector=cache['queries'][row['id']]['embedding']
            lists={METHODS[0]:vector_search(target,vector,20),
                   METHODS[1]:native_hybrid_search(target,row['question'],vector,(0.5,0.5),20),
                   METHODS[2]:native_hybrid_search(target,row['question'],vector,(0.7,0.3),20)}
            record={'id':row['id'],'question':row['question'],'type':row['type'],
                    'relevant_chunk_ids':row['relevant_chunk_ids'],'metrics':{},'rankings':{}}
            for method,hits in lists.items():
                recall,rr=metrics(hits,row['relevant_chunk_ids'])
                record['metrics'][method]={'recall_at_5':recall,'rr_at_20':rr}
                record['rankings'][method]=[{'chunk_id':h['_source']['chunk_id'],'score':h['_score']} for h in hits]
            records.append(record);print(f"{number}/30 {row['id']} scored.",flush=True)
        comparison={};summary={}
        for group in ['exact','paraphrased','all']:
            selected=[r for r in records if group=='all' or r['type']==group]
            summary[group]={}
            comparison[group]={'Original native dense 0.7/0.3':dense['summary'][group]['Native 0.7/0.3'],
                               'Keyword+sparse v2-distill 0.5/0.5':sparse['summary'][group]['Keyword+sparse 0.5/0.5']}
            for method in METHODS:
                summary[group][method]={'recall_at_5':sum(r['metrics'][method]['recall_at_5'] for r in selected)/len(selected),
                                        'mrr_at_20':sum(r['metrics'][method]['rr_at_20'] for r in selected)/len(selected)}
            comparison[group].update(summary[group])
            print('\n'+group.upper(),f'(n={len(selected)})')
            print(f"{'Method':<40} {'Recall@5':>10} {'MRR@20':>10}")
            for method,m in comparison[group].items():print(f"{method:<40} {m['recall_at_5']:>9.2%} {m['mrr_at_20']:>10.4f}")
        result={'completed_at_utc':datetime.now(timezone.utc).isoformat(),'dataset_sha256':dataset_hash,
                'model':MODEL,'revision':REVISION,'index':TARGET,'dimensions':2048,'index_count':967,
                'index_uuid':client.indices.get_settings(index=TARGET)[TARGET]['settings']['index']['uuid'],
                'candidate_depth':20,'query_prompt':QUERY_PROMPT,'paid_api_calls':0,
                'summary':summary,'comparison_summary':comparison,'questions':records}
        (LAB/'experiment_c_eval.json').write_text(json.dumps(result,indent=2)+'\n');write_report(result)
        print('\nSaved experiment_c_eval.json and experiment_c_results.md.')
    finally:client.close()


if __name__=='__main__':main()
