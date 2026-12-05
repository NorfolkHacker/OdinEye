# Ragnar — headless web UI in a container
#
# Runs the full Ragnar web dashboard and scanning engine with no e-Paper / GPIO
# hardware. The physical display, buttons, UPS and LED-matrix are Raspberry-Pi
# only and are skipped automatically in headless mode (RAGNAR_HEADLESS=1).
#
# Build:  docker compose build      (or: docker build -t ragnar .)
# Run:    docker compose up -d
# See docs/DOCKER.md for the full guide.

FROM docker.io/library/python:3.11-slim-bookworm

ENV DEBIAN_FRONTEND=noninteractive \
    RAGNAR_HEADLESS=1 \
    RAGNAR_WEB_PORT=8000 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# System packages Ragnar shells out to (network / security tooling) plus the
# shared libraries a few Python wheels load at runtime. Hardware-only packages
# (SPI, GPIO, e-Paper) are intentionally omitted — the container is headless.
RUN apt-get update && apt-get install -y --no-install-recommends \
        git \
        sudo \
        nmap \
        tcpdump \
        iproute2 \
        iputils-ping \
        iperf3 \
        iw \
        wireless-tools \
        net-tools \
        dnsutils \
        rfkill \
        lsof \
        procps \
        sqlite3 \
        openssh-client \
        curl \
        wget \
        ca-certificates \
        libpcap0.8 \
        libopenjp2-7 \
        libjpeg62-turbo \
        zlib1g \
        libssl3 \
        libffi8 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /opt/ragnar

# Install Python deps first for layer caching. requirements.txt stays the single
# source of truth: we strip only the Raspberry-Pi-only packages (GPIO / SPI /
# UPS / LED-matrix / I2C), which cannot build or serve any purpose headless.
COPY requirements.txt /tmp/requirements.txt
RUN grep -viE '^(RPi\.GPIO|spidev|python-prctl|pisugar|smbus2|luma\.)' \
        /tmp/requirements.txt > /tmp/requirements-docker.txt \
    && apt-get update \
    && apt-get install -y --no-install-recommends gcc libc6-dev \
    && pip install --no-cache-dir -r /tmp/requirements-docker.txt \
    && apt-get purge -y gcc libc6-dev \
    && apt-get autoremove -y \
    && rm -rf /var/lib/apt/lists/*

# Web scanners for Adv Scan. Neither comes from apt: Debian's nikto is in
# non-free (and years old) and its sqlmap lags upstream, so both are git clones
# with a launcher on PATH, the same layout install_advanced_tools.sh uses.
# Nikto's Perl modules: XML::Writer + JSON for its reports, Net::SSLeay /
# IO::Socket::SSL so it can scan HTTPS sites. (ZAP is not in the image: on the
# Deck it runs as a Flatpak outside the container, see deck/zap/.)
RUN apt-get update && apt-get install -y --no-install-recommends \
        perl \
        libnet-ssleay-perl \
        libio-socket-ssl-perl \
        libjson-perl \
        libxml-writer-perl \
    && rm -rf /var/lib/apt/lists/* \
    && git clone --depth 1 https://github.com/sullo/nikto.git /opt/nikto \
    && printf '#!/bin/sh\nexec perl /opt/nikto/program/nikto.pl "$@"\n' > /usr/local/bin/nikto \
    && chmod 755 /usr/local/bin/nikto \
    && git clone --depth 1 https://github.com/sqlmapproject/sqlmap.git /opt/sqlmap \
    && ln -s /opt/sqlmap/sqlmap.py /usr/local/bin/sqlmap \
    && rm -rf /opt/nikto/.git /opt/sqlmap/.git \
    && nikto -Version >/dev/null \
    && python3 /opt/sqlmap/sqlmap.py --version

# Application source
COPY . /opt/ragnar

# Best-effort: nmap vulners script for CVE-tagged scans (needs network at build).
RUN wget -q -O /usr/share/nmap/scripts/vulners.nse \
        https://raw.githubusercontent.com/vulnersCom/nmap-vulners/master/vulners.nse \
    && nmap --script-updatedb >/dev/null 2>&1 \
    || echo "vulners.nse not fetched (offline build) — scans still work without it"

EXPOSE 8000

# Runtime state lives here; mount these for persistence (see docker-compose.yml).
VOLUME ["/opt/ragnar/data", "/opt/ragnar/config", "/opt/ragnar/certs"]

ENTRYPOINT ["/opt/ragnar/docker/entrypoint.sh"]
CMD ["python3", "headlessRagnar.py"]
