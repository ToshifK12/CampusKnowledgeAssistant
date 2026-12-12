"""Create two-clause SRW search configurations without executing searches."""
import argparse
import hashlib
import json

from prepare_srw import LAB, request, save


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upload", action="store_true")
    args = parser.parse_args()
    dataset_hash = hashlib.sha256((LAB / "eval_questions.json").read_bytes()).hexdigest()
    definitions = {}
    for kind, state_name, index in [
        ("dense", "experiment_a_state.json", "campus-lab-ingest-openai-v1"),
        ("sparse", "experiment_b_state.json", "campus-lab-sparse-v2-distill-v1"),
    ]:
        model_id = json.loads((LAB / ".cache" / state_name).read_text())["model_id"]
        clause = ({"neural": {"embedding": {
            "query_text": "%queryText%", "model_id": model_id, "k": 20,
        }}} if kind == "dense" else {"neural_sparse": {"sparse_embedding": {
            "query_text": "%queryText%", "model_id": model_id,
        }}})
        query = {
            "size": 20,
            "_source": ["chunk_id", "source_file", "page", "title"],
            "query": {"hybrid": {"pagination_depth": 20, "queries": [
                {"match": {"text": {"query": "%queryText%", "operator": "or"}}},
                clause,
            ]}},
        }
        definitions[kind] = {
            "model_id": model_id,
            "search_configuration": {
                "name": f"campus-lab-srw-{kind}-{dataset_hash[:12]}",
                "index": index,
                "query": json.dumps(query),
            },
        }
    save(LAB / "srw_search_configurations.json", {
        "dataset_sha256": dataset_hash,
        "candidate_depth": 20,
        "weights_order": ["keyword", "neural"],
        "configurations": definitions,
    })
    print("Prepared match + neural and match + neural_sparse, exactly two clauses each.")
    if not args.upload:
        print("No network calls. Use --upload to create SRW configuration records only.")
        return
    path = LAB / "srw_resources.json"
    state = json.loads(path.read_text())
    if state["dataset_sha256"] != dataset_hash:
        raise ValueError("Query set fingerprint differs; stop for review.")
    for kind, definition in definitions.items():
        model = request("GET", f"/_plugins/_ml/models/{definition['model_id']}")
        if model.get("model_state") != "DEPLOYED":
            raise ValueError(f"{kind} model is not deployed.")
        key = f"{kind}_search_configuration_id"
        if key not in state:
            result = request("PUT", "/_plugins/_search_relevance/search_configurations",
                             definition["search_configuration"])
            state[key] = result["search_configuration_id"]
            save(path, state)
        print(f"{key}: {state[key]}")
    print("Created configuration records only. No inference or optimizer execution.")


if __name__ == "__main__":
    main()
