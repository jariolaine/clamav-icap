#!/usr/bin/env python3
"""Fail-closed CI and release identity checks; no registry writes."""
import argparse
import json
import re
import subprocess
import sys

DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
COMMIT = re.compile(r"[0-9a-f]{40}")


def require_ci(event, ref, default_branch, unit, build, integration):
    """Require the documented event-specific tier, including expected skips."""
    if event not in {"push", "pull_request", "workflow_dispatch"}:
        raise ValueError(f"Unexpected CI event: {event}")
    full = event == "workflow_dispatch" or (
        event == "push" and ref == f"refs/heads/{default_branch}"
    )
    expected = ("success", "skipped", "success") if full else (
        "success", "success", "skipped"
    )
    actual = (unit, build, integration)
    if actual != expected:
        raise RuntimeError(
            f"CI tier {'integration' if full else 'build'}: "
            f"expected unit/build/integration={expected}, got {actual}"
        )
    print(f"CI tier {'integration' if full else 'build'} passed")


def api_pages(endpoint, collection, **query):
    """Return all items from a paginated, read-only GitHub Actions API call."""
    # Older gh versions support --paginate but not --slurp. Decode each
    # successive response object without assuming newline-delimited pages.
    cmd = ["gh", "api", "--method", "GET", endpoint, "--paginate",
           "-f", "per_page=100"]
    for key, value in query.items():
        cmd.extend(["-f", f"{key}={value}"])
    remaining = subprocess.run(cmd, check=True, capture_output=True,
                               text=True).stdout.lstrip()
    decoder = json.JSONDecoder()
    pages = []
    while remaining:
        page, end = decoder.raw_decode(remaining)
        pages.append(page)
        remaining = remaining[end:].lstrip()
    if not pages:
        raise RuntimeError(f"No valid API pages for {collection}")
    entries = []
    for page in pages:
        if not isinstance(page, dict) or not isinstance(page.get(collection), list):
            raise RuntimeError(f"Malformed API response for {collection}")
        if any(not isinstance(item, dict) for item in page[collection]):
            raise RuntimeError(f"Malformed API item for {collection}")
        entries.extend(page[collection])
    return entries


def require_main_ci(repository, commit, default_branch, api=api_pages):
    """Require the latest applicable main integration run and its actual gate."""
    if not COMMIT.fullmatch(commit) or not default_branch:
        raise ValueError("Invalid commit or default branch")
    runs = api(f"repos/{repository}/actions/workflows/ci.yml/runs",
               "workflow_runs", branch=default_branch, head_sha=commit)
    applicable = [
        run for run in runs
        if run.get("head_sha") == commit
        and run.get("head_branch") == default_branch
        and run.get("event") in {"push", "workflow_dispatch"}
        and (run.get("head_repository") or {}).get("full_name", "").lower()
        == repository.lower()
    ]
    if not applicable:
        raise RuntimeError(f"No default-branch CI run for {commit}")
    # Reruns retain the run ID; choose the newest applicable run, then its
    # current attempt. Never fall back to an older successful run.
    run = max(applicable, key=lambda item: (item["created_at"], item["id"]))
    run_id, attempt = run["id"], run["run_attempt"]
    if not (isinstance(run_id, int) and run_id > 0
            and isinstance(attempt, int) and attempt > 0):
        raise RuntimeError("Invalid CI run identity")
    if run.get("status") != "completed" or run.get("conclusion") != "success":
        raise RuntimeError(
            f"Latest default-branch CI run {run_id} attempt {attempt} "
            f"is {run.get('status')}/{run.get('conclusion')}; require success"
        )
    jobs = api(f"repos/{repository}/actions/runs/{run_id}/attempts/{attempt}/jobs",
               "jobs")
    gates = [job for job in jobs if job.get("name") == "CI required"]
    if len(gates) != 1 or gates[0].get("status") != "completed" or (
            gates[0].get("conclusion") != "success"):
        raise RuntimeError(f"Run {run_id} attempt {attempt} lacks successful CI required")
    print(f"Default-branch CI run {run_id}, attempt {attempt}, passed for {commit}")


def require_platform_manifest(manifest, digest, tested_id):
    """Verify classic (config ID) and containerd (manifest ID) image stores."""
    if not DIGEST.fullmatch(digest) or not DIGEST.fullmatch(tested_id):
        raise ValueError("Invalid manifest digest or tested image ID")
    if not isinstance(manifest, dict):
        raise RuntimeError("Expected a single-platform schema-v2 manifest")
    config = manifest.get("config")
    if (manifest.get("schemaVersion") != 2 or "manifests" in manifest
            or not isinstance(config, dict)
            or not isinstance(manifest.get("layers"), list)
            or not isinstance(config.get("digest"), str)
            or not DIGEST.fullmatch(config["digest"])):
        raise RuntimeError("Expected a single-platform schema-v2 manifest")
    if digest != tested_id and config["digest"] != tested_id:
        raise RuntimeError("Registry manifest does not reference the tested image")
    print(f"Verified tested image {tested_id} at {digest}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    ci = commands.add_parser("ci-result")
    for option in ("event", "ref", "default-branch", "unit", "build", "integration"):
        ci.add_argument(f"--{option}", required=True)
    release = commands.add_parser("main-ci")
    for option in ("repository", "commit", "default-branch"):
        release.add_argument(f"--{option}", required=True)
    platform = commands.add_parser("platform-manifest")
    platform.add_argument("--digest", required=True)
    platform.add_argument("--tested-id", required=True)
    args = parser.parse_args()
    try:
        if args.command == "ci-result":
            require_ci(args.event, args.ref, args.default_branch,
                       args.unit, args.build, args.integration)
        elif args.command == "main-ci":
            require_main_ci(args.repository, args.commit, args.default_branch)
        else:
            require_platform_manifest(json.load(sys.stdin), args.digest, args.tested_id)
    except subprocess.CalledProcessError:
        # Don't dump API response bodies or credentials; fail closed.
        parser.exit(1, "Release/CI gate failed: GitHub API request failed\n")
    except (ValueError, RuntimeError, KeyError, TypeError) as error:
        parser.exit(1, f"Release/CI gate failed: {error}\n")


if __name__ == "__main__":
    main()
