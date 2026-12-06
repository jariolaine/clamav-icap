# ClamAV & C-ICAP Docker for Oracle ORDS

A ready-to-use **Ubuntu 26.04** Docker setup running **ClamAV** (`clamd` + `freshclam`)
and **C-ICAP** (`virus_scan` + `clamd_mod`), pre-configured with the `AVSCAN` service
alias for **Oracle REST Data Services (ORDS)** file upload scanning.

## Features

- **Oracle ORDS Ready:** Exposes the uppercase `AVSCAN` ICAP service alias on
  port `1344`.
- **Automatic Virus Definition Updates:** Pre-loads virus definitions at build time
  (no persistent volume required) and runs `freshclam` in the background with
  immediate `clamd` reloads.
- **Archive Inspection:** Scans inside `.zip` and `.rar` (`libclamunrar`) archives
  up to `100M` per file (`200M` total scan size, configurable via environment
  variables) and blocks password-protected archives (`AlertEncryptedArchive true`).
- **Unified Docker Logging:** Streams all ClamAV scan verdicts (clean and infected)
  and C-ICAP access logs directly to `docker logs`.
- **ClamAV TCP Support:** Optionally exposes ClamAV's native TCP daemon on port `3310`.

## Prerequisites

- Docker & Docker Compose
- At least **4 GB of available RAM** (ClamAV loads signature databases into memory
  and temporarily doubles RAM usage during definition reloads)

## Quick Start

1. **Clone the repository:**

   ```bash
   git clone [https://github.com/jariolaine/clamav-icap.git](https://github.com/jariolaine/clamav-icap.git)
   cd clamav-icap
   ```

2. **Build and start the container:**

   ```bash
   docker compose up -d --build
   ```

   *(The initial build downloads the ClamAV signature database into the image, which adds ~300–400 MB and takes a minute depending on your connection.)*

3. **Check container health:**
   ```bash
   docker compose ps
   ```

   Wait until the status changes from `starting` to `healthy`.

4. **Watch scan logs in real time:**

   ```bash
   docker logs -f clamav-icap
   ```

## Configuration

### Environment Variables

| Variable | Default | Description |
|---|---|---|
| `FRESHCLAM_CHECKS` | `24` | Number of times per day `freshclam` checks for virus definition updates (24 = hourly). |
| `CLAMAV_MAX_SCAN_SIZE` | `200M` | Maximum total data size scanned per archive or container file (`MaxScanSize` in `clamd.conf`). |
| `CLAMAV_MAX_FILE_SIZE` | `100M` | Maximum individual file size to scan (`MaxFileSize` in `clamd.conf` and `virus_scan.MaxObjectSize` in `virus_scan.conf`). |

### Ports

| Port | Service | Notes |
|---|---|---|
| `1344` | C-ICAP (`AVSCAN`) | ICAP endpoint for Oracle ORDS. |
| `3310` | ClamAV (`clamd`) | Native ClamAV TCP daemon (optional). |

> **Security Note:**
> Neither C-ICAP (`1344`) nor ClamAV (`3310`) provides built-in
> authentication. By default, `docker-compose.yml` binds both ports to `127.0.0.1`.
> If ORDS runs in another container on the same Docker network, remove the
> `ports:` mapping and connect directly to `clamav-icap:1344`.

## Oracle ORDS Integration

Configure ORDS to send uploaded files to the C-ICAP server on port `1344`:

```bash
ords --config /path/to/ords/config config set icap.server 127.0.0.1
ords --config /path/to/ords/config config set icap.port 1344
```

Restart ORDS after applying the configuration. ORDS will automatically send
uploads to the `AVSCAN` ICAP service and reject files when C-ICAP returns
an `X-Infection-Found` header.

## Testing & Verification

### 1. Test ICAP `AVSCAN` Service

```bash
docker exec clamav-icap c-icap-client -i 127.0.0.1 -p 1344 -s AVSCAN
```

Expected: `ICAP/1.0 200 OK`

### 2. Test ClamAV TCP Port (`3310`)

```bash
docker exec clamav-icap bash -c 'exec 3<>/dev/tcp/127.0.0.1/3310 && printf "PING\n" >&3 && cat <&3'
```

Expected: `PONG`

### 3. Test Malware Detection (EICAR)

```bash
docker exec clamav-icap bash -c 'printf "%s" "X5O!P%@AP[4\PZX54(P^)7CC)7}\$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!\$H+H*" > /tmp/eicar.txt && c-icap-client -i 127.0.0.1 -p 1344 -s AVSCAN -f /tmp/eicar.txt -v; rm -f /tmp/eicar.txt'
```

Expected: Response contains `X-Infection-Found` and `VIRUS FOUND`.

### 4. Test Archive Scanning (EICAR inside tar.gz)

```bash
docker exec clamav-icap bash -c 'printf "%s" "X5O!P%@AP[4\PZX54(P^)7CC)7}\$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!\$H+H*" > /tmp/eicar.txt && tar -czf /tmp/eicar.tar.gz -C /tmp eicar.txt && c-icap-client -i 127.0.0.1 -p 1344 -s AVSCAN -f /tmp/eicar.tar.gz -v; rm -f /tmp/eicar.txt /tmp/eicar.tar.gz'
```

Expected: Response contains `X-Infection-Found` and `VIRUS FOUND`.
