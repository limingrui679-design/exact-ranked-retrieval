# Benchmark design

The system returns scientific papers for a text query. It has two distinct evaluation questions. Do faster algorithms recover exactly the same ordered list as a full scoring pass? How well does that common list recover the papers identified by the dataset curators?

## Data and scores

Use the full BEIR SciFact corpus and its judged test queries. The BEIR test queries correspond to the original labelled SciFact development data. Keep the published relevance judgments out of index construction, query selection beyond the declared split, and retrieval decisions. Tokenize lowercase ASCII words and digits. Retain document term frequency and give each distinct query term one vote.

Use BM25 with k1 = 1.2 and b = 0.75. IDF is log(1 + (N − df + 0.5)/(df + 0.5)). Use the complete corpus for document frequencies and mean document length. Round every positive term-document contribution to the nearest millionth before accumulation (ties round up). Return positive integer totals in descending order, breaking ties by ascending external document ID. This fixed-point score defines the reference ranking.

## Methods and verification

1. Compare full postings accumulation, document-at-a-time WAND pruning with term maxima and a separate block bound over groups of 64 consecutive documents in numeric ID order. Prune using admissible upper bounds and preserve score ties.
2. Evaluate k = 1, 10 and 100 on identical queries, retain top-ten outputs, and check every rank and integer score against a separate Python scorer. Include empty and unseen terms, duplicate query terms, adversarial ties, non-contiguous document IDs and small collection sizes in tests.
3. Distinguish posting contributions scored, candidate documents evaluated, bound checks and seeks. Retrieve without ground-truth input. Score recall and normalized discounted cumulative gain against qrels after the runs.
4. For timing, load one shared in-memory index, warm up, rotate method order across queries and repeats, time individual queries without file I/O and consume the results. Report the median and 95th-percentile of per-query median durations, the machine and the compiler. These are observations on the benchmark host. Rankings and work counters are the deterministic checks.

Before collecting timings, add a second exhaustive baseline with a contiguous document-score array. This isolates the effect of a faster accumulation layout from the effect of pruning. Include both exhaustive variants in exactness and work checks alongside WAND and block bounds.
