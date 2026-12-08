"""Native OpenSearch score fusion; writes only lab-prefixed search pipelines."""
from search import INDEX, FIELDS

WEIGHTS = [(0.5, 0.5), (0.7, 0.3), (0.3, 0.7)]


def pipeline_id(weights):
    return f'campus-lab-minmax-{round(weights[0]*10)}-{round(weights[1]*10)}'


def pipeline_body(weights):
    return {'description': 'Lab-only min_max weighted arithmetic mean; keyword then vector',
            'phase_results_processors': [{'normalization-processor': {
                'normalization': {'technique': 'min_max'},
                'combination': {'technique': 'arithmetic_mean',
                                'parameters': {'weights': list(weights)}}}}]}


def ensure_pipelines(client):
    for weights in WEIGHTS:
        client.transport.perform_request('PUT', f'/_search/pipeline/{pipeline_id(weights)}',
                                         body=pipeline_body(weights))


def native_hybrid_search(client, question, vector, weights, candidates=20):
    return client.search(index=INDEX, params={'search_pipeline': pipeline_id(weights)}, body={
        'size': candidates, '_source': FIELDS,
        'query': {'hybrid': {'pagination_depth': candidates, 'queries': [
            {'match': {'text': {'query': question, 'operator': 'or'}}},
            {'knn': {'embedding': {'vector': vector, 'k': candidates}}},
        ]}},
    })['hits']['hits']
