"""Load the three NFCorpus test inputs with the same byte checks on both routes."""

import gzip
import hashlib
import io
import subprocess
import sys
from zipfile import ZipFile

ARCHIVE = "efe5be03f8c5b86a5870102d0599d227c8c6e2484328e68c6522560385671b0b"
UKP = "https://public.ukp.informatik.tu-darmstadt.de/thakur/BEIR/datasets/nfcorpus.zip"
HUB = "https://huggingface.co/datasets/BeIR/"
COLLECTION = HUB + "nfcorpus/resolve/e28763e68d85db0fa71652ba3c4afabf8c5b3bb7/"
JUDGMENTS = HUB + "nfcorpus-qrels/resolve/a451b3b26d3ae1358f259c1a3a4dd61fcea35a65/"
# Digests of the unmodified members in the official BEIR archive.
MEMBERS = {
    "corpus.jsonl": "10cc83ef1826b1425e6a87090b5140b39b27755d5a27e48215a88611c899991f",
    "queries.jsonl": "d024e6621b84925d485ae473d316a0c3af31c62c8068a59fb29d22f7613aef2a",
    "qrels/test.tsv": "f8fba6ef3d4dd9c3a242a8ba4ae38276fc3622fce7dcbae764766d564542fd2a",
}
GZIP_FILES = {
    "corpus.jsonl": "ae4d6ab2ab88d880e7e180776c956a09c19c43a703457742cd850d2422035802",
    "queries.jsonl": "baba3504a2736b0e32265962f04acc4fecfaf9649e0ea08e49ff441246f75364",
}


def checked(data, expected, label):
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f"NFCorpus checksum mismatch for {label}")
    return data


def extract(data):
    with ZipFile(io.BytesIO(checked(data, ARCHIVE, "archive"))) as archive:
        return {
            name: checked(archive.read("nfcorpus/" + name), digest, name)
            for name, digest in MEMBERS.items()
        }


def download(url):
    return subprocess.check_output(
        [
            "curl",
            "--fail",
            "--silent",
            "--show-error",
            "--location",
            "--proto",
            "=https",
            "--connect-timeout",
            "12",
            "--max-time",
            "60",
            "--max-filesize",
            "3000000",
            url,
        ]
    )


def mirror():
    files = {}
    for name, digest in GZIP_FILES.items():
        raw = download(COLLECTION + name + ".gz")
        files[name] = gzip.decompress(checked(raw, digest, name + ".gz"))
    files["qrels/test.tsv"] = download(JUDGMENTS + "test.tsv")
    return {
        name: checked(files[name], digest, name) for name, digest in MEMBERS.items()
    }


def fetch():
    try:
        raw = download(UKP)
    except subprocess.CalledProcessError as error:
        # Only transport outages may change sources. Fail on certificate,
        # integrity and size errors, even when a second source is available.
        if error.returncode not in {6, 7, 18, 22, 28, 52, 56}:
            raise
        print(
            f"UKP unavailable (curl {error.returncode}). Using pinned BEIR files.",
            file=sys.stderr,
        )
        return mirror()
    return extract(raw)
