#!/usr/bin/env python3
"""Validate the real Compose model without creating containers or pulling images."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
BASE = "docker-compose.yml"
BUILD = "docker-compose.build.yml"
PUBLISH = "docker-compose.publish.yml"


class ComposeModelTests(unittest.TestCase):
    def service(self, *overrides, settings=None):
        # Do not let a developer's .env, COMPOSE_FILE or shell overrides
        # influence tests of the shipped defaults.
        env = {key: value for key, value in os.environ.items()
               if not key.startswith(("CLAMAV_ICAP_", "COMPOSE_"))}
        env.update(settings or {})
        with tempfile.TemporaryDirectory() as work:
            empty = Path(work) / "empty.env"
            empty.touch()
            cmd = ["docker", "compose", "--env-file", str(empty),
                   "--project-name", "clamav-icap-config-test"]
            for name in (BASE, *overrides):
                cmd.extend(["-f", str(ROOT / name)])
            result = subprocess.run(cmd + ["config", "--format", "json"],
                                    cwd=ROOT, env=env, check=True,
                                    capture_output=True, text=True)
        return json.loads(result.stdout)["services"]["clamav-icap"]

    def assert_binding(self, service, address, port):
        self.assertEqual(len(service["ports"]), 1)
        binding = service["ports"][0]
        self.assertEqual(binding["target"], 1344)
        self.assertEqual(binding["host_ip"], address)
        self.assertEqual(str(binding["published"]), str(port))
        self.assertEqual(binding["protocol"], "tcp")

    def assert_log_tmpfs(self, service, mib):
        mounts = [mount for mount in service["tmpfs"] if mount.startswith("/var/log:")]
        self.assertEqual(len(mounts), 1)
        options = mounts[0].split(":", 1)[1].split(",")
        self.assertTrue({"size=" + str(mib) + "m", "size=" + str(mib * 1024 * 1024)} & set(options))

    def test_default_and_source_build_do_not_publish(self):
        for overrides in ((), (BUILD,)):
            with self.subTest(overrides=overrides):
                service = self.service(*overrides)
                self.assertFalse(service.get("ports"))
                self.assertFalse(self.service(*overrides, settings={
                    "CLAMAV_ICAP_BIND_ADDRESS": "0.0.0.0",
                    "CLAMAV_ICAP_BIND_PORT": "2344",
                }).get("ports"))
                self.assertEqual(service["restart"], "unless-stopped")
                self.assertEqual(service["environment"]["CLAMAV_ICAP_LOG_CLEAN"], "false")
                self.assertEqual(service["environment"]["CLAMAV_ICAP_DEBUG"], "false")
                self.assertEqual(service["pids_limit"], 256)
                self.assertEqual(service["logging"]["driver"], "json-file")
                self.assertEqual(service["logging"]["options"], {
                    "max-size": "10m", "max-file": "5"})
                self.assert_log_tmpfs(service, 64)
                self.assertIn(service["stop_grace_period"], ("60s", "1m", "1m0s"))

    def test_publish_override_default_custom_and_empty(self):
        for overrides in ((PUBLISH,), (BUILD, PUBLISH)):
            with self.subTest(overrides=overrides):
                self.assert_binding(self.service(*overrides), "127.0.0.1", 1344)
                self.assert_binding(self.service(*overrides, settings={
                    "CLAMAV_ICAP_BIND_ADDRESS": "127.0.0.2",
                    "CLAMAV_ICAP_BIND_PORT": "2344",
                }), "127.0.0.2", 2344)
                self.assert_binding(self.service(*overrides, settings={
                    "CLAMAV_ICAP_BIND_ADDRESS": "",
                    "CLAMAV_ICAP_BIND_PORT": "",
                }), "127.0.0.1", 1344)

    def test_example_file_selection_and_separator(self):
        env = {key: value for key, value in os.environ.items()
               if not key.startswith(("CLAMAV_ICAP_", "COMPOSE_"))}
        with tempfile.TemporaryDirectory() as work:
            example = Path(work) / "example.env"
            example.write_text((ROOT / "env.example").read_text() +
                               "\nCOMPOSE_FILE=" + BASE + ":" + PUBLISH + "\n")
            result = subprocess.run(["docker", "compose", "--env-file", str(example),
                                     "--project-directory", str(ROOT), "--project-name",
                                     "clamav-icap-config-test", "config", "--format", "json"],
                                    cwd=ROOT, env=env, check=True, capture_output=True, text=True)
        service = json.loads(result.stdout)["services"]["clamav-icap"]
        self.assert_binding(service, "127.0.0.1", 1344)
        self.assertNotIn("COMPOSE_PATH_SEPARATOR", service["environment"])

    def test_debug_setting_is_passed_to_container(self):
        for value, expected in (("true", "true"), ("false", "false"), ("", "false")):
            with self.subTest(value=value):
                service = self.service(settings={"CLAMAV_ICAP_DEBUG": value})
                self.assertEqual(service["environment"]["CLAMAV_ICAP_DEBUG"], expected)
                self.assertEqual(service["environment"]["CLAMAV_ICAP_LOG_CLEAN"], "false")

    def test_custom_resource_and_logging_settings(self):
        settings = {
            "CLAMAV_ICAP_RESTART_POLICY": "on-failure:3",
            "CLAMAV_ICAP_STOP_GRACE_PERIOD": "90s",
            "CLAMAV_ICAP_PIDS_LIMIT": "512",
            "CLAMAV_ICAP_LOG_TMPFS_SIZE": "128m",
            "CLAMAV_ICAP_LOG_MAX_SIZE": "20m",
            "CLAMAV_ICAP_LOG_MAX_FILES": "3",
        }
        service = self.service(settings=settings)
        self.assertEqual(service["restart"], "on-failure:3")
        self.assertIn(service["stop_grace_period"], ("90s", "1m30s"))
        self.assertEqual(service["pids_limit"], 512)
        self.assert_log_tmpfs(service, 128)
        self.assertEqual(service["logging"]["options"], {
            "max-size": "20m", "max-file": "3"})
        self.assertFalse(settings.keys() & service["environment"].keys())
        self.assertEqual(self.service(settings=dict.fromkeys(settings, "")), self.service())


if __name__ == "__main__":
    unittest.main(verbosity=2)
