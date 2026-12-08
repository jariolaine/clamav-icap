import datetime as dt
import io
import os
import pathlib
import re
import socket
import subprocess
import signal
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import configure
import probe
import health
import log_process


class ConfigTests(unittest.TestCase):
    def test_defaults(self):
        result = configure.settings({})
        self.assertEqual(result["MAX_FILE"], 100 * configure.MIB)
        self.assertEqual(result["MAX_SCAN"], 200 * configure.MIB)
        self.assertEqual(result["CHECKS"], 24)
        self.assertEqual(result["LOG_CLEAN"], "no")
        self.assertEqual(configure.settings({"CLAMAV_ICAP_LOG_CLEAN": "true"})["LOG_CLEAN"], "yes")

    def test_namespaced_custom_settings(self):
        env = {"CLAMAV_ICAP_MAX_FILE_SIZE": "12M", "CLAMAV_ICAP_MAX_SCAN_SIZE": "24M",
               "CLAMAV_ICAP_MAX_THREADS": "4", "CLAMAV_ICAP_MAX_QUEUE": "8",
               "CLAMAV_ICAP_MAX_RECURSION": "9", "CLAMAV_ICAP_MAX_FILES": "500",
               "CLAMAV_ICAP_MAX_SCAN_TIME": "5000", "CLAMAV_ICAP_FRESHCLAM_CHECKS": "6",
               "CLAMAV_ICAP_LOG_CLEAN": "false"}
        self.assertEqual(configure.settings(env), {
            "MAX_FILE": 12 * configure.MIB, "MAX_SCAN": 24 * configure.MIB,
            "THREADS": 4, "QUEUE": 8, "RECURSION": 9, "FILES": 500,
            "SCAN_TIME": 5000, "CHECKS": 6, "LOG_CLEAN": "no"})

    def test_legacy_names_are_ignored(self):
        env = {"CLAMAV_MAX_FILE_SIZE": "invalid", "FRESHCLAM_CHECKS": "99",
               "STARTUP_TIMEOUT": "invalid", "SIGNATURE_MAX_AGE_HOURS": "0",
               "SELFTEST_INTERVAL_SECONDS": "0", "HEALTHCHECK_LOG_SUCCESS": "invalid"}
        self.assertEqual(configure.settings(env), configure.settings({}))
        self.assertEqual(configure.health_settings(env), configure.health_settings({}))

    def test_bad_values(self):
        for env in ({"CLAMAV_ICAP_MAX_FILE_SIZE": "100M\nTCPSocket 3310"},
                    {"CLAMAV_ICAP_MAX_FILE_SIZE": "0"},
                    {"CLAMAV_ICAP_MAX_FILE_SIZE": "3G"},
                    {"CLAMAV_ICAP_MAX_SCAN_SIZE": "50M"},
                    {"CLAMAV_ICAP_MAX_THREADS": "16", "CLAMAV_ICAP_MAX_QUEUE": "16"},
                    {"CLAMAV_ICAP_FRESHCLAM_CHECKS": "25"},
                    {"CLAMAV_ICAP_LOG_CLEAN": "maybe"},
                    {"CLAMAV_ICAP_DEBUG": "maybe"},
                    {"CLAMAV_ICAP_SIGNATURE_MAX_AGE_HOURS": "0"},
                    {"CLAMAV_ICAP_STARTUP_TIMEOUT": "abc"}):
            with self.subTest(env=env), self.assertRaises(ValueError):
                configure.settings(env)

    def test_render_idempotent(self):
        with tempfile.TemporaryDirectory() as path:
            root = pathlib.Path(path)
            base = root / "base.conf"
            base.write_text("Port 9999\nPort 8888\nUser c-icap\nGroup c-icap\nModulesDir /usr/lib/c_icap\nInclude virus_scan.conf\nAccessLog old.log\n")
            dest = root / "etc"
            configure.configure(dest, base, {"CLAMAV_ICAP_MAX_FILE_SIZE": "10M"})
            result = (dest / "c-icap/c-icap.conf").read_text()
            self.assertEqual(result.count("Port "), 1)
            self.assertEqual(result.count("Include virus_scan.conf"), 1)
            self.assertIn("ModulesDir /usr/lib/c_icap", result)
            self.assertNotIn("User c-icap", result)
            self.assertNotIn("TCPSocket", (dest / "clamav/clamd.conf").read_text())
            self.assertIn("MaxFileSize 10485760", (dest / "clamav/clamd.conf").read_text())
            self.assertNotIn("NotifyClamd", (dest / "clamav/freshclam-init.conf").read_text())
            self.assertIn("NotifyClamd", (dest / "clamav/freshclam.conf").read_text())
            self.assertIn("force=on", (dest / "c-icap/virus_scan.conf").read_text())
            configure.configure(dest, base, {})
            self.assertEqual(result, (dest / "c-icap/c-icap.conf").read_text())
            self.assertIn("MaxFileSize 104857600", (dest / "clamav/clamd.conf").read_text())
            self.assertIn("LogClean no", (dest / "clamav/clamd.conf").read_text())


class ComposeConfigTests(unittest.TestCase):
    def test_namespaced_compose_settings_match_example(self):
        compose = (ROOT / "docker-compose.yml").read_text()
        build = (ROOT / "docker-compose.build.yml").read_text()
        publish = (ROOT / "docker-compose.publish.yml").read_text()
        variables = re.findall(r"\$\{([A-Z_]+):-([^}]+)\}", compose + build + publish)
        self.assertTrue(variables)
        self.assertTrue(all(name.startswith("CLAMAV_ICAP_") for name, _ in variables))
        self.assertEqual((compose + build + publish).count("${"), len(variables))
        example = dict(line.split("=", 1) for line in
                       (ROOT / "env.example").read_text().splitlines()
                       if line.strip() and not line.startswith("#"))
        self.assertEqual(example.pop("COMPOSE_PATH_SEPARATOR"), ":")
        self.assertEqual(dict(variables), example)
        self.assertNotRegex(compose, r"(?m)^\s*container_name\s*:")

    def test_compose_uses_identical_runtime_environment_names(self):
        compose = (ROOT / "docker-compose.yml").read_text()
        environment = compose.split("    environment:\n", 1)[1].split("    healthcheck:\n", 1)[0]
        mapping = dict(re.findall(r'^      ([A-Z_]+): "\$\{([A-Z_]+):-', environment, re.M))
        keys = ("CLAMAV_ICAP_FRESHCLAM_CHECKS", "CLAMAV_ICAP_MAX_SCAN_SIZE", "CLAMAV_ICAP_MAX_FILE_SIZE",
                "CLAMAV_ICAP_MAX_THREADS", "CLAMAV_ICAP_MAX_QUEUE", "CLAMAV_ICAP_MAX_RECURSION",
                "CLAMAV_ICAP_MAX_FILES", "CLAMAV_ICAP_MAX_SCAN_TIME", "CLAMAV_ICAP_LOG_CLEAN", "CLAMAV_ICAP_DEBUG",
                "CLAMAV_ICAP_STARTUP_TIMEOUT", "CLAMAV_ICAP_INITIAL_UPDATE_TIMEOUT", "CLAMAV_ICAP_SIGNATURE_MAX_AGE_HOURS",
                "CLAMAV_ICAP_SELFTEST_INTERVAL_SECONDS", "CLAMAV_ICAP_SELFTEST_MAX_AGE_SECONDS", "CLAMAV_ICAP_HEALTHCHECK_LOG_SUCCESS")
        self.assertEqual(mapping, {key: key for key in keys})
        build = (ROOT / "docker-compose.build.yml").read_text()
        self.assertIn('CLAMAV_ICAP_BASE_IMAGE: "${CLAMAV_ICAP_BASE_IMAGE:-ubuntu:26.04}"', build)
        dockerfile = (ROOT / "Dockerfile").read_text()
        self.assertIn("ARG CLAMAV_ICAP_BASE_IMAGE=ubuntu:26.04\nFROM ${CLAMAV_ICAP_BASE_IMAGE}", dockerfile)


    def test_prebuilt_default_and_local_build_are_separate(self):
        compose = (ROOT / "docker-compose.yml").read_text()
        build = (ROOT / "docker-compose.build.yml").read_text()
        self.assertIn('image: "${CLAMAV_ICAP_IMAGE:-ghcr.io/jariolaine/clamav-icap:latest}"', compose)
        self.assertNotRegex(compose, r"(?m)^\s*build\s*:")
        self.assertIn("image: clamav-icap:local", build)
        self.assertIn("pull_policy: never", build)
        self.assertIn("build:", build)
        self.assertNotIn("ghcr.io", build)

    def test_host_port_publishing_is_opt_in(self):
        for name in ("docker-compose.yml", "docker-compose.build.yml"):
            self.assertNotRegex((ROOT / name).read_text(), r"(?m)^\s*ports\s*:")
        publish = (ROOT / "docker-compose.publish.yml").read_text()
        self.assertIn("target: 1344", publish)
        self.assertIn('host_ip: "${CLAMAV_ICAP_BIND_ADDRESS:-127.0.0.1}"', publish)
        self.assertIn('published: "${CLAMAV_ICAP_BIND_PORT:-1344}"', publish)


class LogProcessTests(unittest.TestCase):
    def command(self, code):
        return [sys.executable, str(ROOT / "scripts/log_process.py"), "CLAMD",
                sys.executable, "-u", "-c", code]

    def test_access_claims_preserve_raw_verdicts(self):
        for marker, category in (("routine-clean", " [HEALTHCHECK-CLAIM]"),
                                 ("startup-clean", " [SELFTEST-CLAIM]"),
                                 ("startup-eicar", " [SELFTEST-CLAIM]"),
                                 ("scheduled-clean", " [SELFTEST-CLAIM]"),
                                 ("scheduled-eicar", " [SELFTEST-CLAIM]"),
                                 ("manual-clean", " [MANUAL-CHECK-CLAIM]"),
                                 ("manual-eicar", " [MANUAL-CHECK-CLAIM]"),
                                 ("-", ""), ("other", "")):
            for verdict in ("204 action=passed virus=-", "200 action=blocked virus=Eicar-Test-Signature"):
                with self.subTest(marker=marker, verdict=verdict):
                    raw = f"127.0.0.1 RESPMOD {verdict} check={marker}\n".encode()
                    self.assertEqual(log_process.format_line("ICAP-ACCESS", raw),
                                     ("[ICAP-ACCESS]" + category + " ").encode() + raw)
        self.assertEqual(log_process.format_line("CLAMD", b"virus FOUND\n"), b"[CLAMD] virus FOUND\n")

    def test_native_timestamp_prefixes_are_removed(self):
        samples = (
            ("CLAMD", b"Mon Dec  7 02:15:58 2026 -> ", b"/var/tmp/c-icap/CI_TMP: Eicar-Test-Signature FOUND"),
            ("FRESHCLAM", b"Mon Dec 7 02:15:58 2026 -> ", b"daily.cvd database is up-to-date"),
            ("CLAMD", b"Thu Dec 17 02:15:58 2026 -> ", b"SelfCheck: Database status OK."),
            ("ICAP-SERVER", b"Mon Dec  7 02:15:58 2026, ", b"45/2179987136, VIRUS DETECTED: Eicar-Test-Signature"),
            ("ICAP", b"Mon Dec  7 02:15:58 2026, ", b"45/2179987136, recomputing istag ..."),
            ("ICAP-ACCESS", b"07/Dec/2026:02:15:58 +0000 ", b"172.18.0.5 RESPMOD 200 action=blocked virus=Eicar-Test-Signature check=-"),
            ("ICAP-ACCESS", b"07/Dec/2026:02:15:58 -0500 ", b"172.18.0.5 RESPMOD 204 action=passed virus=- check=-"),
        )
        for component, timestamp, message in samples:
            with self.subTest(component=component, timestamp=timestamp):
                self.assertEqual(log_process.format_line(component, timestamp + message),
                                 f"[{component}] ".encode() + message + b"\n")

    def test_unknown_formats_and_message_dates_are_preserved(self):
        samples = (
            ("CLAMD", b"WARNING: certificate expires Mon Dec  7 02:15:58 2026"),
            ("CLAMD", b"WARNING: previous output: Mon Dec  7 02:15:58 2026 -> error"),
            ("ICAP-ACCESS", b"tail: previous record 07/Dec/2026:02:15:58 +0000 example"),
            ("CLAMD", b"Mon Dec  7 99:15:58 2026 -> error"),
            ("ICAP-SERVER", b"Mon Dec  7 02:15:58 2026, unexpected format"),
            ("ICAP-ACCESS", b"07/Dec/2026:99:15:58 +0000 malformed"),
            ("ICAP-ACCESS", b"tail: file truncated"),
            ("LOGROTATE", b"Mon Dec  7 02:15:58 2026 -> warning"),
        )
        for component, raw in samples:
            with self.subTest(component=component, raw=raw):
                self.assertEqual(log_process.format_line(component, raw),
                                 f"[{component}] ".encode() + raw + b"\n")
        self.assertEqual(log_process.format_line("FRESHCLAM",
            b"Mon Dec  7 02:15:58 2026 -> ClamAV update process started at Mon Dec  7 02:15:58 2026"),
            b"[FRESHCLAM] ClamAV update process started at Mon Dec  7 02:15:58 2026\n")

    def test_timestamp_removal_preserves_claims_and_filtering(self):
        raw = b"07/Dec/2026:04:35:23 +0000 127.0.0.1 RESPMOD 204 action=passed virus=- check=routine-clean"
        self.assertTrue(log_process.suppress_line("ICAP-ACCESS", raw, False))
        self.assertFalse(log_process.suppress_line("ICAP-ACCESS", raw, True))
        self.assertEqual(log_process.format_line("ICAP-ACCESS", raw),
                         b"[ICAP-ACCESS] [HEALTHCHECK-CLAIM] " + raw.split(b" ", 2)[2] + b"\n")
        self.assertEqual(log_process.format_line("ICAP-ACCESS", raw, continuation=True),
                         b"[ICAP-ACCESS] [HEALTHCHECK-CLAIM] " + raw + b"\n")

    def test_only_exact_routine_loopback_success_is_suppressed(self):
        raw = b"07/Dec/2026:04:35:23 +0000 127.0.0.1 RESPMOD 204 action=passed virus=- check=routine-clean"
        self.assertTrue(log_process.suppress_line("ICAP-ACCESS", raw, False))
        self.assertFalse(log_process.suppress_line("ICAP-ACCESS", raw, True))
        self.assertFalse(log_process.suppress_line("CLAMD", raw, False))
        for changed in (raw.replace(b"127.0.0.1", b"172.18.0.5"),
                        raw.replace(b"127.0.0.1", b"::1"),
                        raw.replace(b"204", b"200"), raw.replace(b"204", b"500"),
                        raw.replace(b"passed", b"blocked"),
                        raw.replace(b"virus=-", b"virus=Eicar-Test-Signature"),
                        raw.replace(b"RESPMOD", b"REQMOD"),
                        raw.replace(b"routine-clean", b"startup-clean"),
                        raw.replace(b"routine-clean", b"scheduled-clean"),
                        raw.replace(b"routine-clean", b"manual-clean"),
                        raw.replace(b"routine-clean", b"-"),
                        raw.replace(b"routine-clean", b"unknown"),
                        raw.replace(b"07/Dec/2026", b"invalid-date"),
                        raw.replace(b"04:35:23", b"99:35:23"),
                        raw + b" extra", raw + b"\r", b"extra " + raw,
                        raw.split(b"127.0.0.1", 1)[1], b"tail: file truncated"):
            with self.subTest(line=changed):
                self.assertFalse(log_process.suppress_line("ICAP-ACCESS", changed, False))

    def test_wrapper_filters_only_complete_lines_in_normal_mode(self):
        raw = b"07/Dec/2026:04:35:23 +0000 127.0.0.1 RESPMOD 204 action=passed virus=- check=routine-clean"
        blocked = raw.replace(b"204 action=passed virus=-", b"200 action=blocked virus=Eicar-Test-Signature")
        remote = raw.replace(b"127.0.0.1", b"172.18.0.5")
        # The last record is not newline-terminated and must remain visible.
        payload = b"\n".join((raw, blocked, remote, raw))
        command = [sys.executable, str(ROOT / "scripts/log_process.py"), "ICAP-ACCESS",
                   sys.executable, "-c", f"import sys; sys.stdout.buffer.write({payload!r})"]
        for debug in ("false", "true", "TRUE", ""):
            with self.subTest(debug=debug):
                result = subprocess.run(command, env={**os.environ, "CLAMAV_ICAP_DEBUG": debug},
                                        capture_output=True, timeout=5, check=True)
                expected = ([raw] if debug.lower() == "true" else []) + [blocked, remote, raw]
                self.assertEqual(result.stdout, b"".join(log_process.format_line("ICAP-ACCESS", item)
                                                        for item in expected))

    def test_fragment_of_long_line_is_not_suppressed(self):
        raw = b"07/Dec/2026:04:35:23 +0000 127.0.0.1 RESPMOD 204 action=passed virus=- check=routine-clean"
        command = [sys.executable, str(ROOT / "scripts/log_process.py"), "ICAP-ACCESS",
                   sys.executable, "-u", "-c",
                   f"import sys,time; sys.stdout.buffer.write(b'x'*65536); sys.stdout.flush(); time.sleep(0.3); sys.stdout.buffer.write({raw + bytes([10])!r})"]
        result = subprocess.run(command, env={**os.environ, "CLAMAV_ICAP_DEBUG": "false"},
                                capture_output=True, timeout=5, check=True)
        self.assertIn(raw, result.stdout)

    def test_preserves_stdout_stderr_and_exit_status(self):
        result = subprocess.run(self.command("import sys; print('one'); print('two', file=sys.stderr); sys.exit(7)"),
                                capture_output=True, timeout=5)
        self.assertEqual(result.returncode, 7)
        self.assertEqual(result.stdout, b"[CLAMD] one\n[CLAMD] two\n")

    def test_signal_forwarding(self):
        code = ("import signal, sys; "
                "signal.signal(signal.SIGTERM, lambda *_: sys.exit(23)); "
                "print('ready'); signal.pause()")
        with subprocess.Popen(self.command(code), stdout=subprocess.PIPE) as proc:
            try:
                import select
                self.assertTrue(select.select([proc.stdout], [], [], 5)[0])
                self.assertEqual(proc.stdout.readline(), b"[CLAMD] ready\n")
                proc.send_signal(signal.SIGTERM)
                self.assertEqual(proc.wait(timeout=5), 23)
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    proc.wait(timeout=5)

    def test_child_exit_not_hidden_by_descendant_pipe(self):
        code = ("import subprocess, sys; "
                "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(20)']); "
                "sys.exit(9)")
        result = subprocess.run(self.command(code), capture_output=True, timeout=5)
        self.assertEqual(result.returncode, 9)


class ProbeTests(unittest.TestCase):
    def test_verdicts(self):
        probe.require_clean(probe.Reply(204, {}))
        probe.require_blocked(probe.Reply(200, {"x-infection-found": "Type=0; Resolution=2; Threat=Eicar-Signature;"}), "eicar")
        for reply in (probe.Reply(500, {}), probe.Reply(200, {}), probe.Reply(204, {"x-infection-found": "error"})):
            with self.subTest(reply=reply), self.assertRaises(probe.ProbeError):
                probe.require_clean(reply)
        with self.assertRaises(probe.ProbeError):
            probe.require_blocked(probe.Reply(200, {"x-infection-found": "Resolution=2; Threat=error;"}), "eicar")

    def test_response_parser(self):
        reply = probe.read_reply(io.BytesIO(b"ICAP/1.0 200 OK\r\nX-Infection-Found: test\r\n\r\n"))
        self.assertEqual(reply.headers["x-infection-found"], "test")
        for data in (b"HTTP/1.1 200 OK\r\n\r\n", b"ICAP/1.0 204 OK\r\n", b"ICAP/1.0 200 OK\r\nX-Infection-Found: a\r\nX-Infection-Found: b\r\n\r\n"):
            with self.assertRaises(probe.ProbeError):
                probe.read_reply(io.BytesIO(data))

    def test_folded_violation_header(self):
        wire = (b"ICAP/1.0 200 OK\r\n"
                b"X-Infection-Found: Type=0; Resolution=2; Threat=Eicar-Test-Signature;\r\n"
                b"X-Violations-Found: 1\r\n\t-\r\n\tEicar-Test-Signature\r\n"
                b"\t0\r\n\t0\r\nEncapsulated: res-hdr=0, res-body=42\r\n\r\n"
                b"HTTP/1.1 403 Forbidden\r\n")
        stream = io.BytesIO(wire)
        reply = probe.read_reply(stream)
        probe.require_blocked(reply, "Eicar")
        self.assertEqual(reply.headers["x-violations-found"], "1 - Eicar-Test-Signature 0 0")
        self.assertEqual(stream.readline(), b"HTTP/1.1 403 Forbidden\r\n")

    def test_invalid_folded_headers(self):
        for headers in (b"\tOrphan\r\n", b"Bad line\r\n",
                        b"Bad Name: value\r\n", b"X-Test: " + b"a" * 8192 + b"\r\n",
                        b"X-Test: a\r\n" + (b"\t" + b"a" * 8000 + b"\r\n") * 9,
                        b"X-Infection-Found: a\r\n\tcontinued\r\nX-Infection-Found: b\r\n"):
            with self.subTest(headers=headers[:80]), self.assertRaises(probe.ProbeError):
                probe.read_reply(io.BytesIO(b"ICAP/1.0 200 OK\r\n" + headers + b"\r\n"))

    def test_freshness(self):
        now = dt.datetime(2026, 12, 7, 12, tzinfo=dt.timezone.utc)
        self.assertEqual(probe.check_freshness("ClamAV 1.5.3/123/Sun Dec  6 12:00:00 2026", 48, now), 24)
        for version in ("ClamAV 1.5.3/123/Fri Dec  4 12:00:00 2026", "ClamAV 1.5.3", "ClamAV 1.5.3/0/Sun Dec  6 12:00:00 2026"):
            with self.assertRaises(probe.ProbeError):
                probe.check_freshness(version, 48, now)

    def test_wire_preview_and_offsets(self):
        client, server = socket.socketpair()
        errors = []
        def mock_server():
            try:
                with server, server.makefile("rb") as stream:
                    header = b""
                    while not header.endswith(b"\r\n\r\n"):
                        line = stream.readline()
                        if not line:
                            raise AssertionError("Unexpected EOF")
                        header += line
                    self.assertIn(b"/AVSCAN?action=SCAN", header)
                    self.assertIn(b"Preview: 4", header)
                    import re
                    offset = int(re.search(rb"res-body=(\d+)", header)[1])
                    body_headers = stream.read(offset)
                    self.assertTrue(body_headers.endswith(b"\r\n\r\n"))
                    self.assertEqual(stream.read(14), b"4\r\nabcd\r\n0\r\n\r\n")
                    server.sendall(b"ICAP/1.0 100 Continue\r\n\r\n")
                    self.assertEqual(stream.read(14), b"4\r\nefgh\r\n0\r\n\r\n")
                    server.sendall(b"ICAP/1.0 204 No Content\r\n\r\n")
            except BaseException as exc:
                errors.append(exc)
        thread = threading.Thread(target=mock_server)
        thread.start()
        with patch.object(socket, "create_connection", return_value=client):
            probe.require_clean(probe.scan(b"abcdefgh"))
        thread.join(2)
        self.assertFalse(thread.is_alive())
        if errors:
            raise errors[0]

    def test_early_clean_rejected(self):
        client, server = socket.socketpair()
        with server:
            server.sendall(b"ICAP/1.0 204 No Content\r\n\r\n")
            with patch.object(socket, "create_connection", return_value=client), self.assertRaises(probe.ProbeError):
                probe.scan(probe.EICAR)


class HealthTests(unittest.TestCase):
    def test_health_settings(self):
        self.assertEqual(configure.health_settings({}), (3600, 3900, False))
        self.assertEqual(configure.health_settings({"CLAMAV_ICAP_SELFTEST_INTERVAL_SECONDS": "60",
                         "CLAMAV_ICAP_SELFTEST_MAX_AGE_SECONDS": "120", "CLAMAV_ICAP_HEALTHCHECK_LOG_SUCCESS": "true"}),
                         (60, 120, True))
        for env in ({"CLAMAV_ICAP_SELFTEST_INTERVAL_SECONDS": "0"},
                    {"CLAMAV_ICAP_SELFTEST_MAX_AGE_SECONDS": "3600"},
                    {"CLAMAV_ICAP_SELFTEST_INTERVAL_SECONDS": "86400"},
                    {"CLAMAV_ICAP_HEALTHCHECK_LOG_SUCCESS": "maybe"}):
            with self.subTest(env=env), self.assertRaises(ValueError):
                configure.settings(env)

    def test_debug_enables_success_output_without_engine_clean_logging(self):
        for value in ("true", "TRUE", "false", "False", ""):
            with self.subTest(value=value):
                env = {"CLAMAV_ICAP_DEBUG": value}
                self.assertEqual(configure.debug_enabled(env), value.lower() == "true")
                self.assertEqual(configure.health_settings(env)[2], value.lower() == "true")
                self.assertEqual(configure.settings(env)["LOG_CLEAN"], "no")
                self.assertTrue(configure.health_settings({**env, "CLAMAV_ICAP_HEALTHCHECK_LOG_SUCCESS": "true"})[2])
        with self.assertRaises(ValueError):
            configure.health_settings({"CLAMAV_ICAP_DEBUG": "invalid", "CLAMAV_ICAP_HEALTHCHECK_LOG_SUCCESS": "true"})

    def test_debug_routine_output_and_failure_status(self):
        for debug in ("false", "true"):
            with self.subTest(debug=debug), \
                 patch.dict(health.os.environ, {"CLAMAV_ICAP_DEBUG": debug}, clear=True), \
                 patch.object(sys, "argv", ["health.py", "routine"]), \
                 patch.object(health, "clean_check"), patch.object(health, "age", return_value=100), \
                 patch.object(sys, "stdout", new_callable=io.StringIO) as output:
                self.assertEqual(health.main(), 0)
                self.assertEqual("[HEALTHCHECK] status=PASS" in output.getvalue(), debug == "true")
            with patch.dict(health.os.environ, {"CLAMAV_ICAP_DEBUG": debug}, clear=True), \
                 patch.object(sys, "argv", ["health.py", "routine"]), \
                 patch.object(health, "clean_check", side_effect=probe.ProbeError("test failure")), \
                 patch.object(sys, "stderr", new_callable=io.StringIO) as output:
                self.assertEqual(health.main(), 1)
                self.assertIn("[HEALTHCHECK] status=FAIL - test failure", output.getvalue())

    def test_state_age_and_invalid_state(self):
        with tempfile.TemporaryDirectory() as directory:
            path = pathlib.Path(directory) / "selftest.ok"
            with self.assertRaises(probe.ProbeError):
                health.age(path, now=200)
            health.stamp(path, now=100)
            self.assertEqual(health.age(path, now=200), 100)
            for value in ("nan", "inf", "-inf", "-1", "201", "bad"):
                path.write_text(value)
                with self.subTest(value=value), self.assertRaises(probe.ProbeError):
                    health.age(path, now=200)

    def test_namespaced_signature_age(self):
        with patch.dict(health.os.environ, {"CLAMAV_ICAP_SIGNATURE_MAX_AGE_HOURS": "12",
                                           "SIGNATURE_MAX_AGE_HOURS": "99"}, clear=True), \
             patch.object(probe, "clamd_command", side_effect=["PONG", "VERSION"]), \
             patch.object(probe, "check_freshness") as freshness, \
             patch.object(probe, "scan", return_value=probe.Reply(204, {})):
            health.clean_check("routine")
            freshness.assert_called_once_with("VERSION", 12)

    def test_routine_is_clean_only(self):
        with patch.object(probe, "clamd_command", side_effect=["PONG", "VERSION"]), \
             patch.object(probe, "check_freshness") as freshness, \
             patch.object(probe, "scan", return_value=probe.Reply(204, {})) as scan, \
             patch.object(health, "age", return_value=100):
            health.routine(3900)
            scan.assert_called_once_with(probe.CLEAN, check_kind="routine-clean")
            freshness.assert_called_once()

    def test_routine_rejects_overdue_or_missing_selftest(self):
        with patch.object(health, "clean_check"), patch.object(health, "age", return_value=3901):
            with self.assertRaisesRegex(probe.ProbeError, "overdue"):
                health.routine(3900)
        with tempfile.TemporaryDirectory() as directory, patch.object(health, "clean_check"):
            with self.assertRaises(probe.ProbeError):
                health.routine(3900, path=pathlib.Path(directory) / "absent")

    def test_full_test_records_success_and_invalidates_failure(self):
        blocked = probe.Reply(200, {"x-infection-found": "Resolution=2; Threat=Eicar-Test-Signature;"})
        with tempfile.TemporaryDirectory() as directory, patch.object(health, "clean_check") as clean:
            path = pathlib.Path(directory) / "selftest.ok"
            with patch.object(probe, "scan", return_value=blocked) as scan:
                health.full_test("startup", path)
                clean.assert_called_with("startup", freshness=False)
                scan.assert_called_once_with(probe.EICAR, check_kind="startup-eicar")
            self.assertLess(health.age(path), 5)
            with patch.object(probe, "scan", return_value=probe.Reply(204, {})):
                with self.assertRaises(probe.ProbeError):
                    health.full_test("scheduled", path)
                clean.assert_called_with("scheduled", freshness=True)
            self.assertFalse(path.exists())

    def test_worker_waits_until_due_and_retries_failed_test(self):
        with patch.object(health, "age", return_value=30), \
             patch.object(health.time, "sleep", side_effect=[None, KeyboardInterrupt]) as sleep, \
             patch.object(health, "full_test", side_effect=probe.ProbeError("bad verdict")) as full:
            with self.assertRaises(KeyboardInterrupt):
                health.worker(3600)
            self.assertEqual([call.args for call in sleep.call_args_list], [(3570,), (60,)])
            full.assert_called_once_with("scheduled", health.STATE)

    def test_tagged_probe_wire(self):
        client, server = socket.socketpair()
        with server:
            server.sendall(b"ICAP/1.0 204 No Content\r\n\r\n")
            with patch.object(socket, "create_connection", return_value=client):
                probe.require_clean(probe.scan(b"abc", check_kind="routine-clean"))
            wire = server.recv(8192)
            self.assertIn(b"X-ClamAV-Check: routine-clean\r\n", wire)
            self.assertIn(b"GET /_clamav-icap/check/routine-clean HTTP/1.1\r\n", wire)
            self.assertIn(b"Host: healthcheck.local\r\n", wire)
            with self.assertRaises(ValueError):
                probe.scan(b"abc", check_kind="malicious\r\nInjected: yes")


if __name__ == "__main__":
    unittest.main()
