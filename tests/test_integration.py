#!/usr/bin/env python3
"""Run against a live container; exits nonzero on any unsafe verdict."""
import concurrent.futures
import io
import os
import pathlib
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
import zipfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
import probe

HOST = os.getenv("ICAP_HOST", "127.0.0.1")
PORT = int(os.getenv("ICAP_PORT", "1344"))


def scan(data, **kwargs):
    return probe.scan(data, HOST, PORT, timeout=30, **kwargs)


def archive(data, name="file.txt", compression=zipfile.ZIP_DEFLATED):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", compression=compression) as z:
        z.writestr(name, data)
    return stream.getvalue()


@unittest.skipUnless(__name__ == "__main__" or os.getenv("RUN_ICAP_INTEGRATION") == "yes",
                     "live deployment required; run tests/test_integration.py directly")
class LiveTests(unittest.TestCase):
    def test_clean(self):
        probe.require_clean(scan(probe.CLEAN))

    def test_short_preview(self):
        probe.require_clean(scan(b"abc"))

    def test_eicar(self):
        probe.require_blocked(scan(probe.EICAR), "eicar")

    def test_claimed_healthcheck_cannot_bypass_detection(self):
        probe.require_blocked(scan(probe.EICAR, check_kind="routine-clean"), "eicar")

    def test_clean_zip(self):
        probe.require_clean(scan(archive(probe.CLEAN)))

    def test_zip(self):
        probe.require_blocked(scan(archive(probe.EICAR)), "eicar")

    def test_nested_zip(self):
        probe.require_blocked(scan(archive(archive(probe.EICAR), "nested.zip")), "eicar")

    def test_tar_gzip(self):
        stream = io.BytesIO()
        with tarfile.open(fileobj=stream, mode="w:gz") as tar:
            info = tarfile.TarInfo("eicar.txt")
            info.size = len(probe.EICAR)
            tar.addfile(info, io.BytesIO(probe.EICAR))
        probe.require_blocked(scan(stream.getvalue()), "eicar")

    @unittest.skipUnless(shutil.which("zip"), "zip command required for encrypted ZIP fixture")
    def test_encrypted_zip(self):
        with tempfile.TemporaryDirectory() as work:
            path = pathlib.Path(work)
            (path / "clean.txt").write_bytes(probe.CLEAN)
            subprocess.run(["zip", "-q", "-P", "test-password", "encrypted.zip", "clean.txt"], cwd=work, check=True)
            probe.require_blocked(scan((path / "encrypted.zip").read_bytes()), "encrypted")

    def test_generic_mime(self):
        probe.require_blocked(scan(probe.EICAR, content_type="application/x-unknown"), "eicar")

    def test_concurrency(self):
        data = [probe.CLEAN, probe.EICAR] * 4
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            for payload, reply in zip(data, pool.map(scan, data)):
                if payload == probe.EICAR:
                    probe.require_blocked(reply, "eicar")
                else:
                    probe.require_clean(reply)

    @unittest.skipUnless(os.getenv("TEST_FILE_LIMIT_BYTES"), "set TEST_FILE_LIMIT_BYTES to the deployed limit")
    def test_oversized_object(self):
        limit = int(os.environ["TEST_FILE_LIMIT_BYTES"])
        if not 1024 <= limit <= 16 * 1024 * 1024:
            self.fail("Use a small limit (1-16 MiB) for the limit integration tests")
        reply = scan(b"A" * (limit + 1))
        # A transport/protocol error is not accepted as proof of proper ORDS blocking.
        probe.require_blocked(reply)

    @unittest.skipUnless(os.getenv("TEST_SCAN_LIMIT_BYTES"), "set TEST_SCAN_LIMIT_BYTES to the deployed limit")
    def test_expanded_archive_limit(self):
        limit = int(os.environ["TEST_SCAN_LIMIT_BYTES"])
        file_limit = int(os.environ["TEST_FILE_LIMIT_BYTES"])
        if not file_limit <= limit <= 16 * 1024 * 1024:
            self.fail("Use small limits for integration tests")
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED) as z:
            for i in range(limit // (file_limit // 2) + 2):
                # Different entries avoid cache hits on identical content.
                z.writestr(f"{i}.txt", bytes([65 + i % 26]) * (file_limit // 2))
        probe.require_blocked(scan(stream.getvalue()))


if __name__ == "__main__":
    unittest.main(verbosity=2)
