# How many missing judgments could change the winner?

**Sixteen additional positive judgments could reverse the comparison.** On 49 Touché topics, appending the public topic description to the question lowered measured nDCG@10 by 0.0768. Yet the longer queries also returned more arguments that assessors had never labelled. We counted how many missing labels it would take to change the sign while holding the actual search results fixed.

[Every returned argument and score](top.csv) · [Per-topic results and bounds](topics.csv) · [Work and quality totals](summary.json) · [Hypothetical labels at the tipping point](stress.json)

## Comparing two ways of asking the same question

| Input | Judged top-ten slots | Mean nDCG@10 | Linear gain | Mean Recall@10 | WAND additions |
|---|---:|---:|---:|---:|---:|
| Question | 212 / 490 | 0.3597 | 0.3643 | 0.2235 | 297,262 |
| Question and description | 132 / 490 | 0.2829 | 0.2819 | 0.1741 | 10,870,612 |

The two lists shared 2.22 arguments per topic on average. The longer version won on 16 topics, lost on 32 and tied on one. WAND made 36.6 times as many score additions. These counts measure computational work. Neither input uses the assessor narrative.

The estimated 95% paired bootstrap interval for the mean nDCG difference was **−0.1359 to −0.0191**. This interval reflects resampling the 49 topics with the published judgments held fixed. Each of 8,192 draws sampled 49 topics with replacement using Python's Random seed 20261219. Both query variants stayed together. The endpoints use the outer order statistics at 2.5% and 97.5%.

## Testing the judgment assumption

The pooled evaluation gives unjudged pairs zero credit. A blank in the rank file denotes a missing judgment. An explicit zero denotes a known grade. Across the union of both rankings there are 871 distinct topic–argument pairs, including **601 blanks**. Assign each missing pair a single possible grade from 0, 1 or 2, used consistently in both lists. Each topic's ideal ranking must change with its completed grades.

For each document, subtract the question's rank discount from the longer query's discount. An absent document contributes zero on that side. This difference multiplies the gain from its grade. At fixed numbers of twos and ones, the largest numerator comes from assigning twos to the largest differences, then ones to the next largest. Reversing the order gives the smallest numerator. Documents outside both lists can change only the ideal denominator. Trying every on-list grade count and the two extreme off-list denominators therefore gives the exact range. Each topic has its own grades, so its extremum can be attained independently.

The mean difference can range from **−0.5516 to +0.5868**. Topic 38 had the largest observed drop, −0.5312, yet its upper bound reached +0.3242. Only topic 43 favoured the longer query under every possible completion. The range describes sensitivity to unknown labels. The bootstrap describes a separate source of uncertainty.

For a tighter stress test, start with all missing pairs at zero and count the new positive pairs. For each topic and budget, enumerate grade counts and retain the best achievable difference using the same ordering argument. Include up to ten off-list positives, enough to saturate the ideal top ten. A dynamic program allocates the budget across topics. At each step it maximises the sum of the previous topics' best score and the next topic's score over the possible budget splits.

| Maximum additional positives | Best attainable mean difference |
|---:|---:|
| 0 | −0.076793 |
| 15 | −0.001746 |
| 16 | +0.002746 |

The saved example assigns grade 2 to 16 previously unjudged pairs, one per topic, leaving every other blank at zero. These are hypothetical assignments, stored separately from assessor labels. They show why collecting more judgments could matter. They do not predict how assessors would grade those arguments.

## Scaling exact retrieval

The complete collection contains 382,545 documents, 115,861,481 tokens and 423,626 distinct terms. All **490** top-ten lists from five native methods, two inputs and 49 topics matched a separate exhaustive Python accumulator at every rank, external ID and integer score. That accumulator keeps only postings addressed by the query batch, with full document lengths and full collection frequencies. The native index contains the entire vocabulary and supports new queries.

A dense table would allocate 5,978 block maxima for every term. The native index counts occupied blocks **after** rounding and removing zero contributions. For each term it stores either one 64-bit maximum per block or sorted pairs of block number and maximum. A missing pair means zero. The sparse representation wins only when its payload is strictly smaller. In either layout a block tied at the current threshold is still eligible.

- **422,206 terms** use 11,070,973 sparse pairs. The remaining 1,420 terms use 8,488,760 dense slots.
- On a 64-bit host the resulting payload is 245,045,648 bytes, **98.79% below** the 20,259,489,824 bytes implied by a full dense table. This comparison counts logical bound entries only. It excludes postings, vector metadata, spare capacity and other process memory.
- Sparse lookups use binary search. Lower storage does not establish a latency improvement. Historical SciFact measurements used the earlier dense table.

## Data and replication

Use the [BEIR release](https://github.com/beir-cellar/beir#beir-available-datasets) of [Touché 2020](https://downloads.webis.de/publications/papers/bondarenko_2020e.pdf). The [v2 catalogue entry](https://ir-datasets.com/beir.html#beir/webis-touche2020/v2) distinguishes this archive from an earlier set of judgments. The archive MD5 is `46f650ba5a527fc69e0a6521c5a23563`. The replay checks the SHA-256 before reading it. The tables retain IDs, ranks, scores, grades and aggregates. The source text stays with its distributors.

Use all 49 topic texts, then repeat with the supplied description appended. Flatten each argument's title and text using the original tokenizer. Numeric IDs follow lexicographic source-ID order. The engine uses the original fixed-point BM25 parameters and 64-document blocks. The scorer reads all 2,214 judgments after checking the five methods. These contain 1,282 zeros, 296 ones and 636 twos. Recall counts positive pairs. Primary nDCG uses gains 0, 1, 3 with discount 1/log₂(rank + 1). The linear column changes the gains to 0, 1, 2.

From the repository root on a 64-bit machine with C++17 and Python 3.11+:

```sh
make verify
make sanitize
python3 tools/touche_stress.py
cache=$(mktemp -d)
curl -fL --retry 3 https://public.ukp.informatik.tu-darmstadt.de/thakur/BEIR/datasets/webis-touche2020.zip -o "$cache/touche.zip"
python3 tools/touche.py "$cache/touche.zip"
```

The first three commands run offline. They test both storage layouts, independently rescore the released rankings, exhaustively enumerate tiny label completions and replay the reversal assignment. Rebuilding the index, work counts and rankings requires the final archive command. Allow several minutes and at least 1 GB of temporary disk space. The [manual workflow](../../.github/workflows/touche.yml) repeats the source check on Linux.
