# ucg-config-backup Docker Container

A self-contained container that backs up the configuration of a Ubiquiti
UniFi Cloud Gateway Ultra, or any other UniFi OS console (UDM, UDM-Pro,
UDM-SE, Cloud Key Gen2+, ...), on a timer. The console does not need to
be connected to Ubiquiti's cloud.

Instead of relying on UniFi OS "Automated System Backups" (which only run
when the console is cloud-connected and upload the backup off-site), this
container calls the same local API the console's own **Download Backup**
buttons use. It logs in with a local admin account and saves two files to
a mounted volume:

* the **system backup** of the console (the one the UniFi OS settings offer
  as "Backup for All Applications and Settings"), a `.unifi` file, and
* the backup of the **Network application** (`cmd/backup`), a `.unf` file.
  It is part of the system backup, and it is the file a self-hosted
  UniFi Network server can restore.

On a console without the Network application, such as a UniFi NVR running
Protect, set `NETWORK_BACKUP=false` and only the system backup is saved, see
[Consoles without the Network application](#consoles-without-the-network-application-unifi-nvr).
One container can back up several consoles, for example a gateway and an
NVR, see [Several consoles](#several-consoles).

Built on linuxserver.io's Alpine base image, with the usual `PUID`, `PGID`,
`UMASK` and `TZ` settings.

## Table of contents

* [How it works](#how-it-works)
* [Prerequisites on the UCG Ultra](#prerequisites-on-the-ucg-ultra)
  * [Consoles without the Network application (UniFi NVR)](#consoles-without-the-network-application-unifi-nvr)
* [Supported architectures](#supported-architectures)
* [Version tags](#version-tags)
* [Usage](#usage)
  * [docker compose](#docker-compose-recommended)
  * [docker cli](#docker-cli)
  * [Unraid](#unraid)
  * [Synology (Container Manager / Docker)](#synology-container-manager--docker)
* [Parameters](#parameters)
* [Environment variables](#environment-variables)
* [Several consoles](#several-consoles)
* [Webhook notifications](#webhook-notifications)
  * [Healthchecks.io](#healthchecksio)
  * [Home Assistant](#home-assistant)
* [Volumes / paths](#volumes--paths)
* [Upgrading](#upgrading)
* [Security notes](#security-notes)
* [Troubleshooting](#troubleshooting)
* [Support info](#support-info)
* [Building locally and running the tests](#building-locally-and-running-the-tests)
* [Changelog, security and license](#changelog-security-and-license)

## How it works

On each run (scheduled via `CRON_SCHEDULE`, plus an optional immediate run
at container start via `RUN_ON_START`) the container:

1. Logs in at `/api/auth/login` with a local admin account (username +
   password, no cloud SSO, no 2FA) and captures the CSRF token.
2. Triggers a backup via the proxied Network API (`cmd/backup`).
3. Downloads the returned one-time backup URL and saves it as
   `ucg-backup-<timestamp>.unf` into `/backups`. A download that turns out
   to be a web page, an error message or something far too small to be a
   backup (under 1 KiB) fails the run and is not kept.
   `NETWORK_BACKUP=false` skips steps 2 and 3.
4. Downloads the console's system backup (`/api/backup/download`) and
   saves it as `ucg-system-backup-<timestamp>.unifi`, with the same check.
   `SYSTEM_BACKUP=false` skips this step. The two backups don't depend on
   each other: when one of them fails, the other one is still saved, and
   the run counts as failed.
5. Logs out again, also when a step failed.
6. Deletes local backups older than `RETENTION_DAYS` (never the newest
   three of each kind, however old: if the console fails for weeks, the
   last good backups stay). When one of the two backups failed, only old
   files of the other kind are deleted; when nothing was saved, none are.
   Then it optionally posts a notification to `WEBHOOK_URL`.

Only one backup runs at a time: a run that starts while another one is
still going (the start-up run, a manual one) is skipped with a warning.
A run that takes longer than `RUN_TIMEOUT` (30 minutes by default) is
stopped, and when three runs in a row were skipped, a failed notification
goes to `WEBHOOK_URL`. Run a manual backup as root
(`docker exec ucg-config-backup ucg-backup`, without `-u`): the script
switches to `PUID:PGID` itself.

## Prerequisites on the UCG Ultra

Create a **dedicated local admin account** for the backups (not a
cloud/SSO account, and without two-factor authentication; both would
block this simple login flow):

UniFi OS UI → **Settings → Admins & Users → Invite Admin** → enable
*"Restrict to local access only"* (or the equivalent for your firmware),
give it the **Administrator** role with **full management** rights on the
Network application (required for `cmd/backup`) and on the console itself
(required for the system backup), and do **not** enable 2FA for this
account.

### Consoles without the Network application (UniFi NVR)

A UniFi NVR (UNVR, UNVR Pro) running Protect has no Network application,
so there is no `cmd/backup` to call and every run would fail. Set
`NETWORK_BACKUP=false`: the container then saves only the console's system
backup (`.unifi`), the same file as **Download Backup** under the console's
settings. It holds the settings of all applications on the console,
Protect included, but no recordings. The backup account needs full rights
on the console itself.

Consoles that run both Network and Protect (UDM-Pro, UDM-SE, UCG Max, ...)
need no change: their system backup already includes Protect.

## Supported architectures

Pulling `ghcr.io/tom-joad/ucg-config-backup:latest` retrieves the
correct image for your architecture.

| Architecture | Available | Tag |
| :----: | :----: | ---- |
| x86-64 | yes | latest / \<version\> |
| arm64 | yes | latest / \<version\> |

## Version tags

| Tag | Available | Description |
| :----: | :----: | --- |
| latest | yes | The latest release, or the latest manual build (see below) |
| \<version\> | yes | A specific release, e.g. `2.2.0`, or `2.2` for the latest patch of a minor |
| \<sha\> | yes | Immutable build of a specific commit |

Images are built from `v*` tags and, rarely, by a manual run of the build
workflow on `main`. A manual run also moves `latest` and publishes a `sha-…`
tag, so it can contain commits that aren't released yet. Images are signed with cosign (releases after 2.0.0 need a cosign 3.x client to
verify; 2.0.0 and older also verify with 2.x). To verify one:

```bash
cosign verify ghcr.io/tom-joad/ucg-config-backup:latest \
  --certificate-identity-regexp 'https://github.com/Tom-Joad/ucg-config-backup/' \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com
```

## Usage

### docker compose (recommended)

This repository ships a [`docker-compose.yml`](docker-compose.yml) and an
[`.env.example`](.env.example). Copy `.env.example` to `.env`, fill in the
console login (and the webhook URL, if you use one), uncomment and change
any optional setting, then run `docker compose up -d`. `.env` keeps the
password out of the compose file. Without a value, `PUID` and `PGID` are
`1000`, `UMASK` is `022` and `TZ` is `Etc/UTC`.

```yaml
services:
  ucg-config-backup:
    image: ghcr.io/tom-joad/ucg-config-backup:latest
    container_name: ucg-config-backup
    restart: unless-stopped
    env_file:
      - .env            # UCG_HOST, UCG_USERNAME, UCG_PASSWORD, WEBHOOK_URL, optional settings
    environment:
      PUID: ${PUID:-1000}
      PGID: ${PGID:-1000}
      UMASK: ${UMASK:-022}
      TZ: ${TZ:-Etc/UTC}
    volumes:
      - /path/to/backups:/backups
    security_opt:
      - no-new-privileges:true
```

### docker cli

```bash
docker run -d \
  --name=ucg-config-backup \
  -e UCG_HOST=<CONSOLE-IP> \
  -e UCG_USERNAME=backup-bot \
  -e UCG_PASSWORD=change-me \
  -e PUID=1000 \
  -e PGID=1000 \
  -e UMASK=022 \
  -e TZ=Europe/Berlin \
  -v /path/to/backups:/backups \
  --security-opt no-new-privileges \
  --restart unless-stopped \
  ghcr.io/tom-joad/ucg-config-backup:latest
```

### Unraid

Install it from **Community Applications** (search for
`ucg-config-backup`), or add the template by hand. Both ways, and how to
update an existing container, are in
[unraid/README-UNRAID.md](unraid/README-UNRAID.md).

This container has no web UI and exposes no ports. It writes `.unf` and
`.unifi` files to `/backups` and reports in the container log.

### Synology (Container Manager / Docker)

The image is hosted on GitHub Container Registry (`ghcr.io`), not Docker
Hub, so DSM's built-in registry search won't find it. You need to add the
registry first.

1. Open **Container Manager** (DSM 7.2+) or **Docker** (older DSM) →
   **Registry** → settings gear icon → **Add**, and add:
   * **Name**: anything, e.g. `ghcr`
   * **URL**: `https://ghcr.io`
2. Go to **Registry**, search for `tom-joad/ucg-config-backup`, and
   download the `latest` tag. If search doesn't surface it, use
   **Image** → **Add** → **Add From URL** with
   `ghcr.io/tom-joad/ucg-config-backup:latest` directly.
3. **Image** → select the downloaded image → **Run** to open the container
   wizard:
   * **Port Settings**: none needed, since this container exposes no ports.
   * **Volume**: map a shared folder (e.g. `docker/ucg-config-backup/backups`)
     to `/backups`.
   * **Environment**: add `UCG_HOST`, `UCG_USERNAME`, `UCG_PASSWORD`,
     `PUID`, `PGID` (the ID of your DSM user, see `id <user>` over SSH),
     `TZ`, and any optional variables below.
   * Enable **Enable auto-restart**.
4. Start the container, then confirm via **Container** → **Details** →
   **Log** that the first backup ran cleanly. Finished backup files appear
   in the shared folder you mapped to `/backups`.

You can also schedule DSM's own **Hyper Backup** or a **Task Scheduler**
job to copy that shared folder off the NAS, so the UniFi config ends up in
your existing 3-2-1 backup rotation.

## Parameters

Container images are configured using parameters passed at runtime (such
as those above). The usual linuxserver.io parameters apply:

| Parameter | Function |
| :----: | --- |
| `-e PUID=1000` | User ID the backup runs as, and the owner of the backup files |
| `-e PGID=1000` | Group ID of the same |
| `-e UMASK=022` | Umask of the backup files (`002` lets the group write; `027` or `077` hide them from other users, see [Security notes](#security-notes)) |
| `-e TZ=Europe/Berlin` | Timezone for the schedule and log timestamps |
| `-v /backups` | The downloaded backup files (`.unf` and `.unifi`) |

Don't use `--user` or `--init`; the image runs s6-overlay as PID 1 and
drops to `PUID:PGID` itself. `LSIO_NON_ROOT_USER` is not supported either:
the schedule goes into root's crontab, so the container refuses to start
with it set.

## Environment variables

| Variable | Required | Default | Description |
| --- | :----: | --- | --- |
| `UCG_HOST` | yes | – | IP address or host name of the UCG Ultra, optionally with `:port`; no `https://` and no path |
| `UCG_USERNAME` | yes | – | Local admin username (see [Prerequisites](#prerequisites-on-the-ucg-ultra)) |
| `UCG_PASSWORD` | yes | – | Password for that account |
| `UCG_NAME` | | – | Name of the console: its backups go to a folder of that name below `/backups` (letters, digits, `-` and `_`). Without it, they go to `/backups` itself. Mostly for [several consoles](#several-consoles) |
| `UCG_SITE` | | `default` | UniFi site name (letters, digits, `-` and `_` only; anything else stops the container) |
| `NETWORK_BACKUP` | | `true` | `true` or `false`: save the Network application's backup (`.unf`). Set `false` on a console without the Network application, e.g. a [UniFi NVR](#consoles-without-the-network-application-unifi-nvr) |
| `SYSTEM_BACKUP` | | `true` | `true` or `false`: also save the console's system backup (all applications and settings) next to the Network backup. `NETWORK_BACKUP` and `SYSTEM_BACKUP` can't both be `false` |
| `VERIFY_SSL` | | `false` | `true` or `false` (any case; anything else stops the container): verify the console's TLS certificate (UniFi OS ships a self-signed cert by default) |
| `REQUESTS_CA_BUNDLE` | | – | Path inside the container to a CA file to check the console's certificate against. Only counts with `VERIFY_SSL=true`; with `false` it is ignored. Mount the file into the container |
| `CURL_CA_BUNDLE` | | – | The same as `REQUESTS_CA_BUNDLE`, used when that one isn't set |
| `CRON_SCHEDULE` | | `0 3 * * *` | Cron expression for the backup run (five fields, each inside its range, separated by spaces or tabs; anything else stops the container with an `ERROR:` line) |
| `RETENTION_DAYS` | | `30` | Delete local backups older than N days (`0` = keep forever; anything but a whole number of 0 or more stops the container). The newest three backups of each kind are always kept |
| `UCG_CERT_SHA256` | | – | SHA-256 fingerprint of the console's TLS certificate (64 hex digits, colons optional, any case). When set, every connection must present exactly that certificate, whatever `VERIFY_SSL` says; a mismatch fails the run. See [Pinning the console's certificate](#pinning-the-consoles-certificate) |
| `LOG_LEVEL` | | `INFO` | `DEBUG`, `INFO`, `WARNING` or `ERROR` (any case; anything else stops the container). `DEBUG` adds the steps of a run (login, trigger, download). The `starting` line is always logged |
| `RUN_TIMEOUT` | | `1800` | Seconds one run may take before it is stopped as stuck (a whole number, 1 or more) |
| `LOCAL_BACKUP_DIR` | | `/backups` | Folder inside the container the backups are written to. Leave it alone and map the host folder to `/backups`; change it only if you must, then map your volume to the new path |
| `RUN_ON_START` | | `true` | `true` or `false`: run a backup immediately when the container starts |
| `NOTIFY_ON_SUCCESS` | | `false` | `true` or `false`: also send a webhook on success, not just on failure |
| `WEBHOOK_URL` | | – | URL to POST run notifications to (e.g. ntfy.sh, Healthchecks.io, Home Assistant). It must start with `http://` or `https://`; treat it as a secret, see [Webhook notifications](#webhook-notifications) |
| `WEBHOOK_FORMAT` | | `text` | `text` for a plain-text body, `json` for structured fields (Home Assistant); anything else stops the container |
| `UCG_HOST_2`, `UCG_USERNAME_2`, `UCG_PASSWORD_2`, ... | | – | A second console (`_3` a third one, and so on), with its own `UCG_NAME_2`, `UCG_SITE_2`, `NETWORK_BACKUP_2`, `SYSTEM_BACKUP_2`, `VERIFY_SSL_2` and `UCG_CERT_SHA256_2`. See [Several consoles](#several-consoles) |
| `PUID` / `PGID` | | `911` | User and group ID of the backup files, see [Parameters](#parameters) |
| `UMASK` | | `022` | Umask of the backup files, an octal number; anything else stops the container |
| `TZ` | | `UTC` | Timezone for the schedule and log timestamps |

## Several consoles

One container can back up more than one console. Console 1 uses the
settings above; every further console has the same per-console settings
with a number at the end:

```bash
  -e UCG_HOST_2=<NVR-IP> \
  -e UCG_USERNAME_2=backup-bot \
  -e UCG_PASSWORD_2=change-me \
  -e UCG_NAME_2=nvr \
  -e NETWORK_BACKUP_2=false \
```

* **Per console:** `UCG_HOST`, `UCG_USERNAME`, `UCG_PASSWORD`, `UCG_NAME`,
  `UCG_SITE`, `NETWORK_BACKUP`, `SYSTEM_BACKUP`, `VERIFY_SSL` and
  `UCG_CERT_SHA256`, ending in `_2`, `_3`, ... for the second, third, ...
  console. Nothing is taken over from console 1: a setting that differs
  from its default has to be set for each console that needs it.
* **Shared:** `CRON_SCHEDULE`, `RETENTION_DAYS`, `RUN_TIMEOUT` (it applies
  to each console on its own), `RUN_ON_START`, `LOG_LEVEL`, `WEBHOOK_URL`,
  `WEBHOOK_FORMAT` and `NOTIFY_ON_SUCCESS`.
* A console exists when its `UCG_HOST_N` is set. The numbers may have gaps
  (`_2` and `_5` is fine). A setting ending in `_N` without `UCG_HOST_N`,
  or one ending in `_1`, stops the container with an `ERROR:` line, so a
  console can't be left out unnoticed.
* **Folders:** console N writes to `/backups/<UCG_NAME_N>`, by default
  `/backups/console-N`. Console 1 keeps writing to `/backups` itself, as
  with a single console, unless `UCG_NAME` is set; the log and webhooks
  call it `console-1` then. Every console needs a name of its own: two
  consoles with the same name (in any case) stop the container. Retention
  works per folder.
* The consoles are backed up one after the other, each in a run of its own:
  a console that fails or hangs doesn't keep the others from being backed
  up. Each one has its own `starting` line (with a `console` field), its
  own webhook and its own `RUN_TIMEOUT`, so a whole run can take up to
  that many times `RUN_TIMEOUT`: leave room for it in `CRON_SCHEDULE`, or
  scheduled runs are skipped while the previous one still goes. A `run_summary` line at the end
  counts the failed ones; a manual run (`docker exec ucg-config-backup
  ucg-backup`) then exits with `1` if any console failed.
* Webhooks name the console: the JSON body has a `console` field, the text
  body reads `UCG backup FAILED [nvr]: ...`.

**Giving console 1 a name later:** with `UCG_NAME` set, console 1's new
backups go to `/backups/<UCG_NAME>`. The files it wrote to `/backups`
before stay where they are and are no longer deleted by `RETENTION_DAYS`.
Move them into the new folder by hand, or delete them when you no longer
need them.

## Webhook notifications

If `WEBHOOK_URL` is set, the container sends a POST after a failed run,
and with `NOTIFY_ON_SUCCESS=true` also after a successful one.
`WEBHOOK_FORMAT` picks the body:

* `text` (default): `UCG backup OK: <filenames>` or
  `UCG backup FAILED: <error>` as a plain-text body. Works with ntfy.sh and
  [Healthchecks.io](#healthchecksio).
* `json`: an `application/json` body with a fixed set of fields.
  Use this for Home Assistant: its webhook trigger only parses JSON and
  form bodies and silently drops a plain-text one.

```json
{
  "status": "ok",
  "message": "ucg-backup-20261020-030014.unf, ucg-system-backup-20261020-030015.unifi",
  "console": null,
  "filename": "ucg-backup-20261020-030014.unf",
  "size_bytes": 2410496,
  "duration_s": 12.4,
  "host": "192.168.1.1",
  "site": "default",
  "retention_days": 30,
  "backups_kept": 30,
  "system_filename": "ucg-system-backup-20261020-030015.unifi",
  "system_size_bytes": 2731008,
  "system_backups_kept": 30,
  "timestamp": "2026-10-20T03:00:26+02:00",
  "version": "2.2.0"
}
```

| Field | Description |
| --- | --- |
| `status` | Always `ok` or `failed` (lowercase); the value to trigger on |
| `message` | Human-readable part: the filenames on success, the error on failure |
| `console` | The console's name with [several consoles](#several-consoles): `UCG_NAME(_N)`, else `console-N`. `null` for a single console without `UCG_NAME` |
| `filename` | Name of the saved Network backup (`.unf`); `null` with `NETWORK_BACKUP=false` |
| `size_bytes` | Size of that file. Use it to catch empty or suspiciously small backups that still report `ok`; `null` with `NETWORK_BACKUP=false`, watch `system_size_bytes` then |
| `duration_s` | Run duration in seconds |
| `host`, `site` | `UCG_HOST` and `UCG_SITE` of the run (`UCG_HOST_N` and `UCG_SITE_N` for console N) |
| `retention_days` | Effective `RETENTION_DAYS` |
| `backups_kept` | Number of `ucg-backup-*.unf` files in the console's folder after retention |
| `system_filename` | Name of the saved system backup (`.unifi`); `null` with `SYSTEM_BACKUP=false` |
| `system_size_bytes` | Size of that file |
| `system_backups_kept` | Number of `ucg-system-backup-*` files in the console's folder after retention |
| `timestamp` | ISO 8601 with the offset of `TZ` |
| `version` | Container version |

Every key is always present; values that aren't known (e.g. `filename`
when the login failed) are `null`. When only one of the two backups failed,
`status` is `failed` and the fields of the saved one are filled in.

A failing webhook never fails the backup run: connection errors and
`5xx` answers are retried twice (after 2 s and 5 s), then the run carries
on. `WEBHOOK_URL` must be the final address: a redirect with `301`, `302` or
`303` (often from `http://` to `https://`) drops the message, which is
logged as `webhook_rejected`. Logs only ever show the scheme and host of `WEBHOOK_URL`, since its
path usually is the secret (HA webhook id, ntfy topic, Healthchecks UUID).

### Healthchecks.io

Set `WEBHOOK_URL` to the ping URL of the check
(`https://hc-ping.com/<uuid>` or `https://hc-ping.com/<ping-key>/<slug>`),
and `NOTIFY_ON_SUCCESS=true`: the check needs a ping after every good run to
stay up. A failed run is sent to the same address with `/fail` at the end,
because Healthchecks.io counts every other request as a success. The error
is in the body of the ping.

This only works for the hosted service at `hc-ping.com`. A self-hosted
Healthchecks gets the same address for both, so it counts a failed run as a
success. Leave `NOTIFY_ON_SUCCESS` at `false` there and end `WEBHOOK_URL` in
`/fail`: the check then goes down after a failed run, and stays down until
it gets a ping at its normal address.

With [several consoles](#several-consoles), all of them ping the same check,
and the last one decides its state.

### Home Assistant

Set `WEBHOOK_FORMAT=json` and point `WEBHOOK_URL` at a webhook trigger,
e.g. `http://homeassistant.local:8123/api/webhook/ucg-backup-change-me`.
This automation pushes a notification whenever a run fails:

```yaml
automation:
  - alias: "UCG backup failed"
    triggers:
      - trigger: webhook
        webhook_id: ucg-backup-change-me
        allowed_methods: [POST]
        local_only: true
    conditions:
      - condition: template
        value_template: "{{ trigger.json.status == 'failed' }}"
    actions:
      - action: notify.notify
        data:
          title: "UCG backup failed"
          message: "{{ trigger.json.message }}"
```

With `NOTIFY_ON_SUCCESS=true` every run reports in, so Home Assistant can
also track `trigger.json.timestamp` as a heartbeat and warn on an unusual
`size_bytes`. Pick a long random webhook id: anyone who knows it can
trigger the automation.

## Volumes / paths

| Path | Contents |
| --- | --- |
| `/backups` | Downloaded backup files, named `ucg-backup-<timestamp>.unf` (Network application) and `ucg-system-backup-<timestamp>.unifi` (whole console), owned by `PUID:PGID` |

With [several consoles](#several-consoles) (or `UCG_NAME` set), each named
console has a folder of its own:

```
/backups/
  ucg-backup-<timestamp>.unf             console 1 without UCG_NAME
  ucg-system-backup-<timestamp>.unifi
  nvr/                                   console 2 with UCG_NAME_2=nvr
    ucg-system-backup-<timestamp>.unifi
  console-3/                             console 3 without UCG_NAME_3
    ...
```

`/backups` is the only volume; the container keeps no other state. Its
crontab is rebuilt from `CRON_SCHEDULE` at every start. If the host folder
for `/backups` doesn't exist yet or belongs to root, the container hands
it to `PUID:PGID` at start (not recursively), and does the same with the
consoles' own folders; a folder that already belongs to someone else is left
alone.

## Upgrading

* **From 2.2.x:** every run now also saves the console's system backup,
  so `/backups` holds two files per run. If the log shows
  `System backup download rejected`, give the backup account full rights
  on the console, or set `SYSTEM_BACKUP=false` to keep the old behaviour.
  The webhook's JSON body has three new fields; the existing ones are
  unchanged.
* **From 2.1.x:** the `/config` volume is no longer used. Remove the
  mapping (Unraid: the *Config Directory* path) and delete the folder on
  the host when you like; leaving it mapped does no harm.
* **From 1.x:** see the 2.0.0 entry in the [changelog](CHANGELOG.md): set
  `PUID`/`PGID` (and `UMASK`), and hand existing root-owned backups over
  once, e.g. `chown -R 99:100 /mnt/user/appdata/ucg-config-backup/backups`.

## Security notes

* Credentials are passed as environment variables. As in every
  linuxserver.io image, s6-overlay keeps a copy of the container
  environment in `/run/s6/container_environment` inside the container, so
  the password does sit in the container's file system (on the Docker
  host's disk) while the container exists. It is never built into the
  image, never written to `/backups`, and never logged. Anyone with root
  on the Docker host or `docker exec` access can read it, as they could
  with `docker inspect` anyway.
* The backup runs as the unprivileged `abc` user (`PUID:PGID`), not as
  root. Only the cron daemon itself and the start-up scripts run as root.
* `VERIFY_SSL=false` is the default because UniFi OS consoles ship a
  self-signed certificate. The login then goes over TLS without checking
  who answers, so someone in your LAN who can intercept the traffic could
  capture the password. If you've installed a trusted certificate on the
  console, set `VERIFY_SSL=true`.
* `UCG_CERT_SHA256` pins the console's certificate and closes that gap,
  see [Pinning the console's certificate](#pinning-the-consoles-certificate).
  The pin replaces the certificate-authority and host-name checks: a
  certificate renewed on the console needs the new fingerprint here.
* The console is always reached directly: `HTTPS_PROXY`, `HTTP_PROXY` and
  `ALL_PROXY` only apply to the webhook. `REQUESTS_CA_BUNDLE` or
  `CURL_CA_BUNDLE` (a CA file to check the console's certificate against)
  only counts with `VERIFY_SSL=true`.
* Use a dedicated local admin account scoped to what backups need. Don't
  reuse your primary login.
* The backup files hold the console's whole configuration. With the
  default `UMASK=022` every user on the Docker host can read them. Set
  `UMASK=027` (owner and group) or `UMASK=077` (owner only) to close that,
  and keep `/backups` readable only by the users who need it. A backup
  that was written before can be tightened with `chmod`.

## Troubleshooting

* **`Login rejected (401)`**: wrong username/password, or the account is
  a cloud/SSO account rather than a local one.
* **`No CSRF token received after login`**: usually means 2FA is enabled
  on the account; this flow doesn't support 2FA. Use a dedicated account
  without it.
* **`403` on the `cmd/backup` call (login succeeded)**: most often
  insufficient permissions: the account needs **full Administrator / Full
  Management** rights on the Network application, not "Limited Admin" or
  "View Only". Raise its role under **Admins & Users**. Less commonly it's
  a rotating CSRF token between login and the backup call. The script
  automatically adopts an `x-updated-csrf-token` from UniFi OS if present, and
  a `403` is retried once after a fresh login before the run fails.
* **`System backup download rejected (401/403/404)`**: the console
  didn't hand out its system backup. `401`/`403`: the account lacks rights
  on the console itself (see [Prerequisites](#prerequisites-on-the-ucg-ultra)).
  `404`: this UniFi OS version doesn't have the download. The Network
  backup of the run is saved either way (with `NETWORK_BACKUP=false` the
  run saved nothing); `SYSTEM_BACKUP=false` turns the system backup off.
* **`Backup command not found (404)`**: the console has no Network
  application (a UniFi NVR), or `UCG_SITE` is wrong. On an NVR set `NETWORK_BACKUP=false`, see
  [Consoles without the Network application](#consoles-without-the-network-application-unifi-nvr).
* **`Unexpected backup response, no download URL`**: the API response
  shape can differ slightly between firmware versions; check the log
  (`docker logs ucg-config-backup`) and verify `UCG_SITE` (the site name
  is `default` unless you renamed it). The console's answer itself is not
  logged.
* **`Download is only N bytes` / `Download is plain text`**: the console
  answered with an error text instead of a backup. It is not kept and
  doesn't count towards the retention. Check the account's rights and run
  it again.
* **`The run took longer than RUN_TIMEOUT`**: the console or the network
  stalled. The run was stopped, the next scheduled one starts normally.
* **`Download returned text/html instead of a backup file`**: the console
  answered the download with a web page, usually because the session
  ended or the firmware changed the download path. Run it again; if it
  stays, open an issue with the log lines.
* **`run_skipped` (`a backup is already running`)**: a scheduled or manual
  run started while another one was still going. Nothing to do.
* **`The console's certificate does not match UCG_CERT_SHA256`**: the
  console presents another certificate than the pinned one. If you renewed
  or replaced it, copy the new fingerprint from the message (or the
  `console_certificate` log line) into `UCG_CERT_SHA256`; if you did not,
  someone else may be answering at that address.

## Pinning the console's certificate

UniFi OS consoles ship a self-signed certificate, so `VERIFY_SSL=true` only
works once you have installed a trusted one. Instead, you can pin the
console's own certificate: set `UCG_CERT_SHA256` to its SHA-256
fingerprint, and the run fails unless the console presents exactly that
certificate. It works independently of `VERIFY_SSL` (a self-signed
console with a pin is the intended use), and the login only goes out after
the check.

Get the fingerprint from the log: every run logs a `console_certificate`
line with the `sha256` the console presents (check it is really your
console, for example in the browser's certificate details, before you pin
it), or ask `openssl`:

```bash
openssl s_client -connect 192.168.1.1:443 </dev/null 2>/dev/null \
  | openssl x509 -noout -fingerprint -sha256
```

Colons and case don't matter: `AB:CD:...` and `abcd...` are the same. A
value that is not 64 hex digits stops the container at start with an
`ERROR:` line. The pin has to be updated when the console's certificate is
renewed or replaced.

## Logging

Everything goes to the container log (`docker logs ucg-config-backup`),
one JSON object per line, as in the other containers of this family:

```json
{"ts":"2026-11-13T03:00:00.123+01:00","level":"INFO","event":"backup_saved","file":"ucg-backup-20261113-030000.unf","size_bytes":123456}
```

`ts` is local time (the container's `TZ`) with milliseconds and offset
(`Z` for UTC), `event` a short stable name, the other keys depend on the
event. The first line of every run is `starting` with the version and the
settings in use (never the password; the webhook URL only as `set` or
`off`). Failures are `level` `ERROR` with the reason in `error`: `run_failed`
for a failed run, `config_invalid` for a wrong setting. With
[several consoles](#several-consoles), each console's run starts with its
own `starting` line, which names it in `console`, and a `run_summary` line
ends the whole run (`consoles`, `failed`, and `failed_consoles` when one
failed). `LOG_LEVEL` filters.
The container's start-up (settings check, schedule, the base image's
banner) is plain text before the first run; the container's own lines
there start with a `[YYYY-MM-DD HH:MM:SS]` time stamp.

## Support info

* Shell access while the container is running:
  `docker exec -it ucg-config-backup /bin/bash`
* Follow the logs in realtime: `docker logs -f ucg-config-backup`
* Trigger an on-demand backup without waiting for the schedule:
  `docker exec ucg-config-backup ucg-backup`
* The version: `docker exec ucg-config-backup cat /build_version`

## Building locally and running the tests

```bash
git clone https://github.com/Tom-Joad/ucg-config-backup.git
cd ucg-config-backup
docker build --pull -t ucg-config-backup:test .

# Unit tests (Python 3.14, like the image)
pip install -r requirements-dev.txt
pytest -q

# Smoke test of the built image (needs Docker, no console)
tests/smoke.sh ucg-config-backup:test
```

## Changelog, security and license

* [CHANGELOG.md](CHANGELOG.md): what changed in each release
* [SECURITY.md](SECURITY.md): how to report a vulnerability, and how to
  verify an image
* [MIT](LICENSE)
