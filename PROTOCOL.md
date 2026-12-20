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

## Public search client follow-up

Use the method with the lowest observed median warm ranking latency (dense) as the default on this shipped corpus. A session constructs one in-memory index for its stream of queries. Exercise all four selectable methods and check all 300 judged queries via the public default client against the stored independent top-ten scores.

Measure end-to-end processes separately from the original in-memory ranking timings. Take every 25th row of the 300-query test file to obtain 12 fixed inputs. Use the dense scorer and top ten for both arms. Start 12 fresh clients in one arm and send all 12 queries to one client in the other. Alternate arm order over four paired runs on the same host. Time from process invocation through receipt of the JSON; check exact result IDs and integer scores against the independent scorer after stopping the timer.

## Visiting the strongest blocks first

Use the same 64-document blocks and the same sum of query-term score bounds as the sequential block method. Compare visiting blocks in ID order against descending bound order, breaking equal bounds by ascending block number. Stop when the largest remaining bound is strictly below the heap threshold. Both policies pay for computing the block bounds and use identical within-block scoring. Use the full existing corpus, all 300 queries and the same three cutoffs. Compare blocks skipped, additions, ranks and scores. Retime all five methods in the same warm-index session and retain per-query medians. The elapsed times include ordering the blocks.

## Transfer to NFCorpus

The archive is the public [BEIR NFCorpus distribution](https://public.ukp.informatik.tu-darmstadt.de/thakur/BEIR/datasets/nfcorpus.zip), originally released for [full-text retrieval from consumer questions](https://www.cl.uni-heidelberg.de/statnlpgroup/nfcorpus/). The replay checks its complete SHA-256, retains all 3,633 documents and uses only the 323 queries with test judgments. Numeric suffixes of the unique MED and PLAIN identifiers are preserved separately for documents and queries. The tokenizer, BM25 impact scale, pruning rules, block size, tie order and three cutoffs are inherited from SciFact. Graded relevance uses the archive’s judgments with unlisted pairs scored zero. Work is counted directly; this transfer does not time the new corpus.

```sh
curl -fL https://public.ukp.informatik.tu-darmstadt.de/thakur/BEIR/datasets/nfcorpus.zip -o /tmp/nfcorpus.zip
make build/retrieve
python tools/corpus_transfer.py /tmp/nfcorpus.zip
```

For an automatic replay, run `python tools/corpus_transfer.py --fetch`. A connection timeout or an unavailable UKP archive triggers a fallback to BEIR's pinned [documents and queries](https://huggingface.co/datasets/BeIR/nfcorpus/tree/e28763e68d85db0fa71652ba3c4afabf8c5b3bb7) and [test judgments](https://huggingface.co/datasets/BeIR/nfcorpus-qrels/tree/a451b3b26d3ae1358f259c1a3a4dd61fcea35a65). Run `python tools/corpus_transfer.py --mirror` to check that route explicitly. Both paths verify [the same three uncompressed file digests](tools/nfcorpus_source.py) before the rankers run. A checksum mismatch stops the replay.

[Every operating point](results/nfcorpus.csv) · [Independent reference implementation](tools/audit.py)

## Sparse block storage and Touché

The native index can represent the maximum term impact per block as a dense row or as sorted positive entries. It selects the smaller payload per term and breaks size ties in favour of the dense row. The new C++ tests force the original dense representation on the same documents and check every block maximum, top-k results and work counters. Add `--storage path.tsv` to the native batch command to record representation sizes. The published timing runs and the original web demo retain their historical configurations.

The [Touché transfer](results/touche/README.md) uses the full v2 archive and a fixed cutoff of ten for five methods. It compares the question with a second query that appends the supplied description. A paired topic bootstrap uses the published judgments. A separate sensitivity analysis permits each unjudged topic–argument pair to receive a consistent grade in both rankings. It computes sharp bounds and the smallest number of hypothetical positives able to reverse the observed ordering.

## Fixed rankings across two judgment pools

[Four TREC-COVID releases](results/rounds/README.md) add actual later assessments to the earlier counterfactual stress test. Each release has a matched pair of judgment files, identical input texts within each arm, a second document resolution rule and a review queue that cannot use later grades. The [design](results/rounds/PLAN.md) defines the comparison and the 25% primary budget.
