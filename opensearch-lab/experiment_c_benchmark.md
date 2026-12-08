# Experiment C: CPU feasibility benchmark

Model: opensearch-project/opensearch-neural-embed-v1 (597,875,712 parameters).
Runtime: native macOS CPU, float32, 4 threads, one passage at a time.
Outputs: 2,048-dimensional normalized vectors, published projection and query prompt.
No indexes created, no full ingestion, and no paid API calls.

| Sample chunk | Model tokens | Seconds |
|---|---:|---:|
| 469 | 95 | 9.58 |
| 467 | 523 | 10.57 |
| 985 | 359 | 9.88 |
| 993 | 518 | 10.85 |
| 73 | 512 | 10.48 |

Mean passage time: 10.27 seconds.
Prompted query time: 9.93 seconds.
Download plus model load: 169.6 seconds.
Extrapolated 967-passage compute time from sample mean: 2.76 hours.
Sample-min/max scenarios: 2.57–2.91 hours.

The min/max scenarios are not a confidence interval. These are five nonrandom samples;
full-corpus token mix, indexing overhead, swapping, temperature, and other applications can change throughput.
The model was run outside Docker after temporarily stopping lab Dashboards and unloading the lab sparse model.
The benchmark process exited before those lab services were restored. Existing indexes were not modified.
Process RSS is recorded in the JSON report; it excludes Docker and filesystem caches and is not total model footprint.
The model is feasible for a small CPU test, but a full run is a multi-hour operation on this laptop.
Downloaded weights/cache and .venv-cpu are ignored by Git and are confined to the lab.
