#!/usr/bin/env python3
"""Exercise the actual Docker ignore rules using synthetic, non-secret files."""
from pathlib import Path
import shutil
import subprocess
import tempfile

from test_repository import ROOT, RUNTIME_INPUTS

EXCLUDED = {
    ".env", ".env.prod", ".git/config", ".github/workflows/ci.yml",
    "env.example", "docker-compose.yml", "config/private.key",
    "config/untracked.conf", "config/nested/secret.conf", "scripts/private.env",
    "scripts/check_release.py", "scripts/promote_release.py",
    "Makefile", "scripts/development.py", "tests/test_development.py",
    "scripts/image_metadata.py", "scripts/install-trivy.sh",
    "scripts/scan-container.sh", "scripts/__pycache__/health.pyc",
    "apex/plugin/dist/plugin.sql", "tests/test_repository.py",
    "docs/testing.md", "release-reports/sbom.cdx.json",
    "security-reports/report.json", "ci-diagnostics/compose.log",
}


def main():
    with tempfile.TemporaryDirectory(prefix="clamav-context-") as directory:
        fixture = Path(directory) / "fixture"
        output = Path(directory) / "output"
        fixture.mkdir()
        shutil.copyfile(ROOT / ".dockerignore", fixture / ".dockerignore")
        (fixture / "Dockerfile").write_text("FROM scratch\nCOPY . /\n")
        for relative in RUNTIME_INPUTS | EXCLUDED:
            path = fixture / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("synthetic context test\n")
        # No package download, external base image, or real credential needed.
        subprocess.run([
            "docker", "buildx", "build", "--network", "none",
            "--output", f"type=local,dest={output}", str(fixture),
        ], check=True)
        actual = {p.relative_to(output).as_posix()
                  for p in output.rglob("*") if p.is_file()}
        missing = RUNTIME_INPUTS - actual
        unexpected = actual - RUNTIME_INPUTS - {"Dockerfile"}
        if missing or unexpected:
            raise SystemExit(f"Build context check failed: missing={sorted(missing)}, unexpected={sorted(unexpected)}")
        print("Build context contains only the approved runtime files and optional Dockerfile.")


if __name__ == "__main__":
    main()
