# Exact Ranked Retrieval

**[Live Demo · Paper search](https://ranked-retrieval.limingrui2.chatgpt.site/#papers)**  ·  [Source](product/public/)  ·  [Architecture & walkthrough](product/README.md)  ·  [Test runs](https://github.com/limingrui679-design/exact-ranked-retrieval/actions/workflows/product.yml)

Run a query across five exact rankers. Inspect the score contributions and the work each algorithm skips.

<details>
<summary>Preview on desktop and mobile</summary>

[![Exact Ranked Retrieval · Paper search on desktop](product/screens/desktop.png)](https://ranked-retrieval.limingrui2.chatgpt.site/#papers)

[Mobile view](product/screens/mobile.png) · [Reproduce these results](product/README.md#verification)

</details>

Can an index skip most scoring work and still find exactly the same papers? Five C++17 execution strategies answer 300 SciFact claims against 5,183 papers. An independent Python scorer verifies every returned document ID, rank and integer BM25 score at k = 1, 10 and 100.

[**Explore the benchmark →**](https://limingrui679-design.github.io/exact-ranked-retrieval/) · [Search the corpus locally](#search-the-corpus) · [Evaluation protocol](PROTOCOL.md)

[![Two bar charts compare top-ten work and warm latency for five retrieval methods. WAND adds the fewest scores and the dense accumulator has the lowest median latency.](docs/tradeoff.png)](https://limingrui679-design.github.io/exact-ranked-retrieval/)

**[Which judgments reverse the ranking?](https://ranked-retrieval.limingrui2.chatgpt.site/?view=papers&case=4&count=3#papers)** · [Replication](product/decisions/README.md)

In TREC-COVID round 4, adding relevance judgments reversed the winner on topic 26. Only five of the 20 possible triples of new judgments could settle the result on their own. Change the review budget to see when the evidence becomes decisive.

## Do later human judgments change which query wins?

Across four fixed releases of TREC-COVID, later assessments reversed **six topic comparisons** between keywords and keywords plus the question. Three new winners survived every possible assignment of the remaining grades. On topic 26 in round 4, the expanded query went from a 0.280 lead to a 0.195 deficit in nDCG@10. Both rankings stayed fixed.

[Replay the changes by rank](https://limingrui679-design.github.io/exact-ranked-retrieval/rounds.html) · [Check the 3,000 exact lists and review budgets](results/rounds/README.md)

## Could missing judgments change which query wins?

On **382,545 Touché arguments**, five rankers matched an independent scorer on every one of 490 top-ten lists. A new per-term choice of sparse or dense bounds cut the block-maxima payload from a theoretical 18.87 GiB to 233.69 MiB.

Adding the topic description reduced measured nDCG@10 from 0.3597 to 0.2829. Yet only 132 of the longer queries’ 490 returned slots had judgments. An exact budget calculation found that **16** additional positive labels in the right places could reverse the result. [Inspect the comparison and hypothetical reversal](results/touche/README.md) · [Run the full archive check](.github/workflows/touche.yml)

## Does pruning carry over to NFCorpus?

On a second public benchmark, **323** judged NFCorpus questions searched **3,633** nutrition papers. The same five rankers matched the independent integer BM25 scorer on all **4,845 lists** at k = 1, 10 and 100. At k = 10, best-first blocks used 383,542 posting additions against 470,466 for sequential blocks. Mean nDCG@10 was 0.308 on this corpus. The corpus selector keeps computational cost and human relevance visible together. [Study the second collection](https://limingrui679-design.github.io/exact-ranked-retrieval/#follow-up) · [Read the reproduction protocol](PROTOCOL.md#transfer-to-nfcorpus)

## Does block order matter?

The sequential algorithm reads groups of 64 documents in ID order. The best-first variant sums each block’s maximum possible score, visits promising blocks first, and stops once the next bound falls below the current top-k threshold. Both use the same index and tie-breaking rule. Keeping blocks whose bound equals the threshold protects document-ID ties.

| Top-k cutoff | Blocks skipped in ID order | Blocks skipped best first | Total block decisions |
| ---: | ---: | ---: | ---: |
| 1 | 11,459 | 15,603 | 24,300 |
| 10 | 2,023 | 3,694 | 24,300 |
| 100 | 176 | 413 | 24,300 |

At k = 10, prioritising blocks eliminated **240,919 additional posting-score additions**. Its median latency was **84.9 µs** versus **76.8 µs** for sequential blocks on the benchmark host. Sorting and accessing blocks in a different order introduce work. The dense accumulator was fastest at **29.8 µs**. The archived timings use the original dense block table. The timing harness rotates all five methods over twelve warm repetitions per query. [All query timings](results/latency-by-query.tsv) · [Machine and compiler](results/latency.json) · [Method totals](results/summary.csv)

## How good are the results?

All **4,500 ranked lists** matched the independent scorer. Against human relevance judgments, the shared result reached **0.7876 mean Recall@10** and **0.6605 mean nDCG@10**. The explorer lets you inspect each claim’s ten returned paper titles, scores and relevance annotations. [Query explorer](https://limingrui679-design.github.io/exact-ranked-retrieval/#queries) · [Per-query evaluation](results/per-query.csv)

## Search the corpus

A C++17 compiler, Make and Python 3.11+ run the engine. Pass any free-text query to search titles and abstracts. The web explorer displays the recorded evaluation queries.

```sh
make build/retrieve
python3 tools/search.py "sleep duration memory" --limit 5
python3 tools/search.py "sleep duration memory" --method best_first --limit 5
```

Run the client without arguments for an interactive session, or pipe one query per line with `--jsonl`. The dense scorer is the default. WAND, hash accumulation and both block methods are also selectable. Only the block methods allocate block bounds. On SciFact the native mixed layout uses 3.47 MiB of bound entries, compared with 22.1 MiB for a dense table. Across twelve sampled queries, sending all queries through one client took 0.83 seconds per workload, versus 10.48 seconds when starting a new process each time. [Session timing protocol and trials](results/session-timing.json)

## Reproduce

```sh
make verify
make timing
make session-timing
```

Verification checks corpus hashes, adversarial ties, 5,625 randomised top-k cases and all benchmark rankings against an independently built Python index. Fresh machine-specific measurements go to `build/`. Run `python3 tools/site_data.py --check` to check the interactive data against the measured tables. [Source and licensing](data/README.md) · [WAND paper](https://research.ibm.com/publications/efficient-query-evaluation-using-a-two-level-retrieval-process) · [PISA retrieval algorithms](https://github.com/pisa-engine/pisa) · [Code license](LICENSE)
