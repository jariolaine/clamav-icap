#!/usr/bin/env python3
"""Prefix foreground output, retaining child exit and signal handling."""
import argparse
import os
import re
import selectors
import signal
import subprocess
import sys
import time

from configure import debug_enabled

# Known native timestamp prefixes. Keep the date/time format shared with the
# strict routine-probe filter; the filter always sees the unmodified record.
MONTH = rb'(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)'
CLOCK = rb'(?:[01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9]'
ACCESS_TIMESTAMP = (rb'(?:0[1-9]|[12][0-9]|3[01])/' + MONTH +
                    rb'/[0-9]{4}:' + CLOCK + rb' [+-][0-9]{4} ')
CTIME = (rb'(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun) ' + MONTH +
         rb' (?: ?[1-9]|0[1-9]|[12][0-9]|3[01]) ' + CLOCK + rb' [0-9]{4}')
TIMESTAMP_PREFIXES = {
    'CLAMD': re.compile(CTIME + rb' -> '),
    'FRESHCLAM': re.compile(CTIME + rb' -> '),
    'ICAP': re.compile(CTIME + rb', (?=[0-9]+/[0-9]+, )'),
    'ICAP-SERVER': re.compile(CTIME + rb', (?=[0-9]+/[0-9]+, )'),
    'ICAP-ACCESS': re.compile(ACCESS_TIMESTAMP),
}

# Match the complete shipped avlog format, not a substring or a claim alone.
# Only the probe's literal IPv4 loopback address is eligible. Unknown formats,
# remote requests, other verdicts and malformed records are never suppressed.
ROUTINE_CLEAN = re.compile(
    ACCESS_TIMESTAMP +
    rb'127\.0\.0\.1 RESPMOD 204 action=passed virus=- check=routine-clean')


def suppress_line(component, line, debug):
    return (not debug and component == 'ICAP-ACCESS' and
            ROUTINE_CLEAN.fullmatch(line) is not None)


def format_line(component, line, *, continuation=False):
    prefix = f'[{component}]'.encode('ascii')
    if component == 'ICAP-ACCESS':
        # The request header is a claim, not authentication. Preserve the verdict text.
        match = re.search(rb' check=(routine-clean|startup-clean|startup-eicar|scheduled-clean|scheduled-eicar|manual-clean|manual-eicar)$', line.rstrip(b'\r\n'))
        if match:
            kind = (b'HEALTHCHECK' if match[1] == b'routine-clean' else
                    b'MANUAL-CHECK' if match[1].startswith(b'manual-') else b'SELFTEST')
            prefix += b' [' + kind + b'-CLAIM]'
    # Remove only a recognized leading timestamp from Docker output. A long
    # line's continuation is not the start of a new native log record.
    pattern = TIMESTAMP_PREFIXES.get(component)
    if pattern is not None and not continuation:
        match = pattern.match(line)
        if match:
            line = line[match.end():]
    return prefix + b' ' + line.rstrip(b'\n') + b'\n'


def run(component, command, debug=False):
    child = None
    pending = None

    def forward(signum, _frame):
        nonlocal pending
        pending = signum
        if child is not None:
            try:
                os.killpg(child.pid, signum)
            except ProcessLookupError:
                pass

    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, forward)
    child = subprocess.Popen(command, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, start_new_session=True)
    if pending is not None:
        forward(pending, None)
    stream = child.stdout
    output = sys.stdout.buffer
    buffer = b''
    fragmented = False
    exited_at = None
    try:
        with selectors.DefaultSelector() as selector:
            selector.register(stream, selectors.EVENT_READ)
            while True:
                rc = child.poll()
                if rc is not None and exited_at is None:
                    exited_at = time.monotonic()
                    # Descendants must not hide a failed parent by holding its pipe open.
                    forward(signal.SIGTERM, None)
                if exited_at is not None and time.monotonic() - exited_at >= 2:
                    break
                if not selector.get_map():
                    if rc is not None:
                        break
                    time.sleep(0.1)
                    continue
                for key, _ in selector.select(0.2):
                    data = os.read(key.fd, 65536)
                    if not data:
                        selector.unregister(stream)
                        continue
                    buffer += data
                    while b'\n' in buffer:
                        line, buffer = buffer.split(b'\n', 1)
                        # Never suppress a suffix of a previously emitted long line.
                        if fragmented or not suppress_line(component, line, debug):
                            output.write(format_line(component, line, continuation=fragmented))
                        fragmented = False
                    # Bound memory for unexpected unterminated native output.
                    if len(buffer) >= 65536:
                        output.write(format_line(component, buffer, continuation=fragmented))
                        buffer = b''
                        fragmented = True
                    output.flush()
        if buffer:
            output.write(format_line(component, buffer, continuation=fragmented))
            output.flush()
        rc = child.wait()
        return rc if rc >= 0 else 128 - rc
    finally:
        stream.close()
        # Do not leave an unsupervised service after a forwarding failure.
        forward(signal.SIGKILL, None)
        child.wait()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('component', choices=('CLAMD', 'FRESHCLAM', 'ICAP',
                                              'ICAP-ACCESS', 'ICAP-SERVER', 'LOGROTATE'))
    parser.add_argument('command', nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if not args.command:
        parser.error('a command is required')
    try:
        debug = debug_enabled(os.environ)
    except ValueError as error:
        parser.error(str(error))
    return run(args.component, args.command, debug)


if __name__ == '__main__':
    sys.exit(main())
