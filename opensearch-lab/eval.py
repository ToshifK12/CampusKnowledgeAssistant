"""Evaluate confirmed designated evidence: Recall@5 and MRR@20."""
import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import requests
from opensearchpy import OpenSearch
from opensearchpy.exceptions import TransportError
from search import INDEX, keyword_search, vector_search, embed_question, fuse_rankings
from native_hybrid import WEIGHTS, ensure_pipelines, native_hybrid_search

QUESTIONS = Path(__file__).resolve().parent / 'eval_questions.json'


def load_questions():
    dataset = json.loads(QUESTIONS.read_text())
    rows = dataset['questions']
    if dataset['index'] != INDEX or len(rows) != 30:
        raise ValueError('Expected exactly 30 questions for the lab index.')
    ids, questions = set(), set()
    for row in rows:
        if row['id'] in ids or row['question'].strip() in questions:
            raise ValueError('Duplicate evaluation question.')
        if row.get('type') not in ('exact', 'paraphrased'):
            raise ValueError('Each question needs exact or paraphrased type.')
        ids.add(row['id'])
        questions.add(row['question'].strip())
        relevant = row['relevant_chunk_ids']
        if (not row['question'].strip() or not relevant or
            any(type(c) is not int or c < 1 for c in relevant) or
            len(relevant) != len(set(relevant)) or type(row['confirmed']) is not bool):
            raise ValueError('Invalid question or relevance labels.')
        if len(relevant) != 1:
            raise ValueError('This dataset uses one designated evidence chunk per question.')
    if sum(r['type'] == 'exact' for r in rows) != 20:
        raise ValueError('Expected 20 exact and 10 paraphrased questions.')
    by_id = {r['id']: r for r in rows}
    for row in rows:
        if row['type'] == 'paraphrased':
            parent = by_id.get(row.get('paraphrase_of'))
            if not parent or parent['relevant_chunk_ids'] != row['relevant_chunk_ids']:
                raise ValueError('Paraphrases must retain their paired evidence.')
    return rows


def metrics(hits, relevant):
    ids = list(dict.fromkeys(h['_source']['chunk_id'] for h in hits))
    relevant = set(relevant)
    recall = len(set(ids[:5]) & relevant) / len(relevant)
    reciprocal = next((1 / rank for rank, chunk in enumerate(ids[:20], 1)
                       if chunk in relevant), 0.0)
    return recall, reciprocal


def verify_evidence(client, rows):
    for row in rows:
        source = client.get(index=INDEX, id=str(row['relevant_chunk_ids'][0]))['_source']
        digest = hashlib.sha256(source['text'].encode()).hexdigest()
        if (source['source_file'] != row['source_file'] or source['page'] != row['page'] or
            row['evidence_excerpt'] not in source['text'] or digest != row['evidence_sha256']):
            raise ValueError(f"{row['id']}: evidence changed; review and reconfirm the mapping.")


def query_embedding_cached(question):
    # Cached only inside the lab, keyed by model, dimensions, and exact question.
    key = hashlib.sha256(('text-embedding-3-small:1536:' + question).encode()).hexdigest()
    path = QUESTIONS.parent / '.cache' / 'eval_embeddings' / (key + '.json')
    if path.exists():
        data = json.loads(path.read_text())
        vector = data['vector']
        if data['question'] != question or len(vector) != 1536:
            raise ValueError('Invalid lab embedding cache.')
        return vector
    vector = embed_question(question)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({'question': question, 'vector': vector}) + '\n')
    return vector


def summary(records, methods):
    output = {}
    for group in ['exact', 'paraphrased', 'all']:
        selected = [r for r in records if group == 'all' or r['type'] == group]
        output[group] = {}
        print(f'\n{group.upper()} (n={len(selected)})')
        print(f"{'Method (keyword/vector weights)':<34} {'Recall@5':>10} {'MRR@20':>10}")
        for method in methods:
            recall = sum(r['metrics'][method]['recall_at_5'] for r in selected) / len(selected)
            mrr = sum(r['metrics'][method]['rr_at_20'] for r in selected) / len(selected)
            output[group][method] = {'recall_at_5': recall, 'mrr_at_20': mrr}
            print(f'{method:<34} {recall:>9.2%} {mrr:>10.4f}')
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--review', metavar='Q01', help='Inspect evidence without network calls.')
    parser.add_argument('--run', action='store_true', help='Evaluate all 30 questions; up to 30 paid embeddings, with lab-local reuse.')
    args = parser.parse_args()
    if args.review and args.run:
        parser.error('Choose --review or --run, not both.')
    rows = load_questions()
    if args.review:
        row = next((r for r in rows if r['id'] == args.review), None)
        if row is None:
            parser.error('Unknown question ID.')
        print(json.dumps(row, indent=2))
        snapshot = json.loads((QUESTIONS.parent / 'evaluation_evidence.json').read_text())
        print('\nFULL CANDIDATE PASSAGE:\n' + snapshot[str(row['relevant_chunk_ids'][0])]['text'])
        return
    pending = [r['id'] for r in rows if not r['confirmed']]
    print(f'Verified mappings: {len(rows)-len(pending)}/{len(rows)}')
    if not args.run:
        print('Preview only; no network requests. Use --run to evaluate.')
        return
    if pending:
        raise ValueError('Unverified mappings: ' + ', '.join(pending))
    client = OpenSearch(hosts=[{'host':'127.0.0.1','port':9200}],use_ssl=False,timeout=60,max_retries=0)
    methods = ['Keyword', 'Vector', 'RRF'] + [f'Native {a:.1f}/{b:.1f}' for a,b in WEIGHTS]
    records = []
    output_path = QUESTIONS.parent / 'eval_results_native.json'
    try:
        verify_evidence(client, rows)
        ensure_pipelines(client)  # Only campus-lab-prefixed pipelines, no default index pipeline.
        index_uuid = client.indices.get_settings(index=INDEX)[INDEX]['settings']['index']['uuid']
        count = client.count(index=INDEX)['count']
        print('20 candidates per clause, MRR cutoff 20, RRF k=60; native min_max/arithmetic_mean.', flush=True)
        for number, row in enumerate(rows, 1):
            keyword = keyword_search(client, row['question'], 20)
            embedding = query_embedding_cached(row['question'])
            vector = vector_search(client, embedding, 20)
            lists = {'Keyword': keyword, 'Vector': vector, 'RRF': fuse_rankings(keyword,vector)[:20]}
            for weights in WEIGHTS:
                lists[f'Native {weights[0]:.1f}/{weights[1]:.1f}'] = native_hybrid_search(
                    client, row['question'], embedding, weights, 20)
            record = {'id':row['id'], 'question':row['question'], 'type':row['type'],
                      'relevant_chunk_ids':row['relevant_chunk_ids'], 'metrics':{}, 'rankings':{}}
            for method, hits in lists.items():
                recall, reciprocal = metrics(hits,row['relevant_chunk_ids'])
                record['metrics'][method] = {'recall_at_5':recall,'rr_at_20':reciprocal}
                record['rankings'][method] = [{'chunk_id':h['_source']['chunk_id'],
                                              'score':h['_score']} for h in hits]
            records.append(record)
            print(f"{number}/30 {row['id']} ({row['type']}) completed",flush=True)
        aggregate = summary(records,methods)
        result = {'completed_at_utc':datetime.now(timezone.utc).isoformat(),
                  'dataset_sha256':hashlib.sha256(QUESTIONS.read_bytes()).hexdigest(),
                  'index':INDEX,'index_uuid':index_uuid,'index_count':count,
                  'candidate_depth':20,'rrf_k':60,'normalization':'min_max',
                  'combination':'arithmetic_mean','weights_order':['keyword','vector'],
                  'summary':aggregate,'questions':records}
        output_path.write_text(json.dumps(result,indent=2)+'\n')
        print(f'\nSaved completed run: {output_path.name}')
        print('Designated-evidence metrics, not answer accuracy. Paired paraphrases share evidence; not held-out.')
    finally:
        client.close()


if __name__ == '__main__':
    try:
        main()
    except (ValueError,KeyError) as exc:
        raise SystemExit(f'Evaluation stopped: {exc}') from None
    except (TransportError, requests.RequestException, RuntimeError) as exc:
        raise SystemExit(f'Evaluation failed ({type(exc).__name__}): no completed aggregate run saved. Embeddings already requested may incur costs; lab cache permits reuse.') from None
