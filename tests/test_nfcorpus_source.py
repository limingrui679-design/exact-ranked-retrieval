import gzip
import hashlib
import io
import subprocess
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from tools import nfcorpus_source as src


def digest(data):
    return hashlib.sha256(data).hexdigest()


class SourceChecks(unittest.TestCase):
    def setUp(self):
        self.data = {
            "corpus.jsonl": b"paper\n",
            "queries.jsonl": b"question\n",
            "qrels/test.tsv": b"1\t2\t1\n",
        }
        buf = io.BytesIO()
        with ZipFile(buf, "w") as z:
            for path, data in self.data.items():
                z.writestr("nfcorpus/" + path, data)
        self.archive = buf.getvalue()
        self.parts = {
            k: gzip.compress(v, mtime=0)
            for k, v in self.data.items()
            if k.endswith(".jsonl")
        }
        self.files = {src.COLLECTION + k + ".gz": v for k, v in self.parts.items()}
        self.files[src.JUDGMENTS + "test.tsv"] = self.data["qrels/test.tsv"]
        self.files[src.UKP] = self.archive
        p = patch.multiple(
            src,
            ARCHIVE=digest(self.archive),
            MEMBERS={k: digest(v) for k, v in self.data.items()},
            GZIP_FILES={k: digest(v) for k, v in self.parts.items()},
        )
        p.start()
        self.addCleanup(p.stop)

    def test_ukp_and_hub_have_identical_members(self):
        with patch.object(src, "download", side_effect=self.files.__getitem__) as get:
            self.assertEqual(src.fetch(), self.data)
            get.assert_called_once_with(src.UKP)
            self.assertEqual(src.mirror(), self.data)

    def test_timeout_uses_pinned_files(self):
        def outage(url):
            if url == src.UKP:
                raise subprocess.CalledProcessError(28, "curl")
            return self.files[url]

        with patch.object(src, "download", side_effect=outage) as get:
            self.assertEqual(src.fetch(), self.data)
            self.assertEqual(get.call_count, 4)

    def test_wrong_archive_and_tls_failure_stop_immediately(self):
        with patch.object(src, "download", return_value=b"wrong") as get:
            with self.assertRaisesRegex(ValueError, "archive"):
                src.fetch()
            get.assert_called_once_with(src.UKP)
        with patch.object(
            src, "download", side_effect=subprocess.CalledProcessError(60, "curl")
        ) as get:
            with self.assertRaises(subprocess.CalledProcessError):
                src.fetch()
            get.assert_called_once_with(src.UKP)

    def test_each_mirror_member_is_pinned(self):
        for url in self.files:
            if url == src.UKP:
                continue
            with (
                self.subTest(url=url),
                patch.object(
                    src,
                    "download",
                    side_effect={**self.files, url: b"unexpected"}.__getitem__,
                ),
                self.assertRaisesRegex(ValueError, "checksum"),
            ):
                src.mirror()

    def test_both_routes_check_the_uncompressed_bytes(self):
        with (
            patch.dict(src.MEMBERS, {"queries.jsonl": digest(b"other release")}),
            patch.object(src, "download", side_effect=self.files.__getitem__),
        ):
            for load in (src.fetch, src.mirror):
                with self.assertRaisesRegex(ValueError, "queries.jsonl"):
                    load()
