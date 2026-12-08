"""Compare BM25, vector, and client-side RRF search in the isolated lab."""
import argparse
import math
import os
from pathlib import Path

import requests
from dotenv import dotenv_values
from opensearchpy import OpenSearch
from opensearchpy.exceptions import TransportError

LAB = Path(__file__).resolve().parent
INDEX = 'campus-lab-chunks-v1'
DIMENSIONS = 1536
FIELDS = ['chunk_id', 'source_file', 'page', 'title', 'url', 'text']


def embed_question(question):
    config = {**dotenv_values(LAB.parent / '.env'),
              **dotenv_values(LAB / '.env'), **os.environ}
    key = config.get('OPENAI_API_KEY', '').strip()
    if not key:
        raise ValueError('OPENAI_API_KEY is missing; configure it locally, never paste it into chat.')
    # Exactly one request, no automatic retry; never import the project application.
    response = requests.post(
        'https://api.openai.com/v1/embeddings',
        headers={'Authorization': f'Bearer {key}'},
        json={'model': 'text-embedding-3-small', 'input': question,
              'dimensions': DIMENSIONS, 'encoding_format': 'float'},
        timeout=(10, 60),
    )
    if response.status_code != 200:
        raise RuntimeError(f'Embedding request failed (HTTP {response.status_code}); no search comparison completed.')
    vector = response.json()['data'][0]['embedding']
    if (len(vector) != DIMENSIONS or
        not all(isinstance(x, (int, float)) and not isinstance(x, bool)
                and math.isfinite(x) for x in vector) or not any(vector)):
        raise ValueError('Embedding response contains an invalid vector.')
    return vector


def keyword_search(client, question, candidates):
    return client.search(index=INDEX, body={
        'size': candidates, '_source': FIELDS,
        'query': {'match': {'text': {'query': question, 'operator': 'or'}}},
        'sort': [{'_score': 'desc'}, {'chunk_id': 'asc'}],
    })['hits']['hits']


def vector_search(client, vector, candidates):
    return client.search(index=INDEX, body={
        'size': candidates, '_source': FIELDS,
        'query': {'knn': {'embedding': {'vector': vector, 'k': candidates}}},
    })['hits']['hits']


def fuse_rankings(keyword, vector, k=60):
    """RRF combines positions, not incomparable BM25/vector raw scores."""
    combined = {}
    for name, hits in [('keyword', keyword), ('vector', vector)]:
        seen = set()
        for rank, hit in enumerate(hits, start=1):
            identifier = hit['_id']
            if identifier in seen:
                continue
            seen.add(identifier)
            if identifier not in combined:
                combined[identifier] = {'_id': identifier, '_source': hit['_source'],
                                        '_score': 0.0, 'ranks': {}}
            combined[identifier]['_score'] += 1 / (k + rank)
            combined[identifier]['ranks'][name] = rank
    return sorted(combined.values(), key=lambda h: (-h['_score'], int(h['_source']['chunk_id'])))


def print_results(label, hits, full_text=False):
    print(f'\n{label} — top {min(5, len(hits))}')
    if not hits:
        print('No matches.')
    for rank, hit in enumerate(hits[:5], start=1):
        source = hit['_source']
        print(f"{rank}. Chunk {source['chunk_id']} | {source['source_file']} | PDF page {source['page']}")
        print(f"   Score: {hit['_score']:.6f}")
        if 'ranks' in hit:
            print(f"   Input ranks: {hit['ranks']}")
        text = source['text'] if full_text else ' '.join(source['text'].split())
        print(text if full_text else '   ' + text[:450] + ('…' if len(text) > 450 else ''))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('question', help='Quote the entire question.')
    parser.add_argument('--candidates', type=int, default=20)
    parser.add_argument('--keyword-only', action='store_true', help='No embedding API request.')
    parser.add_argument('--full-text', action='store_true', help='Print complete passages.')
    args = parser.parse_args()
    question = args.question.strip()
    if not question or len(question) > 2000:
        parser.error('Question must contain 1–2000 non-whitespace characters.')
    if not 5 <= args.candidates <= 100:
        parser.error('--candidates must be between 5 and 100.')
    client = OpenSearch(hosts=[{'host': '127.0.0.1', 'port': 9200}],
                        use_ssl=False, timeout=60, max_retries=0)
    try:
        keyword = keyword_search(client, question, args.candidates)
        print_results('Keyword / BM25', keyword, args.full_text)
        if args.keyword_only:
            print('\nKeyword-only mode: no OpenAI request made.')
            return
        print('\nGenerating one paid query embedding; stored vectors are unchanged.', flush=True)
        vector = vector_search(client, embed_question(question), args.candidates)
        print_results('Vector / cosine k-NN', vector, args.full_text)
        print_results('Hybrid / client-side RRF (k=60)', fuse_rankings(keyword, vector), args.full_text)
        print('\nScores from different methods have different scales; compare evidence, not raw values.')
    finally:
        client.close()


if __name__ == '__main__':
    try:
        main()
    except (ValueError, RuntimeError) as exc:
        raise SystemExit(str(exc)) from None
    except TransportError as exc:
        raise SystemExit(f'OpenSearch request failed ({type(exc).__name__}). Check the lab containers and index.') from None
    except requests.RequestException:
        raise SystemExit('Embedding network request failed or timed out; no automatic retry was made.') from None
