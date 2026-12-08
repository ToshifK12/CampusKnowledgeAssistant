"""Copy PostgreSQL passages into an isolated OpenSearch index; preview by default."""
import argparse
import json
import math
import os
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from dotenv import dotenv_values
from opensearchpy import OpenSearch, helpers

LAB = Path(__file__).resolve().parent
PROJECT = LAB.parent
INDEX = 'campus-lab-chunks-v1'
DIMENSIONS = 1536
MAPPING = {
    'settings': {'index': {'knn': True, 'number_of_shards': 1, 'number_of_replicas': 0}},
    'mappings': {'dynamic': 'strict', 'properties': {
        'chunk_id': {'type': 'long'}, 'document_id': {'type': 'long'},
        'text': {'type': 'text', 'similarity': 'BM25'},
        'embedding': {'type': 'knn_vector', 'dimension': DIMENSIONS,
                      'method': {'name': 'hnsw', 'engine': 'lucene',
                                 'space_type': 'cosinesimil'}},
        'source_file': {'type': 'keyword'}, 'page': {'type': 'integer'},
        'title': {'type': 'text'}, 'url': {'type': 'keyword'},
    }},
}


def inventory_files(path):
    """Resolve real source filenames from the inventory, never guess from titles."""
    result = {}
    for line in path.read_text().splitlines():
        cells = [cell.strip() for cell in line.strip().strip('|').split('|')]
        if len(cells) != 6 or not cells[4].startswith(('http://', 'https://')):
            continue
        filename, url = cells[0], cells[4]
        if Path(filename).name != filename or url in result:
            raise ValueError('Invalid filename or duplicate URL in inventory.')
        result[url] = filename
    return result


def read_documents():
    # Read configuration as data: do not import or execute application modules.
    config = {**dotenv_values(PROJECT / '.env'),
              **dotenv_values(LAB / '.env'), **os.environ}
    sources = inventory_files(PROJECT / 'data/document_inventory.md')
    documents = []
    with psycopg.connect(
        host=config.get('POSTGRES_HOST', '127.0.0.1'),
        port=config.get('POSTGRES_PORT', '5432'),
        dbname=config['POSTGRES_DB'], user=config['POSTGRES_USER'],
        password=config['POSTGRES_PASSWORD'], connect_timeout=10,
        options='-c default_transaction_read_only=on -c statement_timeout=30000',
        row_factory=dict_row,
    ) as conn:
        conn.read_only = True
        if conn.execute('SHOW transaction_read_only').fetchone()['transaction_read_only'] != 'on':
            raise RuntimeError('Refusing to read without a read-only transaction.')
        rows = conn.execute('''
            SELECT c.id AS chunk_id, c.document_id, c.page, c.text,
                   c.embedding::text AS embedding, d.title, d.url
            FROM chunks c JOIN documents d ON d.id = c.document_id
            ORDER BY c.id
        ''').fetchall()
        for row in rows:
            if row['embedding'] is None:
                raise ValueError(f"Chunk {row['chunk_id']} has no embedding.")
            vector = json.loads(row['embedding'])
            if (len(vector) != DIMENSIONS or
                not all(isinstance(x, (int, float)) and not isinstance(x, bool)
                        and math.isfinite(x) for x in vector) or
                not any(vector)):
                raise ValueError(f"Invalid vector for chunk {row['chunk_id']}.")
            if not row['text'].strip() or row['page'] < 1:
                raise ValueError('Invalid passage text or page.')
            if row['url'] not in sources:
                raise ValueError('Document URL is missing from the inventory.')
            row['embedding'] = vector
            row['source_file'] = sources[row['url']]
            documents.append(row)
    return documents


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write', action='store_true', help='Copy passages to OpenSearch.')
    args = parser.parse_args()
    documents = read_documents()
    if not documents:
        raise ValueError('No passages found; nothing will be written.')
    print(f'Read {len(documents)} passages in a read-only PostgreSQL transaction.')
    print(f'All vectors have {DIMENSIONS} dimensions.')
    print('Source files:', ', '.join(sorted({d['source_file'] for d in documents})))
    if not args.write:
        print('Preview only: no OpenSearch connection or writes. Use --write to index.')
        return
    client = OpenSearch(hosts=[{'host': '127.0.0.1', 'port': 9200}],
                        use_ssl=False, timeout=60, max_retries=0)
    try:
        if not client.indices.exists(index=INDEX):
            client.indices.create(index=INDEX, body=MAPPING)
        else:
            existing = client.indices.get_mapping(index=INDEX)[INDEX]['mappings']['properties']
            for field, definition in MAPPING['mappings']['properties'].items():
                if any(existing.get(field, {}).get(key) != value
                       for key, value in definition.items()):
                    raise ValueError('Existing lab index mapping differs; no writes made.')
        actions = ({'_op_type': 'index', '_index': INDEX,
                    '_id': str(doc['chunk_id']), '_source': doc} for doc in documents)
        count, _ = helpers.bulk(client, actions, chunk_size=100, raise_on_error=True)
        client.indices.refresh(index=INDEX)
        print(f'Indexed {count} passages into {INDEX}.')
        print('Index total:', client.count(index=INDEX)['count'])
        print('PostgreSQL was not modified. Existing chunk IDs are overwritten on reruns.')
        print('Deleted source chunks are not removed automatically from the lab index.')
    finally:
        client.close()


if __name__ == '__main__':
    try:
        main()
    except (psycopg.Error, KeyError):
        raise SystemExit('Database configuration/read failed. Check local credentials and campus-db; no PostgreSQL writes are performed.') from None
