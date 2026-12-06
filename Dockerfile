FROM ubuntu:26.04

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    clamav \
    clamav-daemon \
    clamav-freshclam \
    c-icap \
    libc-icap-mod-virus-scan \
    libclamunrar \
    && rm -rf /var/lib/apt/lists/*

# Prepare runtime directories and permissions
RUN mkdir -p /var/run/clamav /var/run/c-icap /var/log/clamav /var/log/c-icap \
    && chown -R clamav:clamav /var/run/clamav /var/log/clamav /var/lib/clamav \
    && chown -R c-icap:c-icap /var/run/c-icap /var/log/c-icap \
    && usermod -aG clamav c-icap

# Configure ClamAV daemon (local Unix socket + TCP 3310)
RUN sed -i 's/^Example/#Example/' /etc/clamav/clamd.conf || true \
    && echo "TCPSocket 3310" >> /etc/clamav/clamd.conf \
    && echo "TCPAddr 0.0.0.0" >> /etc/clamav/clamd.conf \
    && echo "LocalSocket /var/run/clamav/clamd.ctl" >> /etc/clamav/clamd.conf \
    && echo "LocalSocketGroup clamav" >> /etc/clamav/clamd.conf \
    && echo "LocalSocketMode 660" >> /etc/clamav/clamd.conf

# Tune ClamAV archive scanning limits and block encrypted archives
RUN echo "ScanArchive true" >> /etc/clamav/clamd.conf \
    && echo "MaxScanSize 200M" >> /etc/clamav/clamd.conf \
    && echo "MaxFileSize 100M" >> /etc/clamav/clamd.conf \
    && echo "AlertEncryptedArchive true" >> /etc/clamav/clamd.conf

# Log all ClamAV scans (including clean files) with timestamps
RUN echo "LogClean true" >> /etc/clamav/clamd.conf \
    && echo "LogTime true" >> /etc/clamav/clamd.conf

# Allow freshclam to notify clamd to reload definitions immediately
RUN sed -i 's/^EnableReloadCommand .*/EnableReloadCommand yes/' /etc/clamav/clamd.conf \
    && grep -q '^EnableReloadCommand' /etc/clamav/clamd.conf || echo "EnableReloadCommand yes" >> /etc/clamav/clamd.conf

# Enable virus_scan, configure clamd_mod, and add AVSCAN alias for Oracle ORDS
RUN echo "Include virus_scan.conf" >> /etc/c-icap/c-icap.conf \
    && printf "Module common clamd_mod.so\nclamd_mod.ClamdSocket /var/run/clamav/clamd.ctl\n" > /etc/c-icap/clamd_mod.conf \
    && echo "Include clamd_mod.conf" >> /etc/c-icap/virus_scan.conf \
    && echo "virus_scan.DefaultEngine clamd" >> /etc/c-icap/virus_scan.conf \
    && echo "ServiceAlias AVSCAN virus_scan?allow204=on&sizelimit=off&mode=simple" >> /etc/c-icap/virus_scan.conf

# Match C-ICAP max object size to ClamAV
RUN sed -i 's|^#\?virus_scan.MaxObjectSize .*|virus_scan.MaxObjectSize 100M|' /etc/c-icap/virus_scan.conf

# Log every C-ICAP scan request with virus_scan action and virus name
RUN sed -i 's|^AccessLog |#AccessLog |' /etc/c-icap/c-icap.conf \
    && echo 'LogFormat avlog "%tl %a %im %iu %is action=%{virus_scan:action}Sa virus=%{virus_scan:virus}Sa"' >> /etc/c-icap/c-icap.conf \
    && echo 'AccessLog /var/log/c-icap/access.log avlog' >> /etc/c-icap/c-icap.conf

COPY entrypoint.sh /usr/local/bin/entrypoint.sh
RUN chmod +x /usr/local/bin/entrypoint.sh

# Pre-download initial virus definitions into the image
RUN grep -v '^NotifyClamd' /etc/clamav/freshclam.conf > /tmp/freshclam-build.conf \
    && freshclam --stdout --config-file=/tmp/freshclam-build.conf \
    && rm -f /tmp/freshclam-build.conf

EXPOSE 1344 3310

HEALTHCHECK --interval=30s --timeout=10s --start-period=120s --retries=5 \
  CMD c-icap-client -i 127.0.0.1 -p 1344 -s AVSCAN || exit 1

ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
