# Can later judgments change which query wins?

Adding the full question to the keywords won on average in four fixed releases of TREC-COVID. Yet **six topic comparisons changed winner** as human judgments arrived. In three cases the new winner would stay ahead even if every missing grade went against it. The aggregate direction still depends on how unknown grades are handled in each release.

[Explore the six reversals](https://limingrui679-design.github.io/exact-ranked-retrieval/rounds.html) · [Design](PLAN.md) · [Scores and bounds](results.json) · [Review order](queue.csv) · [Source manifest](sources.json)

## What changed on topic 26?

In round 4, appending the question improved the measured nDCG@10 score by 0.2801. At that point only 12 of the 20 distinct returned documents had judgments. Six more received the highest grade. Five of those appeared on the keyword list, including its first result, `g0xy7sxw`. The remaining new grade went to the expanded query. With those grades included the keywords led by **0.1947**.

The two documents still missing grades rank fourth and eighth on the keyword list. Even giving both zero leaves the keywords ahead. The final possible range for expanded minus keywords runs from −0.3590 to −0.1947. The study holds the underlying documents, topics, both top tens and every known earlier grade fixed.

## Four paired comparisons

| Release, 2020 | Unique IDs | Topics | Earlier → later mean difference | Strict reversals | Winners fixed under all completions | Unjudged pairs remaining |
|---|---:|---:|---:|---|---:|---:|
| 10 April | 51,045 | 30 | +0.0808 → +0.0811 | None | 18 → 20 | 53 |
| 1 May | 59,851 | 35 | +0.0550 → +0.0565 | 6 | 23 → 28 | 52 |
| 19 May | 128,162 | 40 | +0.0613 → +0.0344 | 24, 35, 39 | 17 → 26 | 98 |
| 19 June | 157,817 | 45 | +0.0598 → +0.0338 | 26, 44 | 24 → 35 | 88 |

The robust reversals are 39 in round 3 and 26 and 44 in round 4. A transition involving a tie in round 3 is separate. Keeping only the original 30 topics, round 3's mean difference shrank from +0.0490 to +0.0121. Topics recur across releases, so the table reports each release separately.

The point comparison assigns zero gain to unknown grades. The archived rows distinguish them from explicit zeros. For each topic we also use the [exact missing-grade calculation](../touche/README.md) with gains 0, 1 and 3. A shared document gets one grade. Unseen documents outside both lists can change the ideal top ten. An independent dynamic program keeps both extreme numerators for every pair of additional grade counts. Three topics across the first two releases had a changed ideal denominator between snapshots. The later possible mean differences still include zero in every release.

## Which pairs would be useful to review?

For a missing document, write its two rank discounts as a and b, with zero for absence. Its unknown contribution to the raw DCG difference ranges between 0 and 3(b−a) in either order. Observing its grade removes exactly 3|b−a| of interval width. Under equal review costs, sorting these weights is optimal for reducing total width at every budget. The queue objective is raw discounted gain. The nDCG comparison above also accounts for changes in ideal gain.

The primary budget is one quarter of the distinct unjudged union, rounded up. A pair spends a slot even if it never receives a later grade. Equal priorities use topic number then document ID. The two policies below see identical inputs.

| Release | Budget | Full response, gap / best rank | Width removed using later grades, gap / best rank | Later grades found, gap / best rank |
|---|---:|---:|---:|---:|
| 1 | 26 / 103 | 34.9% / 33.9% | 19.2% / 18.1% | 13 / 12 |
| 2 | 21 / 84 | 33.4% / 33.4% | 15.4% / 15.4% | 9 / 9 |
| 3 | 48 / 191 | 39.8% / 38.8% | 21.6% / 21.1% | 27 / 28 |
| 4 | 44 / 173 | 42.2% / 40.7% | 24.6% / 24.0% | 25 / 26 |

All percentages in the table divide by the original uncertainty width. The round 4 advantage in the observed archive was about 0.6 percentage points. The assessors followed their own pooling procedure. A prospective review operation could see different response rates. The [full results](results.json) include three other budgets and uniform review in expectation. Within each queue, `width` assumes full response, `actual_width` credits only observed responses, `retired` divides by all width eventually retired, and `credit` tracks the fraction of absolute change in raw document contributions captured.

## Reproduction and data handling

Use the [NIST releases](https://ir.nist.gov/trec-covid/data.html) and [AllenAI CORD-19 metadata](https://github.com/allenai/cord19). For each round use the corresponding topics and metadata, cumulative grades through that round, and chronological grades for the same document release. Results describe a new comparison on frozen inputs. NIST’s original submission rankings used residual evaluation. Neither query uses judged relevance or assessor narratives for ranking.

1. Verify all 20 source files. Use one UID from the actual metadata per record in the index. Check each UID against the NIST roster. The April roster includes 25 extra distinct strings absent from metadata. No positively judged document is lost. Remove 2, 2, 3 and 0 out-of-collection zero-grade rows in order. Retain the round 4 sentinel −1 as unknown, recorded separately for topic 38. Reject changed earlier grades.
2. Use the longest tokenised title plus abstract per UID, breaking ties by ascending normalised text. Retain UIDs with empty text for collection statistics. Repeating with the first record for each UID reproduces all six reversals. The archive retains IDs, integer scores, grades and counts. Original text remains at its source.
3. Sort UIDs and map them to integers. Apply the established tokenizer, unique query terms and fixed-point BM25 scorer. Rebuild all five native rankers for two queries per topic under both metadata choices. All 3,000 top-ten lists matched an exhaustive Python accumulator in score, ID and order. The metadata check reuses the same topics.
4. Rebuild the analysis from the released tables with Python 3.11 or later. The final command below also downloads the original inputs and rebuilds the lists using C++17. Use a fresh temporary directory for the download.

```sh
make verify
python -m tools.round_reference
python -m tools.round_source "$(mktemp -d)" --download
```

[Native and exhaustive comparison](../../tools/round_source.py) · [Analysis](../../tools/round_analysis.py) · [Independent dynamic program](../../tools/round_reference.py) · [Automated source replay](../../.github/workflows/rounds.yml)
