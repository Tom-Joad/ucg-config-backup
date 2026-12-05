# linuxserver.io's Alpine 3.24 base: s6-overlay, PUID/PGID/UMASK/TZ, the abc
# user, cron and docker mods, as in every linuxserver.io container.
# Pinned by digest (a multi-arch index); Dependabot proposes new digests.
FROM ghcr.io/linuxserver/baseimage-alpine:3.25@sha256:f17311cace39ede54122421b6fe62541a8f94487a288cbe027d9a405521e3ec8

# image.source makes a GHCR package inherit the repository's visibility.
LABEL org.opencontainers.image.source="https://github.com/Tom-Joad/ucg-config-backup" \
      org.opencontainers.image.title="ucg-config-backup" \
      org.opencontainers.image.description="Scheduled local config backups of a UniFi OS console (UCG Ultra, UDM, ...), no cloud connection needed" \
      org.opencontainers.image.licenses="MIT"

# A failing init step (a missing or malformed setting) stops the container
# instead of leaving it up without a scheduler.
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    S6_BEHAVIOUR_IF_STAGE2_FAILS=2

COPY requirements.txt /tmp/requirements.txt

# /lsiopy is linuxserver.io's place for a Python venv and already on PATH.
# pip is only needed to build the image. It is removed afterwards: that drops
# its CVE surface (e.g. CVE-2025-8869) and anything an attacker could use to
# pull code into a running container. The upgrade picks up Alpine fixes newer
# than the pinned base image.
# The ARG reaches the RUN steps of the build only: no update ping from pip.
ARG PIP_DISABLE_PIP_VERSION_CHECK=1
RUN apk upgrade --no-cache \
 && apk add --no-cache python3 \
 && python3 -m venv /lsiopy \
 && /lsiopy/bin/pip install --no-cache-dir --requirement /tmp/requirements.txt \
 && /lsiopy/bin/pip uninstall --yes pip \
 && rm /tmp/requirements.txt

COPY backup.py /usr/local/bin/backup.py
# The base image's own root crontab (its periodic maintenance jobs); the init
# step appends the backup to it instead of replacing it.
RUN mkdir -p /usr/local/share/ucg-config-backup \
 && cp /etc/crontabs/root /usr/local/share/ucg-config-backup/crontab.root
# s6 services (init-ucg-config, svc-ucg-initial) and the cron wrapper.
COPY root/ /
RUN chmod +x /usr/local/bin/backup.py /usr/local/bin/ucg-backup \
 && chmod +x /etc/s6-overlay/s6-rc.d/init-ucg-config/run /etc/s6-overlay/s6-rc.d/svc-ucg-initial/run \
 && printf 'ucg-config-backup version: %s\n' "$(python3 /usr/local/bin/backup.py --version)" > /build_version

# Backups are written here, owned by PUID:PGID. There is no /config volume:
# the container keeps no state, its crontab is rebuilt at every start.
VOLUME /backups

# The base image runs cron as `busybox crond`, so the process name is
# "busybox"; match the command line instead.
HEALTHCHECK --interval=5m --timeout=5s --start-period=30s --retries=3 \
  CMD pgrep -f "^busybox crond" >/dev/null || exit 1

# The entrypoint stays the base image's /init (s6-overlay), which must run as
# PID 1: don't add `--init` to `docker run`, and don't use `--user` (set
# PUID/PGID instead).
