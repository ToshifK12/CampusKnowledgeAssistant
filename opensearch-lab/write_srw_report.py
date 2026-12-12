"""Render completed SRW experiment and independent evaluation reports; no network."""
import json

from prepare_srw import LAB


def main():
    result = json.loads((LAB / "srw_eval_results.json").read_text())
    optimizers = {kind: json.loads((LAB / f"srw_{kind}_optimizer_results.json").read_text())
                  for kind in ["dense", "sparse"]}
    usage = json.loads((LAB / "srw_dense_usage.json").read_text())
    lines = [
        "# SRW Hybrid Optimizer experiment", "",
        f"Independent check completed (UTC): {result['completed_at_utc']}", "",
        "## Setup and selection", "",
        "- OpenSearch 3.10.0, Search Relevance plugin 3.10.0.0, single node and one corpus shard.",
        "- SRW was installed and enabled already. No Compose changes or enabling flag were needed.",
        "- Same 30 questions: 20 exact-style and 10 paraphrased; one existing positive designated chunk per question.",
        "- Imported query set and IMPORT_JUDGMENT list; no LLM judge, inferred negatives, or new labels.",
        "- Dense: exactly two clauses, match(text, OR) + neural(embedding), Experiment A OpenAI remote model.",
        "- Sparse: exactly two clauses, match(text, OR) + neural_sparse(sparse_embedding), local v2-distill 1.0.0.",
        "- Dense index: campus-lab-ingest-openai-v1. Sparse index: campus-lab-sparse-v2-distill-v1.",
        "- Result size 20, dense k=20, hybrid pagination_depth=20; no corpus reindexing or default-pipeline changes.",
        "- Each HYBRID_OPTIMIZER completed all 2,460 query-variants: 82 settings times 30 questions.",
        "- Grid: min_max/l2 with arithmetic, geometric, or harmonic mean; z_score with arithmetic mean only;",
        "  eleven keyword/neural weight pairs from 0/1 through 1/0. RRF uses constants 1, 5, 10, 20, 60 and equal weights.",
        "- SRW produces scored variants. Our explicit selection rule is highest macro NDCG@20, then MRR@20,",
        "  then lexical parameter string for a deterministic remaining tie. It does not optimize Recall@5 directly.", "",
        "## Selected settings and SRW scores", "",
        "| Run | Selected parameters | SRW average NDCG@20 |", "|---|---|---:|",
    ]
    for kind, report in optimizers.items():
        best = report["best"]
        lines.append(f"| {kind} | `{best['parameters']}` | {best['summary']['all']['ndcg_at_20']:.4f} |")
    lines += ["", "Each cell below is Recall@5 / MRR@20, recomputed from SRW's saved document rankings.", "",
              "| SRW selected variant | Exact (20) | Paraphrased (10) | Overall (30) |",
              "|---|---:|---:|---:|"]
    def cells(summary):
        return " | ".join(f"{summary[g]['recall_at_5']:.2%} / {summary[g]['mrr_at_20']:.4f}"
                          for g in ["exact", "paraphrased", "all"])
    for kind, report in optimizers.items():
        lines.append(f"| {kind} live neural | {cells(report['best']['summary'])} |")
    lines += ["", "## Independent evaluation versus saved hand-tuned runs", "",
              "Same Python metrics helper as the earlier evaluations. Dense uses existing cached OpenAI query vectors",
              "through knn, rather than invoking the paid neural model again. Sparse uses live local neural_sparse.",
              "Both use request-local search pipelines matching the selected settings. No named pipeline is replaced.", "",
              "| Method | Exact (20) | Paraphrased (10) | Overall (30) |", "|---|---:|---:|---:|"]
    for label, summary in result["saved_baselines"].items():
        lines.append(f"| {label} | {cells(summary)} |")
    for kind in ["dense", "sparse"]:
        lines.append(f"| SRW pick independently checked: {kind} | {cells(result['summary'][kind])} |")
    lines += ["", "## Observations", "",
              "- Both SRW picks improve overall MRR relative to the requested saved hand-tuned comparators,",
              "  but neither improves overall Recall@5 in the independent check: dense ties the original baseline; sparse drops.",
              "- Sparse independent scores exactly match SRW's saved rankings at the aggregate metric level.",
              "- Dense cached-vector check differs from SRW's live remote-neural results. Changes occur for Q07, Q23, Q24, Q28.",
              "  Q24's designated passage moves from rank 8 to rank 4, accounting for the additional top-five hit.",
              "  The causal source of these differences was not isolated; do not present cached knn as bit-for-bit neural reproduction.",
              "- The original dense hand-tuned baseline uses copied PostgreSQL vectors. The optimizer uses Experiment A's",
              "  regenerated document vectors. The saved A 70/30 row provides a same-index comparison, not a simultaneous control.", "",
              "## Usage and integrity", "",
              f"- Dense ML Commons prediction counter increased by {usage['predict_count_delta']:,}; sparse used no remote calls.",
              "- Questions total 497 tiktoken tokens. At $0.02 per million input tokens, 82 repetitions imply an estimated",
              "  $0.00081508 embedding cost. This is an estimate, not an invoice or independently verified HTTP-call count.",
              "- Independent check added zero remote predictions (counter unchanged), using cached dense queries and local sparse inference.",
              "- All four corpus indexes retain 967 passages. Labeled source text, hashes, pages, and filenames were checked",
              "  before and after the independent evaluation; index settings were unchanged. No corpus-write API was used.",
              "- Only SRW evaluation resources and lab files were created. PostgreSQL and main application files were not modified.",
              "- Docker lab services were started; no new model download was required. Experiment scripts do not commit or push.", "",
              "## Limitations", "",
              "- Settings were selected and scored on the SAME small development set: these are tuning results, not held-out gains.",
              "- Only one positive chunk per question is labeled. Unjudged passages are not verified negatives; alternate valid evidence may count as misses.",
              "- Questions share chunks; ten paraphrases cover only ten of the twenty originals, changing group question mix.",
              "- Selection uses NDCG@20, which differs from Recall@5; no single setting is best for every objective.",
              "- Selection uses the precision of SRW's stored NDCG values, followed by our explicit MRR tie-break.",
              "- Comparators are saved earlier runs, not simultaneous reruns. Dense query paths and document-vector provenance differ as described above.",
              "- Candidate depth, approximate HNSW retrieval, model/tokenizer differences, pruning, normalization and ties are not isolated effects.",
              "- Sparse tokenizer truncation and lost evidence spans remain unmeasured; catalog page 84 remains excluded.",
              "- No answer generation, BGE reranking, answer-accuracy measurement, production validation, or controlled performance benchmark.",
              "- The separate relevance agent is marked experimental in 3.10 docs; the checked optimizer page does not carry that label.", "",
              "## Reproduce", "", "Run from opensearch-lab with the existing lab environment and indexes available.", "",
              "```bash", ".venv/bin/python prepare_srw.py --upload",
              ".venv/bin/python prepare_srw_configs.py --upload",
              "# Explicitly launches an optimizer only if its ID is absent from srw_resources.json:",
              ".venv/bin/python run_srw_optimizer.py sparse --start",
              "# PAID remote query embedding requests:",
              ".venv/bin/python run_srw_optimizer.py dense --start",
              "# Collect only after COMPLETED; incomplete grids cannot produce a winner:",
              ".venv/bin/python collect_srw_results.py sparse",
              ".venv/bin/python collect_srw_results.py dense",
              "# Cached dense vectors required; this does not fall back to paid calls:",
              ".venv/bin/python eval_srw.py", ".venv/bin/python write_srw_report.py", "```", "",
              "srw_resources.json stores cluster-specific IDs, not portable deployment state. On a different cluster,",
              "review those IDs and the prerequisite Experiment A/B model caches before uploading; do not blindly reuse them.",
              "Do not delete experiment IDs merely to poll: that would permit another paid dense run.", "",
              "## Evidence and references", "",
              "- srw_dense_raw_results.json / srw_sparse_raw_results.json: all saved query-variant results.",
              "- srw_dense_optimizer_results.json / srw_sparse_optimizer_results.json: complete grid and explicit selection.",
              "- srw_eval_results.json: independent rankings, group metrics, and integrity checks.",
              "- srw_dense_usage.json / srw_cost_estimate.json: counter delta and pre-run estimate.",
              "- [OpenSearch 3.10 optimizer](https://docs.opensearch.org/3.10/search-plugins/search-relevance/optimize-hybrid-search/)",
              "- [Release-pinned grid source](https://github.com/opensearch-project/search-relevance/blob/3.10.0.0/src/main/java/org/opensearch/searchrelevance/experiment/ExperimentOptionsForHybridSearch.java)",
              "- [OpenAI embedding pricing](https://developers.openai.com/api/docs/models/text-embedding-3-small)"]
    (LAB / "srw_results.md").write_text("\n".join(lines) + "\n")
    print("Wrote srw_results.md from completed reports; no network calls.")


if __name__ == "__main__":
    main()
