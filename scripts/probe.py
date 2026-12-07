#!/usr/bin/env python3
"""Strict ORDS-style ICAP smoke test; no third-party Python dependencies."""
import argparse
import datetime as dt
import os
import re
import socket
import sys
from dataclasses import dataclass

# Standard harmless EICAR antivirus test string, assembled at runtime.
EICAR = (b"X5O!P%@AP[4\\PZX54(P^)7CC)7}" +
         b"$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*")
CLEAN = b"Ordinary clean upload for ICAP health check.\n"


class ProbeError(RuntimeError):
    pass


@dataclass
class Reply:
    code: int
    headers: dict


def read_reply(stream):
    line = stream.readline(4097)
    match = re.fullmatch(rb"ICAP/1\.0 ([0-9]{3}) [^\r\n]*\r\n", line)
    if not match:
        raise ProbeError(f"Invalid ICAP status: {line[:160]!r}")
    headers = {}
    total = len(line)
    previous_key = None
    while True:
        line = stream.readline(8193)
        total += len(line)
        if not line.endswith(b"\r\n") or len(line) > 8192 or total > 65536:
            raise ProbeError("Malformed or oversized ICAP response header")
        if line == b"\r\n":
            break
        # C-ICAP emits folded X-Violations-Found fields with tab-prefixed
        # continuation lines. Unfold whitespace without treating them as fields.
        if line.startswith((b" ", b"\t")):
            if previous_key is None:
                raise ProbeError("ICAP header continuation without a field")
            headers[previous_key] += " " + line[:-2].decode("latin1").strip()
            continue
        if b":" not in line:
            raise ProbeError("Malformed ICAP response header (missing colon)")
        name, value = line[:-2].split(b":", 1)
        if not re.fullmatch(rb"[!#$%&'*+.^_`|~0-9A-Za-z-]+", name):
            raise ProbeError("Invalid ICAP response header name")
        key = name.decode("ascii").lower()
        if key in headers and key == "x-infection-found":
            raise ProbeError("Duplicate infection verdict header")
        headers[key] = value.decode("latin1").strip()
        previous_key = key
    return Reply(int(match[1]), headers)


def chunk(data):
    return f"{len(data):x}\r\n".encode() + data + b"\r\n" if data else b""


def scan(data, host="127.0.0.1", port=1344, timeout=8, preview=4,
         content_type="application/octet-stream", check_kind=None):
    """Send RESPMOD with ORDS action=SCAN, preview, and correct byte offsets."""
    marker = b""
    if check_kind is None:
        req = b"GET /upload HTTP/1.1\r\nHost: ords.local\r\n\r\n"
    else:
        if check_kind not in {"routine-clean", "startup-clean", "startup-eicar",
                              "scheduled-clean", "scheduled-eicar", "manual-clean", "manual-eicar"}:
            raise ValueError("Invalid internal check kind")
        req = (f"GET /_clamav-icap/check/{check_kind} HTTP/1.1\r\n"
               "Host: healthcheck.local\r\n\r\n").encode("ascii")
        marker = f"X-ClamAV-Check: {check_kind}\r\n".encode("ascii")
    res = (f"HTTP/1.1 200 OK\r\nContent-Type: {content_type}\r\n"
           f"Content-Length: {len(data)}\r\n\r\n").encode("ascii")
    header = (f"RESPMOD icap://{host}:{port}/AVSCAN?action=SCAN ICAP/1.0\r\n"
              f"Host: {host}:{port}\r\nAllow: 204\r\nConnection: close\r\n"
              f"Preview: {preview}\r\n"
              f"Encapsulated: req-hdr=0, res-hdr={len(req)}, "
              f"res-body={len(req)+len(res)}\r\n").encode("ascii") + marker + b"\r\n"
    first, rest = data[:preview], data[preview:]
    with socket.create_connection((host, port), timeout=timeout) as sock:
        sock.settimeout(timeout)
        with sock.makefile("rb") as stream:
            sock.sendall(header + req + res + chunk(first) +
                         (b"0\r\n\r\n" if rest else b"0; ieof\r\n\r\n"))
            reply = read_reply(stream)
            if rest and reply.code == 100:
                for offset in range(0, len(rest), 65536):
                    sock.sendall(chunk(rest[offset:offset+65536]))
                sock.sendall(b"0\r\n\r\n")
                reply = read_reply(stream)
            elif rest and reply.code == 204:
                raise ProbeError("Server returned clean before receiving full object")
            if reply.code == 100:
                raise ProbeError("Unexpected ICAP continuation")
            return reply


def require_clean(reply):
    if reply.code != 204 or "x-infection-found" in reply.headers:
        raise ProbeError(f"Expected clean ICAP 204; got {reply.code} {reply.headers}")


def require_blocked(reply, threat=None):
    value = reply.headers.get("x-infection-found", "")
    # Oracle's documented infection response contains Resolution=2 and Threat.
    if reply.code != 200 or not re.search(r"\bResolution\s*=\s*2\b", value, re.I) or not re.search(r"\bThreat\s*=\s*[^;\s]", value, re.I):
        raise ProbeError(f"Expected blocked ICAP 200 with X-Infection-Found; got {reply.code} {reply.headers}")
    if threat and threat.lower() not in value.lower():
        raise ProbeError(f"Expected threat {threat!r}; got {value!r}")


def clamd_command(command, path="/run/clamav/clamd.ctl", timeout=3):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(timeout)
        sock.connect(path)
        sock.sendall(b"z" + command.encode("ascii") + b"\0")
        data = bytearray()
        while b"\0" not in data and len(data) < 4096:
            part = sock.recv(4096)
            if not part:
                break
            data.extend(part)
    if b"\0" not in data:
        raise ProbeError("Incomplete clamd response")
    return bytes(data).split(b"\0", 1)[0].decode("ascii")


def check_freshness(version, max_age, now=None):
    # VERSION reports the loaded daily database version and creation timestamp.
    fields = version.split("/", 2)
    if len(fields) != 3 or not fields[1].isdigit() or int(fields[1]) <= 0:
        raise ProbeError(f"Cannot determine loaded signature version: {version}")
    try:
        timestamp = dt.datetime.strptime(fields[2], "%a %b %d %H:%M:%S %Y").replace(tzinfo=dt.timezone.utc)
    except ValueError as exc:
        raise ProbeError(f"Invalid signature timestamp: {version}") from exc
    now = now or dt.datetime.now(dt.timezone.utc)
    age = (now - timestamp).total_seconds() / 3600
    if age < -1 or age > max_age:
        raise ProbeError(f"Loaded daily signatures are {age:.1f} hours old (maximum {max_age}h)")
    return age


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=1344)
    parser.add_argument("--skip-freshness", action="store_true", help="Startup only: allow updater time to refresh an existing database")
    args = parser.parse_args()
    try:
        if clamd_command("PING") != "PONG":
            raise ProbeError("clamd did not return PONG")
        if not args.skip_freshness:
            max_age = int(os.getenv("CLAMAV_ICAP_SIGNATURE_MAX_AGE_HOURS") or "48")
            check_freshness(clamd_command("VERSION"), max_age)
        require_clean(scan(CLEAN, args.host, args.port, check_kind="manual-clean"))
        require_blocked(scan(EICAR, args.host, args.port, check_kind="manual-eicar"), "Eicar")
    except (OSError, ValueError, ProbeError) as error:
        print(f"Health check failed: {error}", file=sys.stderr)
        return 1
    print("clamd, clean ICAP verdict and EICAR rejection verified")
    return 0


if __name__ == "__main__":
    sys.exit(main())
