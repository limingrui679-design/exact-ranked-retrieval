"""Read the frozen TREC-COVID releases and rebuild native and reference rankings."""

import argparse
import csv
import hashlib
import json
import re
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from array import array
from collections import Counter, defaultdict
from pathlib import Path

from tools import audit, touche
from tools.audit import require
from tools.prepare import tokens

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results" / "rounds"


def verify(path, expected):
    h = hashlib.sha256()
    with path.open("rb") as src:
        for chunk in iter(lambda: src.read(1024 * 1024), b""):
            h.update(chunk)
    require(
        path.stat().st_size == expected["bytes"]
        and h.hexdigest() == expected["sha256"],
        f"unexpected source bytes for {path.name}",
    )


def sources(directory, download):
    if download:
        directory.mkdir(parents=True, exist_ok=True)
    for name, info in json.loads((OUT / "sources.json").read_text()).items():
        dest = directory / name
        if download and not dest.exists():
            partial = dest.with_suffix(dest.suffix + ".part")
            for _ in range(4):
                result = subprocess.run(
                    [
                        "curl",
                        "--fail",
                        "--silent",
                        "--show-error",
                        "--location",
                        "--proto",
                        "=https",
                        "--max-time",
                        "360",
                        "--continue-at",
                        "-",
                        "--output",
                        partial,
                        info["url"],
                    ],
                    check=False,
                )
                if not result.returncode:
                    break
            verify(partial, info)
            partial.replace(dest)
        verify(dest, info)


def load_metadata(path, roster):
    # Some releases have several records per UID. Never let them compete for ranks.
    primary, first = {}, {}
    n = 0
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            uid = row["cord_uid"]
            require(re.fullmatch("[a-z0-9]{8}", uid) and uid in roster, "unknown UID")
            text = tokens(row["title"] + " " + row["abstract"])
            first.setdefault(uid, text)
            if uid not in primary or (-len(text.split()), text) < (
                -len(primary[uid].split()),
                primary[uid],
            ):
                primary[uid] = text
            n += 1
    return primary, first, n


def load_queries(path, i):
    queries = {}
    for row in ET.parse(path).getroot().findall("topic"):
        t = int(row.get("number"))
        short = tokens(row.findtext("query"))
        extra = tokens(row.findtext("question"))
        require(short and extra and 2 * t not in queries, "invalid topic")
        queries[2 * t] = short
        queries[2 * t + 1] = short + " " + extra
    require(set(queries) == set(range(2, 2 * (26 + 5 * i))), "incomplete topic set")
    return queries


def ranked(folder, docs, queries, engine):
    ids = sorted(docs)
    lengths = array("I")
    lists = {
        t: (array("I"), array("I")) for text in queries.values() for t in text.split()
    }
    with (folder / "docs").open("w") as out:
        for idx, uid in enumerate(ids):
            text = docs[uid]
            print(idx, text, sep="\t", file=out)
            terms = text.split()
            lengths.append(len(terms))
            for token, count in Counter(t for t in terms if t in lists).items():
                lists[token][0].append(idx)
                lists[token][1].append(count)
    with (folder / "queries").open("w") as out:
        for key, text in sorted(queries.items()):
            print(key, text, sep="\t", file=out)
    expected = touche.oracle(queries, lengths, lists)
    del lists
    subprocess.run(
        [
            engine,
            "--docs",
            folder / "docs",
            "--queries",
            folder / "queries",
            "--k",
            "10",
            "--rankings",
            folder / "ranks",
            "--work",
            folder / "work",
        ],
        check=True,
    )
    work = audit.validate_outputs(
        audit.read_tsv(folder / "ranks"),
        audit.read_tsv(folder / "work"),
        10,
        expected,
        queries,
    )
    results = {
        q: [(ids[d], s) for d, s in hits] for q, (hits, _, _) in expected.items()
    }
    require(all(len(v) == 10 for v in results.values()), "short list")
    return results, {
        "tokens": sum(lengths),
        "lists": len(work),
        "empty": lengths.count(0),
        "additions": {
            method: sum(
                w["posting_scores_added"] for (_, m), w in work.items() if m == method
            )
            for method in audit.METHODS
        },
    }


def grades(path, ids, queries):
    seen = set()
    removed = []
    unassessed = []
    out = defaultdict(dict)
    for line in path.read_text().splitlines():
        t, _, d, g = line.split()
        t, g = int(t), int(g)
        require(
            2 * t in queries and (t, d) not in seen and g in (-1, 0, 1, 2),
            "malformed label",
        )
        seen.add((t, d))
        if g == -1:
            unassessed.append((t, d))
        elif d not in ids:
            require(g == 0, "missing judged positive")
            removed.append((t, d))
        else:
            out[t][d] = g
    return out, removed, unassessed


def build(directory, i, engine):
    queries = load_queries(directory / f"topics-rnd{i}.xml", i)
    roster = (directory / f"docids-rnd{i}.txt").read_text().splitlines()
    docs, first, n = load_metadata(directory / f"metadata{i}.csv", set(roster))
    with tempfile.TemporaryDirectory() as scratch:
        main, m = ranked(Path(scratch), docs, queries, engine)
        control, c = ranked(Path(scratch), first, queries, engine)
    # Ranking and native-vs-oracle checks are complete before parsing the qrels.
    early, removed, invalid = grades(
        directory / f"qrels-covid_d{i}_j0.5-{i}.txt", docs, queries
    )
    late, missing, pending = grades(
        directory / f"qrels-covid_d{i}_j0.5-5.txt", docs, queries
    )
    require(not missing and len(removed) == (2, 2, 3, 0)[i - 1], "roster mismatch")
    require(
        not invalid and pending == ([(38, "9hbib8b3")] if i == 4 else []),
        "unexpected negative grade",
    )
    topics = []
    for t in sorted(q // 2 for q in queries if q % 2 == 0):
        a, b = early[t], late[t]
        require(a.items() <= b.items(), "changed judgment")

        def compact(ranked_lists, t=t, a=a, b=b):
            return [
                [[uid, score, a.get(uid), b.get(uid)] for uid, score in ranked_lists[q]]
                for q in (2 * t, 2 * t + 1)
            ]

        top = compact(main)
        alt = compact(control)
        topics.append(
            dict(
                topic=t,
                counts=[
                    [list(labels.values()).count(g) for g in (0, 1, 2)]
                    for labels in (a, b)
                ],
                top=top,
                **({"first": alt} if alt != top else {}),
            )
        )
    return {
        "release": i,
        "documents": len(docs),
        "records": n,
        "roster_rows": len(roster),
        "roster_only": len(set(roster) - docs.keys()),
        "removed_zero": removed,
        "negative_grades_omitted": pending,
        "primary": m,
        "first": c,
        "topics": topics,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--engine", type=Path, default=ROOT / "build/retrieve")
    args = parser.parse_args()
    sources(args.directory, args.download)
    for i in range(1, 5):
        result = build(args.directory, i, args.engine.resolve())
        raw = json.dumps(result, sort_keys=True, separators=(",", ":")) + "\n"
        dst = OUT / f"release-{i}.json"
        if args.write:
            dst.write_text(raw)
        else:
            require(dst.read_text() == raw, f"mismatch on release {i}")
        print(
            "Release",
            i,
            result["documents"],
            "UIDs",
            2 * result["primary"]["lists"],
            "lists checked",
            flush=True,
        )


if __name__ == "__main__":
    main()
