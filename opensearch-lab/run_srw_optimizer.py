"""Explicitly launch or inspect a lab SRW optimizer; no automatic reruns."""
import argparse
import json
from datetime import datetime, timezone

from prepare_srw import LAB, request, save


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=["sparse", "dense"])
    parser.add_argument("--start", action="store_true")
    args = parser.parse_args()
    path = LAB / "srw_resources.json"
    state = json.loads(path.read_text())
    key = f"{args.kind}_experiment_id"
    if args.start and key not in state:
        if args.kind == "dense":
            print("PAID: budget approximately 2,460 OpenAI embedding requests, excluding retries.", flush=True)
        body = {
            "querySetId": state["query_set_id"],
            "searchConfigurationList": [state[f"{args.kind}_search_configuration_id"]],
            "judgmentList": [state["judgment_id"]],
            "size": 20,
            "type": "HYBRID_OPTIMIZER",
        }
        result = request("PUT", "/_plugins/_search_relevance/experiments", body)
        state[key] = result["experiment_id"]
        state[f"{args.kind}_started_at_utc"] = datetime.now(timezone.utc).isoformat()
        save(path, state)
        print("Started:", state[key], flush=True)
    if key not in state:
        print("No experiment launched. --start explicitly starts one.")
        return
    result = request("GET", "/_plugins/_search_relevance/experiments/" + state[key])
    save(LAB / f"srw_{args.kind}_experiment.json", result)
    print(json.dumps(result, indent=2)[:6000])


if __name__ == "__main__":
    main()
