# Exact Ranked Retrieval

**Can an index skip most of the scoring work and still return exactly the same papers?** This C++17 search engine implements four ways to evaluate the same BM25 query. It comes with a searchable collection of **5,183 scientific papers**, 300 judged queries and an independent Python scorer. You can search by title keywords or a text query and see the resulting paper titles.

All four implementations matched the independent scorer at every rank and integer score across **3,600 lists** (300 queries × 3 cutoffs × 4 methods). At top ten, WAND reduced posting-score additions from **4,482,392 to 324,361**. The contiguous exhaustive accumulator was nevertheless fastest on this corpus. [Deterministic results](results/summary.csv) · [Measured latency](results/latency.json)

## Search

Use a C++17 compiler, Make and Python 3.11 or later. All dependencies for searching and verification are in the language standard libraries.

```sh
make build/retrieve
python3 tools/search.py "sleep duration memory" --limit 5
```

Run the client without query words to search repeatedly in a terminal. To send one query per line and return paper IDs, original titles and integer scores, use:

```sh
printf 'sleep duration memory\nexercise cognition\n' | python3 tools/search.py --jsonl -k 3
```

The client builds one index per process. Every query runs the dense accumulator by default. Choose another exact implementation with `--method wand`, `--method block_max` or `--method exhaustive`. Only the block method allocates per-term block maxima. For 35,734 terms and 81 blocks, the other methods avoid 2,894,454 eight-byte entries (22.1 MiB of table payload). The returned scores use lexical matches in the title and abstract.

## What the engine does

All four methods use the same precomputed term impacts. Each BM25 contribution is rounded to the nearest millionth and accumulated as an integer. Hits sort by descending score and then ascending external document ID. A pruning bound must preserve equal-score candidates.

| Method at top ten | How it scores documents | Candidates scored | Posting scores added |
| --- | --- | ---: | ---: |
| Hash accumulator | Adds all matching postings into a hash table | 1,434,915 | 4,482,392 |
| Dense accumulator | Adds the same postings into a contiguous score array | 1,434,915 | 4,482,392 |
| WAND | Uses per-term maxima to move cursors past documents that cannot reach the heap threshold | 67,871 | 324,361 |
| Block bounds | Sums term maxima for groups of 64 adjacent documents and skips an entire group when its bound is too low | 1,321,051 | 4,214,565 |

WAND saved scoring work on every top-ten query, while also performing **1,640,432 bound checks and 1,064,816 seeks** over the workload. The block rule skipped **2,023 of 24,300** groups at top ten. At top one it skipped 11,459 groups, and at top 100 it skipped 176. Retaining more results lowers the heap threshold and leaves fewer groups eligible for pruning. [C++ implementation](src/engine.hpp) · [Per-query counters](results/per-query.csv) · [WAND paper](https://research.ibm.com/publications/efficient-query-evaluation-using-a-two-level-retrieval-process)

## Ranking quality

At top ten, the shared ranking achieved **0.7876 mean Recall@10** and **0.6605 mean nDCG@10** against the BEIR SciFact relevance judgments. The ten documents and their integer scores matched for all 300 queries. The first comparison measures retrieval against human judgments; the exactness audit compares algorithms against the specified scoring rule. [Top-ten paper IDs and scores](results/top10.tsv.gz) · [Independent scorer](tools/audit.py)

## Latency on the benchmark host

The timed run used an Apple M4 and Apple Clang 21, with a shared warm index and pre-tokenized queries. Each of four methods ran 12 times per query, rotating the order. Times below summarize the per-query medians in microseconds. The timed interval includes ranking and work-counter updates. Index construction, tokenization, and output to disk take place outside it.

| Method | Median (µs) | p95 (µs) |
| --- | ---: | ---: |
| Hash accumulator | 633.7 | 956.3 |
| Dense accumulator | **49.8** | **83.5** |
| WAND | 304.4 | 1,382.7 |
| Block bounds | 91.7 | 217.0 |

The dense method wins at both the median and the 95th percentile despite adding more posting scores. For this 5,183-document index, score additions alone would have led to the wrong choice of execution strategy. [Per-query measurements](results/latency-by-query.tsv) · [Timing harness](src/timing.cpp)

**End-to-end search.** A separate experiment sent 12 evenly spaced benchmark queries through the public Python client. With the same dense scorer, 12 separate invocations took 10.48 seconds per workload at the median across four runs. Sending the same queries through one process took 0.83 seconds. This includes Python startup, unpacking the corpus, building the index, looking up titles and writing JSON. The 120 document IDs and integer scores matched the independent scorer on every run. [Trial times and query IDs](results/session-timing.json)

## Verify and reproduce

```sh
make verify
make timing
make session-timing
```

Verification checks the data, runs adversarial and random small-corpus tests, rebuilds an exhaustive index independently in Python, and audits IDs, scores, counters and relevance metrics at k = 1, 10 and 100. The relevance file is supplied only to the evaluator. `make timing` writes fresh, machine-specific measurements under `build/timing-results/`. [Evaluation protocol](PROTOCOL.md) · [Rebuilding the data](data/README.md)

The [MIT License](LICENSE) covers the code. SciFact claims and annotations are distributed under CC BY 4.0, and the paper corpus originates in S2ORC under ODC-By 1.0. The [data guide](data/README.md) credits the authors and specifies the source terms for each table.
