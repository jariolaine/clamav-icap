#!/usr/bin/env python3
"""Validate environment and render canonical configuration from immutable inputs."""
import argparse
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config"
MIB = 1024 * 1024


def number(env, key, default, low, high):
    value = env.get(key) or str(default)
    if not re.fullmatch(r"[0-9]{1,9}", value) or not low <= int(value) <= high:
        raise ValueError(f"{key} must be an integer in {low}..{high}")
    return int(value)


def size(env, key, default, low, high):
    value = env.get(key) or default
    match = re.fullmatch(r"([1-9][0-9]{0,9})([KMkm]?)", value)
    if not match:
        raise ValueError(f"{key} must be a positive size in bytes, K or M")
    count, suffix = match.groups()
    result = int(count) * {"": 1, "K": 1024, "M": MIB}[suffix.upper()]
    if not low <= result <= high:
        raise ValueError(f"{key} must be between {low} and {high} bytes")
    return result


def boolean(env, key, default=False):
    value = (env.get(key) or str(default)).lower()
    if value not in {"true", "false"}:
        raise ValueError(f"{key} must be true or false")
    return value == "true"


def debug_enabled(env):
    return boolean(env, "CLAMAV_ICAP_DEBUG")


def health_settings(env):
    interval = number(env, "CLAMAV_ICAP_SELFTEST_INTERVAL_SECONDS", 3600, 60, 86400)
    max_age = number(env, "CLAMAV_ICAP_SELFTEST_MAX_AGE_SECONDS", 3900, 120, 90000)
    if max_age < interval + 60:
        raise ValueError("CLAMAV_ICAP_SELFTEST_MAX_AGE_SECONDS must exceed the interval by at least 60 seconds")
    success = boolean(env, "CLAMAV_ICAP_HEALTHCHECK_LOG_SUCCESS")
    debug = debug_enabled(env)
    return interval, max_age, success or debug


def settings(env):
    health_settings(env)
    values = {
        "MAX_FILE": size(env, "CLAMAV_ICAP_MAX_FILE_SIZE", "100M", MIB, 1024 * MIB),
        "MAX_SCAN": size(env, "CLAMAV_ICAP_MAX_SCAN_SIZE", "200M", MIB, 2047 * MIB),
        "THREADS": number(env, "CLAMAV_ICAP_MAX_THREADS", 8, 1, 16),
        "QUEUE": number(env, "CLAMAV_ICAP_MAX_QUEUE", 32, 2, 128),
        "RECURSION": number(env, "CLAMAV_ICAP_MAX_RECURSION", 17, 1, 64),
        "FILES": number(env, "CLAMAV_ICAP_MAX_FILES", 10000, 1, 100000),
        "SCAN_TIME": number(env, "CLAMAV_ICAP_MAX_SCAN_TIME", 120000, 1000, 150000),
        "CHECKS": number(env, "CLAMAV_ICAP_FRESHCLAM_CHECKS", 24, 1, 24),
    }
    if values["MAX_SCAN"] < values["MAX_FILE"]:
        raise ValueError("CLAMAV_ICAP_MAX_SCAN_SIZE must be >= CLAMAV_ICAP_MAX_FILE_SIZE")
    if values["QUEUE"] < 2 * values["THREADS"]:
        raise ValueError("CLAMAV_ICAP_MAX_QUEUE must be at least twice CLAMAV_ICAP_MAX_THREADS")
    values["LOG_CLEAN"] = "yes" if boolean(env, "CLAMAV_ICAP_LOG_CLEAN") else "no"
    number(env, "CLAMAV_ICAP_STARTUP_TIMEOUT", 180, 10, 900)
    number(env, "CLAMAV_ICAP_INITIAL_UPDATE_TIMEOUT", 900, 30, 1800)
    number(env, "CLAMAV_ICAP_SIGNATURE_MAX_AGE_HOURS", 48, 1, 168)
    return values


def render(template, values):
    text = re.sub(r"@([A-Z_]+)@", lambda m: str(values[m[1]]), template)
    return text


def directive(line):
    line = line.strip()
    return line.split()[0].lower() if line and not line.startswith("#") else ""


def merge_icap(base, policy):
    # Preserve package-specific architecture paths, magic database and templates.
    # Replace managed directives instead of appending duplicate settings.
    managed = {directive(line) for line in policy.splitlines()} - {""}
    managed |= {"user", "group", "service", "servicealias", "logger", "include", "logformat"}
    return "\n".join(line for line in base.splitlines() if directive(line) not in managed) + "\n\n" + policy


def configure(destination, base, env):
    values = settings(env)
    clam = destination / "clamav"
    icap = destination / "c-icap"
    clam.mkdir(parents=True, exist_ok=True)
    icap.mkdir(parents=True, exist_ok=True)
    for name in ("clamd.conf", "freshclam.conf"):
        (clam / name).write_text(render((CONFIG / name).read_text(), values))
    fresh = (clam / "freshclam.conf").read_text()
    (clam / "freshclam-init.conf").write_text("\n".join(line for line in fresh.splitlines()
        if directive(line) != "notifyclamd") + "\n")
    for name in ("virus_scan.conf", "clamd_mod.conf"):
        (icap / name).write_text(render((CONFIG / name).read_text(), values))
    policy = (CONFIG / "c-icap.policy.conf").read_text()
    (icap / "c-icap.conf").write_text(merge_icap(base.read_text(), policy))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", type=Path, default=Path("/etc"))
    parser.add_argument("--base", type=Path, default=CONFIG / "c-icap.package.conf")
    args = parser.parse_args()
    try:
        configure(args.destination, args.base, os.environ)
    except (ValueError, OSError, KeyError) as error:
        parser.exit(1, f"Configuration error: {error}\n")


if __name__ == "__main__":
    main()
