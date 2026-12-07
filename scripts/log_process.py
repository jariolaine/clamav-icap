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


def format_line(component, line):
    prefix = f'[{component}]'.encode('ascii')
    if component == 'ICAP-ACCESS':
        # The request header is a claim, not authentication. Never filter a verdict.
        match = re.search(rb' check=(routine-clean|startup-clean|startup-eicar|scheduled-clean|scheduled-eicar|manual-clean|manual-eicar)$', line.rstrip(b'\r\n'))
        if match:
            kind = (b'HEALTHCHECK' if match[1] == b'routine-clean' else
                    b'MANUAL-CHECK' if match[1].startswith(b'manual-') else b'SELFTEST')
            prefix += b' [' + kind + b'-CLAIM]'
    return prefix + b' ' + line.rstrip(b'\n') + b'\n'


def run(component, command):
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
                        output.write(format_line(component, line))
                    # Bound memory for unexpected unterminated native output.
                    if len(buffer) >= 65536:
                        output.write(format_line(component, buffer))
                        buffer = b''
                    output.flush()
        if buffer:
            output.write(format_line(component, buffer))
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
    return run(args.component, args.command)


if __name__ == '__main__':
    sys.exit(main())
