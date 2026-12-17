#!/usr/bin/env python3
"""Native local builds, isolated scanner tests and security scans; never publish."""
import argparse
import json
import os
from pathlib import Path
import platform
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import uuid

import image_metadata as oci

ROOT = Path(__file__).resolve().parents[1]
DEVELOPMENT_IMAGE = "clamav-icap:dev-ci"
ARCHITECTURES = {
    "x86_64": "amd64", "amd64": "amd64",
    "aarch64": "arm64", "arm64": "arm64",
}


def native_platform(requested):
    arch = ARCHITECTURES.get(platform.machine().lower())
    if platform.system() != "Linux" or arch is None:
        raise ValueError("A native AMD64 or ARM64 Linux development host is required")
    native = f"linux/{arch}"
    if requested and requested != native:
        raise ValueError(f"PLATFORM must match the native platform ({native})")
    return native


def development_env():
    # Keep Docker authentication/context and PATH, not deployment settings.
    env = {key: value for key, value in os.environ.items()
           if not key.startswith(("COMPOSE_", "CLAMAV_ICAP_", "ICAP_", "TEST_"))
           and key not in ("ALLOW_DESTRUCTIVE_TESTS", "RUN_ICAP_INTEGRATION",
                           "DOCKER_DEFAULT_PLATFORM")}
    return env


def run(*args, env, capture=False, output=None):
    return subprocess.run(args, cwd=ROOT, env=env, check=True, text=True,
                          capture_output=capture, stdout=output,
                          stderr=subprocess.STDOUT if output is not None else None).stdout


def local_docker(env, target):
    # A remote daemon could start a test service elsewhere while the probe
    # connects to a different localhost service. Only allow Unix sockets.
    endpoint = env.get("DOCKER_HOST") if not env.get("DOCKER_CONTEXT") else None
    if not endpoint:
        context = env.get("DOCKER_CONTEXT") or run("docker", "context", "show",
                                                  env=env, capture=True).strip()
        endpoint = run("docker", "context", "inspect", context, "--format",
                       "{{.Endpoints.docker.Host}}", env=env, capture=True).strip()
    if not endpoint.startswith("unix://"):
        raise ValueError("Use a local development Docker daemon (Unix socket), not a remote endpoint")
    actual = run("docker", "info", "--format", "{{.OSType}}/{{.Architecture}}",
                 env=env, capture=True).strip()
    system, _, arch = actual.partition("/")
    if system != "linux" or f"linux/{ARCHITECTURES.get(arch)}" != target:
        raise ValueError(f"Docker server {actual} does not match {target}")


def inspect_image(image, env):
    data = json.loads(run("docker", "image", "inspect", image, env=env, capture=True))
    if not isinstance(data, list) or len(data) != 1:
        raise ValueError("Expected exactly one local image")
    return data[0]


def build(image, target, env):
    source = env.get("DEV_SOURCE") or oci.SOURCE
    revision = env.get("DEV_REVISION") or "unknown"
    expected = oci.metadata(source, "dev", revision)
    run("docker", "buildx", "build", "--platform", target, "--pull",
        "--output", "type=docker,oci-mediatypes=true", "--provenance=false",
        "--sbom=false", "--build-arg", f"IMAGE_SOURCE={source}",
        "--build-arg", f"IMAGE_REVISION={revision}", "--tag", image, ".",
        env=env)
    actual = inspect_image(image, env)
    if f"{actual['Os']}/{actual['Architecture']}" != target:
        raise ValueError("Built image platform does not match the requested platform")
    oci.verify_metadata(actual["Config"]["Labels"], expected)
    if not oci.DIGEST.fullmatch(actual["Id"]):
        raise ValueError("Expected a valid local image ID")
    print(f"Built {image} ({target}): {actual['Id']}", flush=True)
    return actual["Id"]


def free_port():
    # Docker must successfully bind this port before any test connects to it.
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return str(sock.getsockname()[1])


def compose_env(env, project, image, port):
    return {**env,
            "COMPOSE_FILE": ":".join(str(ROOT / name) for name in
                                     ("docker-compose.yml", "docker-compose.publish.yml")),
            "COMPOSE_PATH_SEPARATOR": ":",
            "COMPOSE_PROJECT_NAME": project,
            "COMPOSE_DISABLE_ENV_FILE": "1",
            "COMPOSE_ENV_FILES": "/dev/null",
            "CLAMAV_ICAP_IMAGE": image,
            "CLAMAV_ICAP_BIND_ADDRESS": "127.0.0.1",
            "CLAMAV_ICAP_BIND_PORT": port,
            "ICAP_HOST": "127.0.0.1",
            "ICAP_PORT": port,
            "CLAMAV_ICAP_MAX_FILE_SIZE": "1M",
            "CLAMAV_ICAP_MAX_SCAN_SIZE": "2M",
            "TEST_FILE_LIMIT_BYTES": "1048576",
            "TEST_SCAN_LIMIT_BYTES": "2097152"}


def compose(*args, env, capture=False, output=None):
    return run("docker", "compose", *args, env=env, capture=capture, output=output)


def diagnostics(env, reports):
    for filename, args in (
        ("compose-ps.txt", ("ps", "--all")),
        ("compose.log", ("logs", "--no-color", "--tail=1000")),
    ):
        try:
            with (reports / filename).open("w") as stream:
                compose(*args, env=env, output=stream)
        except (OSError, subprocess.CalledProcessError) as error:
            print(f"Could not collect {filename}: {error}", file=sys.stderr)


def isolated_test(mode, image, tested_id, project, env, reports):
    port = free_port()
    isolated = compose_env(env, project, image, port)
    print(f"Disposable Compose project: {project}; 127.0.0.1:{port}", flush=True)
    if compose("config", "--images", env=isolated, capture=True).split() != [image]:
        raise ValueError("Unexpected Compose image; refusing to start tests")
    try:
        # Even a failed up may have created test resources.
        compose("up", "-d", "--no-build", "--pull", "never", "--wait",
                "--wait-timeout", "1500", env=isolated)
        if compose("port", "clamav-icap", "1344", env=isolated,
                   capture=True).strip() != f"127.0.0.1:{port}":
            raise ValueError("Unexpected published test endpoint")
        if inspect_image(image, env)["Id"] != tested_id:
            raise ValueError("Development image identity changed before testing")
        compose("exec", "-T", "clamav-icap", "python3",
                "/opt/clamav-icap/scripts/probe.py", env=isolated)
        if mode == "integration":
            run("python3", "-B", "tests/test_integration.py", env=isolated)
            run("bash", "tests/test_operations.sh",
                env={**isolated, "ALLOW_DESTRUCTIVE_TESTS": "yes"})
        if inspect_image(image, env)["Id"] != tested_id:
            raise ValueError("Development image identity changed during testing")
    finally:
        try:
            diagnostics(isolated, reports)
        finally:
            # Never operate on the caller's Compose project or production volumes.
            compose("down", "-v", env=isolated)


def execute(mode, target):
    env = development_env()
    local_docker(env, target)
    if mode == "integration" and not shutil.which("zip", path=env.get("PATH")):
        raise ValueError("Install zip to exercise the encrypted ZIP fixture")
    if mode == "build":
        build(DEVELOPMENT_IMAGE, target, env)
        return
    project = f"clamav-icap-dev-{uuid.uuid4().hex}"
    image = f"clamav-icap:{project}"
    reports = Path(tempfile.mkdtemp(prefix=project + "-"))
    print(f"Reports and diagnostics: {reports}", flush=True)
    try:
        tested_id = build(image, target, env)
        if mode == "scan":
            run("bash", "scripts/install-trivy.sh", str(reports / "trivy-bin"), env=env)
            run("bash", "scripts/scan-container.sh", str(reports / "trivy-bin/trivy"),
                image, str(reports / "security"), env=env)
            if inspect_image(image, env)["Id"] != tested_id:
                raise ValueError("Development image identity changed during scanning")
        else:
            isolated_test(mode, image, tested_id, project, env, reports)
    finally:
        # Keep reports and the uniquely tagged image for debugging. Do not prune.
        print(f"Reports: {reports}\nLocal test image (if built): {image}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("build", "smoke", "integration", "scan"))
    args = parser.parse_args()
    # Allow normal termination to unwind the Compose cleanup block.
    def terminate(_signal, _frame):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, terminate)
    try:
        execute(args.mode, native_platform(os.getenv("PLATFORM")))
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Development check failed: {error}\n")
    except KeyboardInterrupt:
        parser.exit(130, "Interrupted; check the reported disposable project for remaining resources\n")


if __name__ == "__main__":
    main()
