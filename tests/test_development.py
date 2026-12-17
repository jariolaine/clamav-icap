"""Offline regression tests for the development command safety boundary."""
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import development as dev
import image_metadata as oci

IMAGE = "clamav-icap:clamav-icap-dev-test"
PROJECT = "clamav-icap-dev-test"
ID = "sha256:" + "a" * 64
TARGET = "linux/amd64"


class DevelopmentTests(unittest.TestCase):
    def test_native_platform(self):
        for machine, expected in (("x86_64", TARGET), ("aarch64", "linux/arm64")):
            with patch.object(dev.platform, "system", return_value="Linux"), \
                 patch.object(dev.platform, "machine", return_value=machine):
                self.assertEqual(dev.native_platform(""), expected)
                self.assertEqual(dev.native_platform(expected), expected)
                with self.assertRaises(ValueError):
                    dev.native_platform("linux/386")
        with patch.object(dev.platform, "system", return_value="Darwin"):
            with self.assertRaises(ValueError):
                dev.native_platform("")

    def test_environment_isolation(self):
        with patch.dict(os.environ, {"COMPOSE_PROJECT_NAME": "production",
                                    "COMPOSE_FILE": "production.yml",
                                    "COMPOSE_ENV_FILES": "production.env",
                                    "CLAMAV_ICAP_IMAGE": "ghcr.io/a/b:latest",
                                    "CLAMAV_ICAP_BIND_ADDRESS": "0.0.0.0",
                                    "ICAP_HOST": "production",
                                    "TEST_FILE_LIMIT_BYTES": "999",
                                    "ALLOW_DESTRUCTIVE_TESTS": "yes",
                                    "DOCKER_DEFAULT_PLATFORM": "linux/arm64",
                                    "PATH": "/usr/bin"}, clear=True):
            clean = dev.development_env()
        self.assertEqual(clean, {"PATH": "/usr/bin"})
        env = dev.compose_env(clean, PROJECT, IMAGE, "24321")
        self.assertEqual(env["COMPOSE_PROJECT_NAME"], PROJECT)
        self.assertEqual(env["COMPOSE_FILE"], f"{ROOT}/docker-compose.yml:{ROOT}/docker-compose.publish.yml")
        self.assertEqual(env["CLAMAV_ICAP_IMAGE"], IMAGE)
        self.assertEqual(env["COMPOSE_DISABLE_ENV_FILE"], "1")
        self.assertEqual(env["COMPOSE_ENV_FILES"], "/dev/null")
        self.assertEqual(env["ICAP_HOST"], "127.0.0.1")
        self.assertEqual(env["CLAMAV_ICAP_BIND_ADDRESS"], "127.0.0.1")
        self.assertEqual(env["ICAP_PORT"], "24321")
        self.assertEqual(env["CLAMAV_ICAP_BIND_PORT"], "24321")
        self.assertNotIn("ALLOW_DESTRUCTIVE_TESTS", env)

    @patch.object(dev, "run")
    def test_remote_daemon_rejected(self, run):
        with self.assertRaises(ValueError):
            dev.local_docker({"DOCKER_HOST": "ssh://production"}, TARGET)
        run.assert_not_called()
        run.side_effect = ["remote", "tcp://server:2375"]
        with self.assertRaises(ValueError):
            dev.local_docker({}, TARGET)

    @patch.object(dev, "run")
    def test_daemon_platform_checked(self, run):
        run.side_effect = ["default", "unix:///var/run/docker.sock", "linux/aarch64"]
        with self.assertRaises(ValueError):
            dev.local_docker({}, TARGET)

    @patch.object(dev, "run")
    def test_build_verifies_platform_labels_and_id(self, run):
        record = {"Os": "linux", "Architecture": "amd64", "Id": ID,
                  "Config": {"Labels": oci.metadata(oci.SOURCE, "dev", "unknown")}}
        for field, rejected in (("Architecture", "arm64"), ("Id", "not-an-id"),
                                ("Config", {"Labels": {}})):
            run.side_effect = [None, json.dumps([{**record, field: rejected}])]
            with self.assertRaises(ValueError):
                dev.build(IMAGE, TARGET, {})
        run.side_effect = [None, json.dumps([record])]
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(dev.build(IMAGE, TARGET, {}), ID)
        args = run.call_args_list[-2].args
        self.assertIn("--pull", args)
        self.assertIn("type=docker,oci-mediatypes=true", args)
        self.assertIn(IMAGE, args)
        self.assertNotIn("--push", args)

    @patch.object(dev, "compose")
    @patch.object(dev, "run")
    @patch.object(dev, "inspect_image", return_value={"Id": ID})
    @patch.object(dev, "free_port", return_value="24321")
    def test_integration_scopes_operations_and_cleanup(self, _port, _inspect, run, compose):
        compose.side_effect = [IMAGE, None, "127.0.0.1:24321", None, None, None, None]
        with tempfile.TemporaryDirectory() as work, contextlib.redirect_stdout(io.StringIO()):
            dev.isolated_test("integration", IMAGE, ID, PROJECT, {}, Path(work))
        self.assertEqual(compose.call_args.args, ("down", "-v"))
        self.assertEqual(compose.call_args.kwargs["env"]["COMPOSE_PROJECT_NAME"], PROJECT)
        self.assertEqual(run.call_args_list[0].args, ("python3", "-B", "tests/test_integration.py"))
        self.assertNotIn("ALLOW_DESTRUCTIVE_TESTS", run.call_args_list[0].kwargs["env"])
        self.assertEqual(run.call_args.args, ("bash", "tests/test_operations.sh"))
        self.assertEqual(run.call_args.kwargs["env"]["ALLOW_DESTRUCTIVE_TESTS"], "yes")

    @patch.object(dev, "compose")
    @patch.object(dev, "run")
    @patch.object(dev, "free_port", return_value="24321")
    def test_failed_start_or_endpoint_still_cleans_up(self, _port, run, compose):
        for failure in ("up", "port"):
            def respond(*args, **_kwargs):
                if args[0] == "config":
                    return IMAGE
                if args[0] == failure:
                    raise subprocess.CalledProcessError(1, args)
                return None
            compose.reset_mock()
            compose.side_effect = respond
            with tempfile.TemporaryDirectory() as work, contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaises(subprocess.CalledProcessError):
                    dev.isolated_test("integration", IMAGE, ID, PROJECT, {}, Path(work))
            self.assertEqual(compose.call_args.args, ("down", "-v"))
        run.assert_not_called()

    @patch.object(dev, "compose", return_value="ghcr.io/a/b:latest")
    @patch.object(dev, "free_port", return_value="24321")
    def test_unexpected_image_never_starts_or_deletes(self, _port, compose):
        with tempfile.TemporaryDirectory() as work, contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(ValueError):
                dev.isolated_test("integration", IMAGE, ID, PROJECT, {}, Path(work))
        self.assertEqual(compose.call_count, 1)
        self.assertEqual(compose.call_args.args, ("config", "--images"))

    @patch.object(dev, "compose")
    @patch.object(dev, "inspect_image", return_value={"Id": ID})
    @patch.object(dev, "free_port", return_value="24321")
    def test_cleanup_failure_fails_smoke(self, _port, _inspect, compose):
        compose.side_effect = [IMAGE, None, "127.0.0.1:24321", None,
                               None, None, subprocess.CalledProcessError(1, ["down"])]
        with tempfile.TemporaryDirectory() as work, contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(subprocess.CalledProcessError):
                dev.isolated_test("smoke", IMAGE, ID, PROJECT, {}, Path(work))

    @patch.object(dev, "local_docker")
    @patch.object(dev, "build", return_value=ID)
    @patch.object(dev, "isolated_test")
    @patch.object(dev, "run")
    def test_scan_uses_fresh_image_and_propagates_gate(self, run, isolated, build, _docker):
        run.side_effect = [None, subprocess.CalledProcessError(1, ["scan"])]
        with tempfile.TemporaryDirectory() as work, \
             patch.object(dev.tempfile, "mkdtemp", return_value=work), \
             contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(subprocess.CalledProcessError):
                dev.execute("scan", TARGET)
            self.assertTrue(Path(work).is_dir())
            image = build.call_args.args[0]
            self.assertTrue(image.startswith("clamav-icap:clamav-icap-dev-"))
            self.assertEqual(run.call_args_list[0].args,
                             ("bash", "scripts/install-trivy.sh", f"{work}/trivy-bin"))
            self.assertEqual(run.call_args.args,
                             ("bash", "scripts/scan-container.sh", f"{work}/trivy-bin/trivy",
                              image, f"{work}/security"))
        isolated.assert_not_called()

    @patch.object(dev, "local_docker")
    @patch.object(dev, "build", side_effect=subprocess.CalledProcessError(1, ["build"]))
    @patch.object(dev, "run")
    def test_scan_build_failure_does_not_scan_stale_image(self, run, _build, _docker):
        with tempfile.TemporaryDirectory() as work, \
             patch.object(dev.tempfile, "mkdtemp", return_value=work), \
             contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(subprocess.CalledProcessError):
                dev.execute("scan", TARGET)
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
