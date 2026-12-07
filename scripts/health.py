#!/usr/bin/env python3
"""Routine clean health check and supervised, scheduled EICAR self-test."""
import argparse
import math
import os
from pathlib import Path
import sys
import tempfile
import time

from configure import health_settings
import probe

STATE = Path('/run/clamav-icap/selftest.ok')
ERRORS = (OSError, ValueError, probe.ProbeError)


def stamp(path, now=None):
    # Atomic replacement: concurrent health readers never see a partial result.
    now = time.monotonic() if now is None else now
    fd, name = tempfile.mkstemp(prefix='.selftest-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w') as stream:
            stream.write(f'{now}\n')
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def age(path, now=None):
    now = time.monotonic() if now is None else now
    try:
        value = float(path.read_text().strip())
    except (OSError, ValueError) as exc:
        raise probe.ProbeError('No successful full self-test recorded') from exc
    elapsed = now - value
    if not math.isfinite(elapsed) or value < 0 or elapsed < 0:
        raise probe.ProbeError('Invalid full self-test timestamp')
    return elapsed


def clean_check(kind, freshness=True):
    if probe.clamd_command('PING') != 'PONG':
        raise probe.ProbeError('clamd did not return PONG')
    if freshness:
        probe.check_freshness(probe.clamd_command('VERSION'),
                              int(os.getenv('CLAMAV_ICAP_SIGNATURE_MAX_AGE_HOURS') or '48'))
    probe.require_clean(probe.scan(probe.CLEAN, check_kind=f'{kind}-clean'))


def full_test(kind, path=STATE):
    print(f'[SELFTEST] phase={kind} status=RUNNING', flush=True)
    try:
        # Preserve startup's allowance for freshclam to refresh cached signatures;
        # routine health and scheduled tests always enforce freshness.
        clean_check(kind, freshness=(kind != 'startup'))
        print(f'[SELFTEST] phase={kind} clean=PASS; submitting harmless EICAR '
              '(a virus detection in the next scan is expected)', flush=True)
        probe.require_blocked(probe.scan(probe.EICAR, check_kind=f'{kind}-eicar'), 'Eicar')
        stamp(path)
    except ERRORS:
        # A failed test invalidates previous success immediately. Never suppress
        # the underlying detection or accept a stale successful verdict.
        path.unlink(missing_ok=True)
        raise
    print(f'[SELFTEST] phase={kind} status=PASS - expected EICAR rejection verified', flush=True)


def routine(max_age, success_log=False, path=STATE):
    clean_check('routine')
    elapsed = age(path)
    if elapsed > max_age:
        raise probe.ProbeError(f'Full self-test overdue ({elapsed:.0f}s; maximum {max_age}s)')
    if success_log:
        print(f'[HEALTHCHECK] status=PASS clean=PASS signatures=FRESH selftest_age_seconds={elapsed:.0f}')


def worker(interval, path=STATE):
    # Schedule relative to the startup self-test, not an immediate duplicate.
    try:
        delay = max(0, interval - age(path))
    except probe.ProbeError:
        delay = 0
    while True:
        time.sleep(delay)
        try:
            full_test('scheduled', path)
        except ERRORS as error:
            print(f'[SELFTEST] phase=scheduled status=FAIL - {error}', file=sys.stderr, flush=True)
            # Remain unhealthy until a complete retry passes. Avoid restart loops
            # during transient update failures; unexpected worker exit is supervised.
            delay = min(interval, 60)
        else:
            delay = interval


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('startup', 'routine', 'worker'))
    args = parser.parse_args()
    try:
        # Debug mode also enables successful routine probe output in Docker health history.
        interval, max_age, success_log = health_settings(os.environ)
        if args.mode == 'startup':
            full_test('startup')
        elif args.mode == 'routine':
            routine(max_age, success_log)
        else:
            worker(interval)
    except ERRORS as error:
        label = "[HEALTHCHECK]" if args.mode == "routine" else f"[SELFTEST] phase={args.mode}"
        print(f'{label} status=FAIL - {error}',
              file=sys.stderr, flush=True)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
