ARG CLAMAV_ICAP_BASE_IMAGE=ubuntu:26.04
FROM ${CLAMAV_ICAP_BASE_IMAGE}
# Local builds are explicitly development images. Release workflows pass
# the validated version and full source commit before building and testing.
ARG IMAGE_SOURCE=https://github.com/jariolaine/clamav-icap
ARG IMAGE_VERSION=dev
ARG IMAGE_REVISION=unknown
LABEL org.opencontainers.image.title="ClamAV ICAP for Oracle ORDS" \
      org.opencontainers.image.description="ClamAV and C-ICAP antivirus scanning service for Oracle ORDS, APEX and other ICAP clients" \
      org.opencontainers.image.source="$IMAGE_SOURCE" \
      org.opencontainers.image.url="$IMAGE_SOURCE" \
      org.opencontainers.image.licenses="MIT" \
      org.opencontainers.image.version="$IMAGE_VERSION" \
      org.opencontainers.image.revision="$IMAGE_REVISION"

# Prevent package post-install scripts from starting services during the build.
# Remove Ubuntu's unused Pebble service manager to reduce the attack surface.
RUN printf '#!/bin/sh\nexit 101\n' > /usr/sbin/policy-rc.d \
    && chmod +x /usr/sbin/policy-rc.d \
    && apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
       ca-certificates clamav clamav-daemon clamav-freshclam clamdscan \
       c-icap libc-icap-mod-virus-scan libclamunrar python3 logrotate util-linux \
    && DEBIAN_FRONTEND=noninteractive apt-get upgrade -y --with-new-pkgs --no-install-recommends \
    && rm -f /usr/bin/pebble \
    && rm -rf /var/lib/apt/lists/* \
    && usermod -aG clamav c-icap \
    && mkdir -p /opt/clamav-icap/config /var/lib/clamav \
    && cp /etc/c-icap/c-icap.conf /opt/clamav-icap/config/c-icap.package.conf \
    && dpkg-query -W > /opt/clamav-icap/packages.tsv

# Explicit runtime inputs only; CI/release helpers and local files never enter
# the scanner image. Keep the matching .dockerignore allowlist in sync.
COPY config/c-icap.policy.conf config/clamd.conf config/clamd_mod.conf \
     config/freshclam.conf config/logrotate.conf config/virus_scan.conf \
     /opt/clamav-icap/config/
COPY scripts/configure.py scripts/entrypoint.sh scripts/health.py \
     scripts/log_process.py scripts/probe.py /opt/clamav-icap/scripts/
RUN chmod 755 /opt/clamav-icap/scripts/*.sh /opt/clamav-icap/scripts/*.py \
    && python3 /opt/clamav-icap/scripts/configure.py

ENV TZ=UTC PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
EXPOSE 1344
HEALTHCHECK --interval=60s --timeout=25s --start-period=20m --retries=3 \
    CMD ["python3", "/opt/clamav-icap/scripts/health.py", "routine"]
ENTRYPOINT ["/opt/clamav-icap/scripts/entrypoint.sh"]
