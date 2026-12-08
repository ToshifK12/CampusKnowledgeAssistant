"""Evaluate local v2-distill sparse retrieval and a fixed 50/50 BM25+sparse hybrid."""
import hashlib
import json
from datetime import datetime, timezone

from eval import load_questions, metrics
from ingest_openai_sample import LAB, request
from sparse_sample import INDEX, STATE, MODEL_NAME

PIPELINE = 'campus-lab-keyword-sparse-minmax-5-5'
FIELDS = ['chunk_id','source_file','page','title','url','text']
METHODS = ['Sparse v2-distill', 'Keyword+sparse 0.5/0.5']


def sparse_clause(question, model_id):
    return {'neural_sparse':{'sparse_embedding':{'query_text':question,'model_id':model_id}}}


def search(question, model_id, hybrid=False):
    clause = sparse_clause(question, model_id)
    path = f'/{INDEX}/_search'
    if hybrid:
        clause = {'hybrid':{'pagination_depth':20,'queries':[
            {'match':{'text':{'query':question,'operator':'or'}}}, clause]}}
        path += '?search_pipeline='+PIPELINE
    result = request('POST',path,{'size':20,'_source':FIELDS,'query':clause})
    if result.get('timed_out') or result.get('_shards',{}).get('failed',0):
        raise RuntimeError('Incomplete search response; aggregate scoring stopped.')
    return result['hits']['hits']


def aggregate(records):
    summary = {}
    for group in ['exact','paraphrased','all']:
        selected = [r for r in records if group=='all' or r['type']==group]
        summary[group] = {}
        print(f'\n{group.upper()} (n={len(selected)})')
        print(f"{'Method':<30} {'Recall@5':>10} {'MRR@20':>10}")
        for method in METHODS:
            recall = sum(r['metrics'][method]['recall_at_5'] for r in selected)/len(selected)
            mrr = sum(r['metrics'][method]['rr_at_20'] for r in selected)/len(selected)
            summary[group][method] = {'recall_at_5':recall,'mrr_at_20':mrr}
            print(f'{method:<30} {recall:>9.2%} {mrr:>10.4f}')
    return summary


def write_report(result, baseline, experiment_a):
    lines = ['# Experiments A and B: retrieval comparison', '',
        f"Sparse evaluation completed (UTC): {result['completed_at_utc']}", '',
        '## What was tested', '',
        '- Original: saved six-method baseline on copied PostgreSQL embeddings.',
        '- A: same dense model and 967 passages, with document embeddings generated through an OpenSearch ingest pipeline.',
        '- B: local v2-distill learned sparse search and fixed 50/50 keyword+sparse native hybrid.',
        '- The requested asym-v1 was not used; the user explicitly approved the documented v2-distill substitute.',
        '- Same 30 questions, designated evidence labels, Recall@5, and MRR@20.',
        '- Original and A results are saved earlier runs; this is not a simultaneous rerun of every method.',
        '- Sparse hybrid weights are keyword/sparse, chosen before scoring; no weight sweep was conducted.',
        '- New sparse evaluation made zero paid API calls. Experiment A ingestion incurred OpenAI document-embedding usage.', '',
        '## Results', '',
        'Each cell is **Recall@5 / MRR@20**. Native dense weights are keyword/vector.', '',
        '| Index / method | Exact-style (20) | Paraphrased (10) | Overall (30) |',
        '|---|---:|---:|---:|']
    for label, summary in [('Original',baseline['summary']),('A: ingest dense',experiment_a['summary']),('B: sparse',result['summary'])]:
        for method in summary['all']:
            cells=[]
            for group in ['exact','paraphrased','all']:
                m=summary[group][method];cells.append(f"{m['recall_at_5']:.2%} / {m['mrr_at_20']:.4f}")
            lines.append('| '+label+' / '+method+' | '+' | '.join(cells)+' |')
    lines += ['', '## Settings and integrity', '',
        'All indexes contain the same 967 passage IDs, text, and source metadata. Sparse vectors are stored in rank_features.',
        'Sparse ingestion: sparse_encoding, v2-distill 1.0.0, max_ratio pruning at 0.1.',
        'Sparse retrieval: neural_sparse with query_text and the same deployed local model. No two-phase search pipeline is configured.',
        'Keyword+sparse: native hybrid query, normalization-processor, min_max normalization, arithmetic_mean combination, weights [0.5, 0.5].',
        'Result size and MRR cutoff: 20. Hybrid pagination_depth: 20 per clause on the single shard.',
        'No BGE reranking, generated answers, PostgreSQL changes, or updates to the original index.', '',
        '## Interpretation and limitations', '',
        'This is a small development set, not a held-out benchmark. Only one designated answer chunk per question is judged;',
        'alternate valid evidence can be scored as a miss. Some questions share chunks. Ten paraphrases pair with only ten',
        'of the twenty original questions, so aggregate group differences also change the question mix.',
        'Retrieval scores are not answer correctness or a measure of production reliability.',
        'The sparse model differs from the OpenAI dense model and may truncate long inputs with its own tokenizer.',
        'The original chunk boundaries were retained; truncation counts and lost answer spans were not measured.',
        'Sparse pruning may remove useful terms. This run does not isolate model, pruning, truncation, or fusion effects.',
        'No latency, memory, storage, or monetary-cost benchmark was conducted.',
        'Raw per-question sparse rankings and dataset/index fingerprints are in experiment_b_eval.json.',
        'Original baseline: eval_results_native.json. Experiment A: experiment_a_eval.json.',
        'The actual sparse model must always be reported as v2-distill, not asym-v1.']
    (LAB/'experiments_ab_results.md').write_text('\n'.join(lines)+'\n')


def main():
    rows=load_questions()
    dataset_hash=hashlib.sha256((LAB/'eval_questions.json').read_bytes()).hexdigest()
    baseline=json.loads((LAB/'eval_results_native.json').read_text())
    experiment_a=json.loads((LAB/'experiment_a_eval.json').read_text())
    for report in [baseline,experiment_a]:
        if report['dataset_sha256']!=dataset_hash:raise ValueError('Saved result uses different questions; comparison blocked.')
    state=json.loads(STATE.read_text());model_id=state['model_id']
    if request('GET',f'/_plugins/_ml/models/{model_id}').get('model_state')!='DEPLOYED':
        raise ValueError('Sparse model is not deployed.')
    if request('GET',f'/{INDEX}/_count')['count']!=967:raise ValueError('Sparse index incomplete.')
    for row in rows:
        doc=request('GET',f"/{INDEX}/_doc/{row['relevant_chunk_ids'][0]}")['_source']
        if (hashlib.sha256(doc['text'].encode()).hexdigest()!=row['evidence_sha256'] or
            doc['page']!=row['page'] or doc['source_file']!=row['source_file'] or
            row['evidence_excerpt'] not in doc['text']):
            raise ValueError('Mapped sparse evidence differs; review before scoring.')
    request('PUT',f'/_search/pipeline/{PIPELINE}',{
        'description':'Experiment B. Fixed equal weights for keyword and local sparse scores.',
        'phase_results_processors':[{'normalization-processor':{
            'normalization':{'technique':'min_max'},
            'combination':{'technique':'arithmetic_mean','parameters':{'weights':[0.5,0.5]}}}}]})
    records=[]
    for number,row in enumerate(rows,1):
        lists={METHODS[0]:search(row['question'],model_id),
               METHODS[1]:search(row['question'],model_id,hybrid=True)}
        record={'id':row['id'],'type':row['type'],'question':row['question'],
                'relevant_chunk_ids':row['relevant_chunk_ids'],'metrics':{},'rankings':{}}
        for method,hits in lists.items():
            recall,rr=metrics(hits,row['relevant_chunk_ids'])
            record['metrics'][method]={'recall_at_5':recall,'rr_at_20':rr}
            record['rankings'][method]=[{'chunk_id':h['_source']['chunk_id'],'score':h['_score']} for h in hits]
        records.append(record)
        print(f"{number}/30 {row['id']} complete (local inference only)",flush=True)
    result={'completed_at_utc':datetime.now(timezone.utc).isoformat(),'dataset_sha256':dataset_hash,
            'requested_model':'opensearch-neural-sparse-encoding-asym-v1','actual_model':MODEL_NAME,
            'sparse_index':INDEX,'sparse_count':967,'paid_api_calls':0,'prune_ratio':0.1,
            'hybrid_weights_keyword_sparse':[0.5,0.5],'summary':aggregate(records),'questions':records}
    (LAB/'experiment_b_eval.json').write_text(json.dumps(result,indent=2)+'\n')
    write_report(result,baseline,experiment_a)
    print('\nSaved experiment_b_eval.json and experiments_ab_results.md.')


if __name__=='__main__':
    try:main()
    except (ValueError,RuntimeError,KeyError) as exc:raise SystemExit(str(exc)) from None
