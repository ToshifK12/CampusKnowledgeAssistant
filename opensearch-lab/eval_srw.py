"""Independently evaluate SRW picks; cached dense vectors and local sparse only."""
import hashlib
import json
from datetime import datetime, timezone

from eval import load_questions, metrics
from eval_ingest_openai import cached_vector
from prepare_srw import LAB, request, save, verify_sources, INDEXES


def pipeline(parameters):
    values = dict(part.split("=", 1) for part in parameters.split(", "))
    if values["combination"] == "rrf":
        return {"phase_results_processors": [{"score-ranker-processor": {
            "combination": {"technique": "rrf", "rank_constant": int(values["rank_constant"])},
        }}]}
    return {"phase_results_processors": [{"normalization-processor": {
        "normalization": {"technique": values["normalization"]},
        "combination": {"technique": values["combination"],
                        "parameters": {"weights": [float(v) for v in values["weights"].split(";")]}},
    }}]}


def remote_count(stats, model_id):
    return sum(n.get("models", {}).get(model_id, {}).get("predict", {}).get("ml_action_request_count", 0)
               for n in stats.get("nodes", {}).values())


def main():
    rows = load_questions()
    fingerprint = hashlib.sha256((LAB / "eval_questions.json").read_bytes()).hexdigest()
    definitions = json.loads((LAB / "srw_search_configurations.json").read_text())
    if definitions["dataset_sha256"] != fingerprint:
        raise ValueError("Search configuration dataset differs.")
    optimizers = {kind: json.loads((LAB / f"srw_{kind}_optimizer_results.json").read_text())
                  for kind in ["dense", "sparse"]}
    for optimizer in optimizers.values():
        if optimizer["dataset_sha256"] != fingerprint:
            raise ValueError("Optimizer dataset differs.")
    baselines = {}
    for label, filename, method in [
        ("Saved original dense min_max 0.7/0.3", "eval_results_native.json", "Native 0.7/0.3"),
        ("Saved A dense min_max 0.7/0.3", "experiment_a_eval.json", "Native 0.7/0.3"),
        ("Saved keyword+sparse min_max 0.5/0.5", "experiment_b_eval.json", "Keyword+sparse 0.5/0.5"),
    ]:
        report = json.loads((LAB / filename).read_text())
        if report["dataset_sha256"] != fingerprint:
            raise ValueError("Saved baseline uses a different dataset.")
        baselines[label] = {group: report["summary"][group][method]
                            for group in ["exact", "paraphrased", "all"]}
    vectors = {r["id"]: cached_vector(r["question"]) for r in rows}
    counts_before = verify_sources(rows)
    settings_before = {index: request("GET", f"/{index}/_settings") for index in INDEXES}
    dense_model = definitions["configurations"]["dense"]["model_id"]
    before = remote_count(request("GET", "/_plugins/_ml/stats"), dense_model)
    records = []
    for number, row in enumerate(rows, 1):
        record = {"id": row["id"], "question": row["question"], "type": row["type"],
                  "relevant_chunk_ids": row["relevant_chunk_ids"], "metrics": {}, "rankings": {}}
        for kind in ["dense", "sparse"]:
            definition = definitions["configurations"][kind]
            model_id = definition["model_id"]
            clause = ({"knn": {"embedding": {"vector": vectors[row["id"]], "k": 20}}}
                      if kind == "dense" else {"neural_sparse": {"sparse_embedding": {
                          "query_text": row["question"], "model_id": model_id}}})
            body = {"size": 20, "_source": ["chunk_id"],
                    "search_pipeline": pipeline(optimizers[kind]["best"]["parameters"]),
                    "query": {"hybrid": {"pagination_depth": 20, "queries": [
                        {"match": {"text": {"query": row["question"], "operator": "or"}}}, clause,
                    ]}}}
            index = definition["search_configuration"]["index"]
            result = request("POST", f"/{index}/_search", body)
            if result.get("timed_out") or result["_shards"]["failed"]:
                raise ValueError("Partial search response; refusing aggregate scoring.")
            hits = result["hits"]["hits"]
            recall, rr = metrics(hits, row["relevant_chunk_ids"])
            record["metrics"][kind] = {"recall_at_5": recall, "rr_at_20": rr}
            record["rankings"][kind] = [{"chunk_id": h["_source"]["chunk_id"], "score": h["_score"]}
                                        for h in hits]
        records.append(record)
        print(f"{number}/30 {row['id']} checked; no paid calls", flush=True)
    summary = {}
    for kind in ["dense", "sparse"]:
        summary[kind] = {}
        for group in ["exact", "paraphrased", "all"]:
            selected = [r for r in records if group == "all" or r["type"] == group]
            summary[kind][group] = {
                "recall_at_5": sum(r["metrics"][kind]["recall_at_5"] for r in selected) / len(selected),
                "mrr_at_20": sum(r["metrics"][kind]["rr_at_20"] for r in selected) / len(selected),
            }
    counts_after = verify_sources(rows)
    settings_after = {index: request("GET", f"/{index}/_settings") for index in INDEXES}
    after = remote_count(request("GET", "/_plugins/_ml/stats"), dense_model)
    if before != after or counts_before != counts_after or settings_before != settings_after:
        raise ValueError("Unexpected remote inference, corpus count, or index-setting change.")
    result = {"completed_at_utc": datetime.now(timezone.utc).isoformat(),
              "dataset_sha256": fingerprint, "paid_api_calls": 0,
              "remote_prediction_count_before": before, "remote_prediction_count_after": after,
              "dense_query_mode": "Cached OpenAI vectors in knn; optimizer used neural remote inference",
              "sparse_query_mode": "Same deployed local v2-distill neural_sparse",
              "candidate_depth": 20, "result_size": 20,
              "selected_parameters": {k: v["best"]["parameters"] for k, v in optimizers.items()},
              "verified_corpus_counts": counts_after, "index_settings_unchanged": True,
              "summary": summary, "saved_baselines": baselines, "questions": records}
    save(LAB / "srw_eval_results.json", result)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
