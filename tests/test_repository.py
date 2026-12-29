"""Offline regression checks for repository build inputs and OCI metadata."""
import copy
import json
from pathlib import Path
import shlex
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import image_metadata as oci

RUNTIME_CONFIG = (
    "config/c-icap.policy.conf", "config/clamd.conf", "config/clamd_mod.conf",
    "config/freshclam.conf", "config/logrotate.conf", "config/virus_scan.conf",
)
RUNTIME_SCRIPTS = (
    "scripts/configure.py", "scripts/entrypoint.sh", "scripts/health.py",
    "scripts/log_process.py", "scripts/probe.py",
)
RUNTIME_INPUTS = set(RUNTIME_CONFIG + RUNTIME_SCRIPTS) | {"LICENSE"}
VERSION = "1.2.3"
REVISION = "a" * 40
AMD64 = "sha256:" + "b" * 64
ARM64 = "sha256:" + "c" * 64
EXPECTED = {
    "org.opencontainers.image.title": "ClamAV ICAP for Oracle ORDS",
    "org.opencontainers.image.description": "ClamAV and C-ICAP antivirus scanning service for Oracle ORDS, APEX and other ICAP clients",
    "org.opencontainers.image.source": "https://github.com/jariolaine/clamav-icap",
    "org.opencontainers.image.url": "https://github.com/jariolaine/clamav-icap",
    "org.opencontainers.image.version": VERSION,
    "org.opencontainers.image.revision": REVISION,
}


def index_fixture():
    return {
        "schemaVersion": 2, "mediaType": oci.OCI_INDEX,
        "annotations": EXPECTED.copy(),
        "manifests": [
            {"mediaType": oci.OCI_MANIFEST, "digest": digest, "size": 1234,
             "platform": {"os": "linux", "architecture": arch}}
            for arch, digest in (("amd64", AMD64), ("arm64", ARM64))
        ],
    }


class MetadataTests(unittest.TestCase):
    def test_release_metadata(self):
        self.assertEqual(oci.metadata(oci.SOURCE, VERSION, REVISION, release=True), EXPECTED)

    def test_development_metadata(self):
        for revision in ("unknown", REVISION):
            self.assertEqual(oci.metadata(oci.SOURCE, "dev", revision)[oci.PREFIX + "revision"], revision)
        self.assertEqual(oci.metadata(oci.SOURCE, "dev", "unknown")[oci.PREFIX + "version"], "dev")

    def test_invalid_release_values(self):
        for source, version, revision in (
            ("http://github.com/a/b", VERSION, REVISION),
            ("https://github.com/a/b#fragment", VERSION, REVISION),
            (oci.SOURCE, "v1.2.3", REVISION),
            (oci.SOURCE, "1.02.3", REVISION),
            (oci.SOURCE, "1.2.3-rc1", REVISION),
            (oci.SOURCE, "dev", REVISION),
            (oci.SOURCE, VERSION, "unknown"),
            (oci.SOURCE, VERSION, "a" * 7),
        ):
            with self.subTest(source=source, version=version, revision=revision):
                with self.assertRaises(ValueError):
                    oci.metadata(source, version, revision, release=True)

    def test_labels_fail_closed(self):
        oci.verify_metadata({**EXPECTED, "extra.label": "ok"}, EXPECTED)
        for key in EXPECTED:
            missing = EXPECTED.copy()
            del missing[key]
            with self.subTest(key=key):
                with self.assertRaises(ValueError):
                    oci.verify_metadata(missing, EXPECTED)
                with self.assertRaises(ValueError):
                    oci.verify_metadata({**EXPECTED, key: "wrong"}, EXPECTED)
        with self.assertRaises(ValueError):
            oci.verify_metadata(None, EXPECTED)

    def test_platform_media_type(self):
        manifest = {"schemaVersion": 2, "mediaType": oci.OCI_MANIFEST,
                    "config": {"digest": AMD64}, "layers": []}
        oci.verify_platform(manifest)
        for bad in (
            {**manifest, "mediaType": "application/vnd.docker.distribution.manifest.v2+json"},
            {**manifest, "manifests": []}, {**manifest, "layers": {}}, None,
        ):
            with self.assertRaises(ValueError):
                oci.verify_platform(bad)

    def test_index_order_independent(self):
        index = index_fixture()
        oci.verify_index(index, AMD64, ARM64, EXPECTED)
        index["manifests"].reverse()
        oci.verify_index(index, AMD64, ARM64, EXPECTED)

    def test_bad_index(self):
        valid = index_fixture()
        cases = [
            {**valid, "mediaType": "application/vnd.docker.distribution.manifest.list.v2+json"},
            {**valid, "annotations": {}},
            {**valid, "schemaVersion": 1},
            {**valid, "manifests": valid["manifests"] + [valid["manifests"][0]]},
        ]
        for key, value in (("digest", ARM64), ("size", 0), ("size", True),
                           ("mediaType", "application/vnd.docker.distribution.manifest.v2+json"),
                           ("platform", {"os": "linux", "architecture": "arm64"}),
                           ("platform", {"os": "windows", "architecture": "amd64"})):
            bad = copy.deepcopy(valid)
            bad["manifests"][0][key] = value
            cases.append(bad)
        for bad in cases:
            with self.subTest(index=bad):
                with self.assertRaises(ValueError):
                    oci.verify_index(bad, AMD64, ARM64, EXPECTED)
        for digests in ((AMD64, AMD64), ("bad", ARM64)):
            with self.assertRaises(ValueError):
                oci.verify_index(valid, *digests, EXPECTED)

    def test_cli_annotations_and_index(self):
        command = [sys.executable, "-B", str(ROOT / "scripts/image_metadata.py")]
        options = ["--version", VERSION, "--revision", REVISION]
        lines = subprocess.check_output(command + ["annotations"] + options, text=True).splitlines()
        self.assertEqual(set(lines), {"index:" + k + "=" + v for k, v in EXPECTED.items()})
        self.assertEqual(len(lines), len(EXPECTED))
        index_command = command + ["verify-index"] + options + ["--amd64", AMD64, "--arm64", ARM64]
        subprocess.run(index_command, input=json.dumps(index_fixture()), text=True, check=True)
        invalid = subprocess.run(index_command, input="{}", text=True, capture_output=True)
        self.assertNotEqual(invalid.returncode, 0)
        self.assertIn("OCI metadata verification failed", invalid.stderr)


class RepositoryTests(unittest.TestCase):
    def test_dockerfile_metadata_matches_contract(self):
        logical = (ROOT / "Dockerfile").read_text().replace("\\\n", " ").splitlines()
        args = {}
        labels = {}
        for line in logical:
            if line.startswith("ARG "):
                key, value = line[4:].split("=", 1)
                args[key] = value
            if line.startswith("LABEL "):
                for token in shlex.split(line[6:]):
                    key, value = token.split("=", 1)
                    if value.startswith("$"):
                        value = args[value[1:]]
                    labels[key] = value
        oci.verify_metadata(labels, oci.metadata(oci.SOURCE, "dev", "unknown"))
        self.assertNotIn(oci.PREFIX + "licenses", labels)

    def test_explicit_runtime_copy(self):
        logical = (ROOT / "Dockerfile").read_text().replace("\\\n", " ").splitlines()
        copies = [shlex.split(line[5:]) for line in logical if line.startswith("COPY ")]
        self.assertEqual(copies, [
            list(RUNTIME_CONFIG) + ["/opt/clamav-icap/config/"],
            list(RUNTIME_SCRIPTS) + ["/opt/clamav-icap/scripts/"],
            ["LICENSE", "/usr/share/doc/clamav-icap/LICENSE"],
        ])

    def test_build_context_allowlist(self):
        rules = [line.strip() for line in (ROOT / ".dockerignore").read_text().splitlines()
                 if line.strip() and not line.startswith("#")]
        self.assertEqual(rules, [
            "**", "!Dockerfile", "!LICENSE", "!config/", "config/**",
            *("!" + path for path in RUNTIME_CONFIG),
            "!scripts/", "scripts/**", *("!" + path for path in RUNTIME_SCRIPTS),
        ])

    def test_gitignore_excludes_private_and_generated_paths(self):
        for path in (".env", ".env.prod", "config/private.key", "config/client.pem",
                     "node_modules/cache", "security-reports/report.json",
                     "release-reports/sbom.cdx.json", "icap-upload-test.zip"):
            with self.subTest(path=path):
                result = subprocess.run(["git", "check-ignore", "--no-index", "-q", path], cwd=ROOT)
                self.assertEqual(result.returncode, 0)

    def test_gitignore_keeps_source_and_examples(self):
        for path in ("env.example", ".env.example", "config/clamd.conf",
                     "apex/plugin/dist/plugin.sql", "apex/plugin/src/js/handler.min.js",
                     "tests/test_repository.py", ".github/workflows/ci.yml"):
            with self.subTest(path=path):
                result = subprocess.run(["git", "check-ignore", "--no-index", "-q", path], cwd=ROOT)
                self.assertEqual(result.returncode, 1)


if __name__ == "__main__":
    unittest.main()
