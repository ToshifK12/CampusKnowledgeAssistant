"""Export existing labels for SRW; --upload creates only SRW evaluation resources.

No inference, corpus writes, PostgreSQL access, or API credentials are needed.
"""
import argparse
import hashlib
import json
from pathlib import Path

import requests

from eval import load_questions

LAB = Path(__file__).resolve().parent
BASE = "http://127.0.0.1:9200"
INDEXES = ["campus-lab-chunks-v1", "campus-lab-ingest-openai-v1",
           "campus-lab-sparse-v2-distill-v1", "campus-lab-neural-embed-v1"]


def request(method, path, body=None):
    response = requests.request(method, BASE + path, json=body, timeout=(5, 60))
    if not response.ok:
        raise RuntimeError(f"SRW request failed: HTTP {response.status_code}: {response.text[:600]}")
    return response.json()


def save(path, value):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")
    temporary.replace(path)


def verify_sources(rows):
    ids = sorted({str(c) for row in rows for c in row["relevant_chunk_ids"]})
    counts = {}
    for index in INDEXES:
        counts[index] = request("GET", f"/{index}/_count")["count"]
        if counts[index] != 967:
            raise ValueError(f"Unexpected corpus count: {index}")
        docs = request("POST", f"/{index}/_mget", {"ids": ids})["docs"]
        by_id = {d["_id"]: d for d in docs}
        for row in rows:
            doc = by_id[str(row["relevant_chunk_ids"][0])]
            source = doc.get("_source", {})
            if (not doc.get("found") or source.get("source_file") != row["source_file"]
                    or source.get("page") != row["page"]
                    or row["evidence_excerpt"] not in source.get("text", "")
                    or hashlib.sha256(source.get("text", "").encode()).hexdigest()
                    != row["evidence_sha256"]):
                raise ValueError(f"Evidence mismatch: {index}, {row['id']}")
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upload", action="store_true")
    args = parser.parse_args()
    rows = load_questions()
    if not all(row["confirmed"] for row in rows):
        raise ValueError("All evidence mappings must be confirmed.")
    fingerprint = hashlib.sha256((LAB / "eval_questions.json").read_bytes()).hexdigest()
    suffix = fingerprint[:12]
    query_set = {
        "name": f"campus-lab-srw-queries-{suffix}",
        "description": "Thirty existing campus development questions",
        "sampling": "manual",
        "querySetQueries": [{"queryText": row["question"]} for row in rows],
    }
    judgments = {
        "name": f"campus-lab-srw-judgments-{suffix}",
        "description": "Existing designated evidence only not exhaustive relevance labels",
        "type": "IMPORT_JUDGMENT",
        "judgmentRatings": [{
            "query": row["question"],
            "ratings": [{"docId": str(c), "rating": "1.0"}
                        for c in row["relevant_chunk_ids"]],
        } for row in rows],
    }
    manifest = {
        "dataset_sha256": fingerprint,
        "counts": {"exact": 20, "paraphrased": 10, "total": 30},
        "label_policy": "One positive designated chunk per question. Other passages remain unjudged.",
        "selection_warning": "Tuning and scoring reuse the same development set; no held-out claim.",
        "questions": [{k: row[k] for k in ("id", "type", "question", "relevant_chunk_ids",
                                           "source_file", "page", "evidence_sha256")}
                      for row in rows],
    }
    for filename, value in [("srw_query_set.json", query_set),
                            ("srw_judgments.json", judgments),
                            ("srw_dataset_manifest.json", manifest)]:
        save(LAB / filename, value)
    print("Exported 30 questions and 30 positive judgments. No inferred negative labels.")
    if not args.upload:
        print("Local export only. --upload verifies corpus evidence and creates SRW resources; no inference.")
        return
    counts = verify_sources(rows)
    state_path = LAB / "srw_resources.json"
    state = json.loads(state_path.read_text()) if state_path.exists() else {"dataset_sha256": fingerprint}
    if state["dataset_sha256"] != fingerprint:
        raise ValueError("Dataset changed; existing resource state must be reviewed.")
    for key, endpoint, payload, result_key in [
        ("query_set_id", "query_sets", query_set, "query_set_id"),
        ("judgment_id", "judgments", judgments, "judgment_id"),
    ]:
        if key not in state:
            result = request("PUT", f"/_plugins/_search_relevance/{endpoint}", payload)
            state[key] = result[result_key]
            save(state_path, state)
        print(f"{key}: {state[key]}")
    if verify_sources(rows) != counts:
        raise ValueError("Corpus counts changed during resource creation.")
    state["verified_corpus_counts"] = counts
    save(state_path, state)
    print("All four corpora verified: 967 passages each; labeled text and metadata match.")
    print("No experiments, searches, model inference, or corpus writes performed.")


if __name__ == "__main__":
    main()
