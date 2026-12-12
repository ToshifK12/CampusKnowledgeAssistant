"""Collect a completed optimizer and select by NDCG@20, then MRR@20.

SRW returns a grid, not a universal winner. This selection rule is explicit.
Read-only requests; no model inference. Incomplete experiments cannot win.
"""
import argparse
import json
import math
from collections import defaultdict

from eval import load_questions
from prepare_srw import LAB, request, save


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=["sparse", "dense"])
    args = parser.parse_args()
    state = json.loads((LAB / "srw_resources.json").read_text())
    experiment_id = state[f"{args.kind}_experiment_id"]
    response = request("GET", "/_plugins/_search_relevance/experiments/" + experiment_id)
    experiment = response["hits"]["hits"][0]["_source"]
    save(LAB / f"srw_{args.kind}_experiment.json", response)
    body = {"size": 5000, "track_total_hits": True,
            "query": {"term": {"experimentId": experiment_id}}}
    response = request("POST", "/search-relevance-evaluation-result/_search", body)
    if response.get("timed_out") or response["_shards"]["failed"]:
        raise ValueError("Incomplete SRW result search.")
    results = [hit["_source"] for hit in response["hits"]["hits"]]
    print(f"Status: {experiment['status']}; completed query-variants: {len(results)}/2460")
    if experiment["status"] != "COMPLETED":
        print("Not selecting settings until the entire experiment completes.")
        return
    if len(results) != 2460 or response["hits"]["total"]["value"] != 2460:
        raise ValueError("Expected 82 variants for each of 30 questions.")
    rows = load_questions()
    questions = {row["question"]: row for row in rows}
    grouped = defaultdict(list)
    for result in results:
        if result["searchConfigurationId"] != state[f"{args.kind}_search_configuration_id"]:
            raise ValueError("Unexpected search configuration in results.")
        if result["searchText"] not in questions:
            raise ValueError("Unknown query text.")
        grouped[result["experimentVariantParameters"]].append(result)
    variants = []
    for parameters, records in grouped.items():
        if len(records) != 30 or len({r["searchText"] for r in records}) != 30:
            raise ValueError("A variant is missing or duplicates questions.")
        per_question = []
        for record in records:
            row = questions[record["searchText"]]
            ids = list(dict.fromkeys(record["documentIds"]))
            relevant = {str(c) for c in row["relevant_chunk_ids"]}
            rank = next((i for i, c in enumerate(ids[:20], 1) if c in relevant), None)
            metric_map = {m["metric"]: m["value"] for m in record["metrics"]}
            if not all(math.isfinite(v) for v in metric_map.values()):
                raise ValueError("Nonfinite optimizer metric.")
            per_question.append({
                "id": row["id"], "type": row["type"],
                "recall_at_5": len(set(ids[:5]) & relevant) / len(relevant),
                "rr_at_20": 1 / rank if rank else 0,
                "srw_ndcg_at_20": metric_map["NDCG@20"],
                "srw_metrics": metric_map,
            })
        summary = {}
        for group in ["exact", "paraphrased", "all"]:
            selected = [r for r in per_question if group == "all" or r["type"] == group]
            summary[group] = {
                "recall_at_5": sum(r["recall_at_5"] for r in selected) / len(selected),
                "mrr_at_20": sum(r["rr_at_20"] for r in selected) / len(selected),
                "ndcg_at_20": sum(r["srw_ndcg_at_20"] for r in selected) / len(selected),
            }
        variants.append({"parameters": parameters, "summary": summary,
                         "questions": sorted(per_question, key=lambda r: r["id"])})
    if len(variants) != 82:
        raise ValueError("Expected 82 distinct parameter combinations.")
    variants.sort(key=lambda v: (-v["summary"]["all"]["ndcg_at_20"],
                                 -v["summary"]["all"]["mrr_at_20"], v["parameters"]))
    report = {
        "kind": args.kind, "experiment_id": experiment_id,
        "dataset_sha256": state["dataset_sha256"],
        "selection_rule": "Highest macro NDCG@20, then MRR@20, then lexical parameter string",
        "selection_warning": "Tuned and scored on the same development set. No held-out quality claim.",
        "best": variants[0], "variants": variants,
    }
    save(LAB / f"srw_{args.kind}_raw_results.json", results)
    save(LAB / f"srw_{args.kind}_optimizer_results.json", report)
    print("Selected:", variants[0]["parameters"])
    print(json.dumps(variants[0]["summary"], indent=2))
    print("Full grid and raw query rankings saved. No search inference performed by collector.")


if __name__ == "__main__":
    main()
