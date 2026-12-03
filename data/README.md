# SciFact retrieval data

This repository uses the BEIR test distribution of *SciFact* (Wadden et al., 2020). The retrieval task ranks scientific abstracts for a claim. The source contains 5,183 documents and 1,109 claims. We retain the 300 claims listed in the BEIR test judgments, the complete document collection and all 339 test judgments. Document and claim IDs remain their original numeric identifiers. [SciFact paper](https://aclanthology.org/2020.emnlp-main.609/) · [BEIR dataset index and published checksum](https://github.com/beir-cellar/beir#beir-available-datasets) · [Official ZIP](https://public.ukp.informatik.tu-darmstadt.de/thakur/BEIR/datasets/scifact.zip)

| File | Contents |
| --- | --- |
| `docs.tsv.gz` | Headerless. Document ID, tab, tokenized title and abstract. All 5,183 records, sorted by numeric ID. |
| `queries.tsv.gz` | Headerless. Query ID, tab, tokenized claim. All 300 judged test queries, sorted by numeric ID. |
| `titles.tsv.gz` | Headerless UTF-8. Document ID, tab, original case-preserving title. Line breaks and tabs are replaced with a space. All 5,183 document IDs, in the same order as the index. |
| `qrels.tsv` | Headered. Query ID, document ID and source relevance grade, sorted by query then document. Used for evaluation. |

For indexing, we concatenate a document's title, one space and its abstract, lowercase the result, extract ASCII matches to `[a-z0-9]+`, and rejoin with single spaces. A claim is tokenized the same way. All token occurrences and their order are retained. The document collection has 1,167,322 tokens and a 35,734-term vocabulary after tokenization. The 339 test judgments carry grade 1 and refer to 283 distinct documents. An unlisted claim/document pair is unjudged. Corpus and query files contain only IDs and text; judgments are a separate input for metrics.

## Reproduction

```sh
python tools/prepare.py
python tools/prepare.py --fetch
```

The first command checks the distributed files offline, including content hashes, order, referential integrity and counts. The second downloads a pinned copy of the official archive, rebuilds each table from the original JSONL and test judgments, and compares its bytes and manifest. Append `--write --data-dir /path/to/rebuild` to write a separate copy. Use `--raw /path/to/scifact.zip` to read an existing archive. The script has no third-party Python dependencies. It downloads through the system curl client when available and otherwise uses the Python standard library. Each transfer must match the official archive's pinned digest. [Source member hashes, derived content hashes and counts](source.json)

## Attribution and data licenses

David Wadden, Shanchuan Lin, Kyle Lo, Lucy Lu Wang, Madeleine van Zuylen, Arman Cohan and Hannaneh Hajishirzi created SciFact. Nandan Thakur and colleagues distribute the retrieval version in BEIR. The claims and evidence annotations are available under CC BY 4.0. The abstracts originate in Semantic Scholar's S2ORC collection under ODC-By 1.0. The same source terms accompany the corresponding derived tables. Changes here cover tokenization, selection of test claims, TSV formatting and ordering. The repository's software license applies to its code. [Original authors' license statement](https://github.com/allenai/scifact/blob/master/LICENSE.md) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) · [ODC-By 1.0](https://opendatacommons.org/licenses/by/1-0/) · [BEIR paper](https://arxiv.org/abs/2104.08663) · [S2ORC](https://github.com/allenai/s2orc)
