# Changelog

All notable changes to this project are listed here. Versions follow
[semantic versioning](https://semver.org/). A change that needs action when
upgrading (a renamed or removed setting, a different folder layout, a changed
webhook payload) only comes with a new major version.

## [2.7.3] - 2027-01-02

### Security
- Security updates of the distribution packages, picked up by rebuilding the image:
  - `sqlite-libs` 3.54.1-r2 (CVE-2026-154739, CVE-2026-154740)

## [2.7.2] - 2026-12-30

### Changed
- Updated distribution packages, picked up by rebuilding the image:
  - `musl` 1.2.6-r9

## [2.7.1] - 2026-12-28

### Changed
- Updated dependencies:
  - urllib3 from 2.8.0 to 2.8.1
  - linuxserver/baseimage-alpine from `75fb495` to `3f24289`

## [2.7.0] - 2026-12-22

### Security
- The console is reached directly, whatever `HTTPS_PROXY` or `ALL_PROXY` say.
  With a proxy set, the login went through it without the check of
  `UCG_CERT_SHA256`, so the console's password could have reached another
  host. Webhooks still use the proxy.
- A `UMASK` that isn't an octal number stops the container at start. It was
  ignored, and the backups were readable for every user of the host.

### Fixed
- A failed run turns a Healthchecks.io check (`hc-ping.com`) red: it is sent
  to the check's `/fail` address. Before, it counted as a success. Other
  receivers get the same requests as before.
- A webhook message lost to a `301`, `302` or `303` redirect is logged as
  `webhook_rejected`.
- A console's own folder below `/backups` that belongs to root is handed to
  `PUID:PGID` at start.
- A blank `RETENTION_DAYS` means the default of 30 days instead of failing
  every backup.
- `RUN_TIMEOUT` with blanks around it or a leading zero no longer ends a run
  too early and without a message.
- `VERIFY_SSL=false` works with `REQUESTS_CA_BUNDLE` or `CURL_CA_BUNDLE` set.

### Changed
- The Network backup and the system backup no longer depend on each other.
  When one fails, the other is still saved; the run still counts as failed,
  and the webhook's JSON body carries the fields of the saved file.
- `RETENTION_DAYS` applies to the kind of backup that was saved, even if the
  other one failed. Old files of the kind that failed are kept, and so are the
  newest three of each kind.

## [2.6.15] - 2026-12-21

### Changed
- Updated dependencies:
  - idna from 3.21 to 3.22
  - linuxserver/baseimage-alpine from `9cf9f19` to `75fb495`

## [2.6.14] - 2026-12-18

### Security
- Security updates of the distribution packages, picked up by rebuilding the image:
  - `busybox-binsh` 1.38.0-r12 (CVE-2026-124747)
  - `busybox` 1.38.0-r13 (CVE-2025-60876, CVE-2026-124747, CVE-2026-38755)
  - `ssl_client` 1.38.0-r12 (CVE-2026-124747)

## [2.6.13] - 2026-12-17

### Security
- Security updates of the distribution packages, picked up by rebuilding the image:
  - `busybox` 1.38.0-r10 (CVE-2026-38753)
  - `sqlite-libs` 3.54.1-r1 (CVE-2026-119586)

## [2.6.12] - 2026-12-16

### Security
- Security updates of the distribution packages, picked up by rebuilding the image:
  - `libcurl` 8.24.0-r0 (CVE-2026-111480, CVE-2026-111481, CVE-2026-111484, CVE-2026-111878, CVE-2026-111950, CVE-2026-111951, CVE-2026-111952, CVE-2026-111954, CVE-2026-124333, CVE-2026-124334, CVE-2026-125700, CVE-2026-125701)

## [2.6.11] - 2026-12-15

### Changed
- Updated dependencies:
  - linuxserver/baseimage-alpine from `76d4271` to `9cf9f19` in the docker group across 1 directory

## [2.6.10] - 2026-12-13

### Changed
- Updated dependencies:
  - idna from 3.20 to 3.21
- The services are defined in `/etc/s6-overlay/user-bundles.d`, where the
  linuxserver.io base image on Alpine 3.25 reads them. In the old place
  (`s6-rc.d/user`) the base image skips its own list, so cron would not
  start and scheduled backups would stop.
- Updated dependencies:
  - linuxserver/baseimage-alpine 3.25 to its build of 2026-12-05, which
    reads the services from `user-bundles.d`

## [2.6.9] - 2026-12-12

### Changed
- Updated dependencies:
  - linuxserver/baseimage-alpine from 3.24 to 3.25

## [2.6.8] - 2026-12-10

### Fixed
- The console (`UCG_HOST` as a name) and the webhook are reachable by local
  names whose DNS server answers NXDOMAIN for the IPv6 address, as a
  Cloudflare Gateway override with only an IPv4 address does. The image's C
  library (musl) failed the whole lookup with `Name does not resolve`; the
  backup now retries it for IPv4 and IPv6 alone.

## [2.6.7] - 2026-12-10

### Security
- Security updates of the distribution packages, picked up by rebuilding the image:
  - `pyc` 3.14.11-r0 (CVE-2026-115791)
  - `python3-pyc` 3.14.11-r0 (CVE-2026-115791)
  - `python3-pycache-pyc0` 3.14.11-r0 (CVE-2026-115791)
  - `python3` 3.14.11-r0 (CVE-2026-115791)

## [2.6.6] - 2026-12-09

### Security
- Security updates of the distribution packages, picked up by rebuilding the image:
  - `sqlite-libs` 3.54.1-r0 (CVE-2026-119373, CVE-2026-119374, CVE-2026-119379)

## [2.6.5] - 2026-12-06

### Docs
- Plainer wording in the README.

## [2.6.4] - 2026-12-04

### Changed
- pip no longer checks for its own updates during the build.
- Dependabot waits 7 days after a release before it proposes it and opens
  one grouped pull request per ecosystem.
- The Trivy scan runs in a job of its own with read-only access and a pinned
  Trivy version; a manual run on `main` publishes `sha-<commit>` and no
  longer `latest`, which comes with release tags only.
- `.env.example` lists `LOCAL_BACKUP_DIR`.

## [2.6.3] - 2026-12-03

### Changed
- Every line the container writes at start-up (wrong settings, schedule,
  consoles, the initial backup) carries a `[YYYY-MM-DD HH:MM:SS]` time stamp
  like the first one.

## [2.6.2] - 2026-12-01

### Security
- Security updates of the distribution packages, picked up by rebuilding the image:
  - `busybox` 1.37.0-r32 (CVE-2026-140044)
  - `libcrypto3` 3.5.9-r2 (CVE-2026-124709)
  - `libssl3` 3.5.10-r0 (CVE-2026-107494, CVE-2026-120666, CVE-2026-121482, CVE-2026-84785, CVE-2026-84786)
  - `libssl3` 3.5.9-r2 (CVE-2026-124709)

## [2.6.1] - 2026-11-30

### Changed
- Updated dependencies:
  - linuxserver/baseimage-alpine from `9c6e385` to `9422d2b`

## [2.6.0] - 2026-11-28

### Added
- One container can back up several consoles, for example a gateway and a
  UniFi NVR. A second console is set with `UCG_HOST_2`, `UCG_USERNAME_2`,
  `UCG_PASSWORD_2` and, if needed, `UCG_NAME_2`, `UCG_SITE_2`,
  `NETWORK_BACKUP_2`, `SYSTEM_BACKUP_2`, `VERIFY_SSL_2` and
  `UCG_CERT_SHA256_2`; a third one with `_3`, and so on. Nothing is taken
  over from the first console. The schedule, retention, run timeout, log
  level and webhook settings are shared. The consoles are backed up one
  after the other, each with its own log lines, webhook and `RUN_TIMEOUT`,
  so one that fails doesn't stop the others. See "Several consoles" in the
  README.
- `UCG_NAME`: the console's name. Console N's backups go to
  `/backups/<UCG_NAME_N>` (default `console-N`). The first console keeps
  writing to `/backups` itself unless `UCG_NAME` is set; its older files in
  `/backups` are then no longer removed by `RETENTION_DAYS`.
- The webhook's JSON body has a new `console` field, `null` for a single
  console without `UCG_NAME`. With several consoles the text body names
  the console (`UCG backup FAILED [nvr]: ...`). With one console the log
  and the text body are unchanged.
- The Unraid template has fields for a second console (`UCG_HOST_2`,
  `UCG_USERNAME_2`, `UCG_PASSWORD_2`, `UCG_NAME_2`, `NETWORK_BACKUP_2`),
  empty by default. Existing containers add them with **Add another Path,
  Port, Variable, Label or Device** if needed.

### Changed
- Updated dependencies:
  - charset-normalizer from 3.5.2 to 3.5.3
  - certifi from 2026.10.23 to 2026.11.20

## [2.5.0] - 2026-11-26

### Added
- `NETWORK_BACKUP` (`true` by default): `false` skips the Network
  application's backup and saves only the console's system backup. This is
  for consoles without the Network application, such as a UniFi NVR
  running Protect, where every run failed so far. Setting both
  `NETWORK_BACKUP` and `SYSTEM_BACKUP` to `false` stops the container.
  Unraid: add the variable with **Add another Path, Port, Variable, Label
  or Device** if you need it.
- A `404` from the Network backup command now says that the console may not
  run the Network application, or that `UCG_SITE` is wrong, instead of a
  bare HTTP error.

## [2.4.3] - 2026-11-24

### Security
- Security updates of the distribution packages, picked up by rebuilding the image:
  - `python3` 3.14.10-r2

## [2.4.2] - 2026-11-22

### Fixed
- When Docker created the backup folder itself (a missing host path, a fresh
  volume), the folder was handed to `PUID` but kept mode `755`. The backups
  were group-writable with `UMASK=002`, yet the group could not delete or move
  them, for example over SMB. The folder now gets the mode `UMASK` asks for
  (`775` with `UMASK=002`, `700` with `UMASK=077`). This only affects folders
  created from now on: for an existing one run `chmod 775 <folder>` or use
  Unraid's New Permissions.

### Changed
- Updated dependencies:
  - linuxserver/baseimage-alpine from `7315b19` to `9c6e385`

## [2.4.1] - 2026-11-19

### Security
- Security updates of the distribution packages, picked up by rebuilding the image:
  - `libssl3` 3.5.9-r1 (CVE-2026-107496, CVE-2026-88822, CVE-2026-88823, CVE-2026-95691, CVE-2026-95692)

## [2.4.0] - 2026-11-13

### Upgrading
- The container log is JSON now, one object per line (`ts`, `level`,
  `event`, more fields), like the other containers. If something parses the
  old `[2026-...] message` lines, or you watch for `ERROR:` in the log,
  adapt it: errors are lines with `"level":"ERROR"`. The webhook is
  unchanged. The base image's start-up output and the settings check at
  container start stay plain text.

### Added
- `UCG_CERT_SHA256`: pin the console's TLS certificate by its SHA-256
  fingerprint. With it set, a connection to any other certificate fails the
  run before the login, naming the expected and the actual fingerprint, and
  it works independently of `VERIFY_SSL`. Every run logs the fingerprint the
  console presents (`console_certificate`), so it can be copied.
- `LOG_LEVEL` (`INFO` by default; `DEBUG` adds the steps of a run).
- `RUN_TIMEOUT` (`1800` seconds by default): the longest one run may take.

### Changed
- Logging is JSON lines with `starting` as the first line of every run,
  like the other Python apps of this family. A wrong setting is logged as
  `config_invalid`, a failed run as `run_failed`, a certificate that does
  not match the pin as `certificate_mismatch`.
- The base image digest is the current `baseimage-alpine:3.24`.

### Fixed
- A download that is not a backup is no longer kept as one. An error text
  the console sent with status 200 (plain text, or no content type) used to
  be saved as a 20-byte "backup" and the run reported success. Downloads
  under 1 KiB, readable text and transfers cut short now fail the run.
- Retention never removes the newest three backups of each kind any more,
  however old they are, so weeks of failed runs can't delete the last good
  ones. Files under 1 KiB left by earlier versions don't count as backups.
- A run that hangs (a stuck download) no longer blocks all later runs
  without a word: a run is stopped after `RUN_TIMEOUT` seconds (30 minutes
  by default), and the third skipped run in a row sends a failed
  notification.
- `docker exec -u abc … ucg-backup` said "already running" and exited 0
  because it couldn't open the lock. It now says to run it as root and
  exits 1.
- The download address from the console must be a path on the console
  itself; `null`, a full URL, `..` or blanks are refused.
- Blanks around `UCG_HOST`, `UCG_SITE` and `WEBHOOK_URL` are trimmed, as the
  start-up check already did. A value that passed the check no longer fails
  every run.
- `UCG_SITE` may only have letters, digits, `-` and `_`; anything else stops
  the container (it went unchecked into a URL path).
- The console's answer is no longer quoted in the log and the webhook when
  it has no download URL.
- The first session is closed before the login that retries a rejected
  backup command (403).
- The backup file is flushed to disk before it is renamed into place.
- The first line of the log is `starting` with the version and the settings
  in use (never the password or the webhook URL), also when a setting is
  wrong; before, settings errors came first and the line had no settings.

### Docs
- The README says how to keep backups from other users (`UMASK=027` or
  `077`), documents `LOCAL_BACKUP_DIR` and the keep-the-newest-three rule.

## [2.3.0] - 2026-11-12

### Upgrading
- Every run now saves two files. If the log shows `System backup download
  rejected`, give the backup account full rights on the console itself, or
  set `SYSTEM_BACKUP=false` to keep the old behaviour. Unraid: add the
  variable by hand, an installed container's template isn't updated.

### Added
- The console's system backup ("Backup for All Applications and Settings" in
  the UniFi OS settings) is saved next to the Network backup, as
  `ucg-system-backup-<timestamp>.unifi`. Until now only the Network
  application's `.unf` file was saved, which is not the whole console.
  `RETENTION_DAYS` covers both kinds of file.
- `SYSTEM_BACKUP` (`true` by default): `false` saves the Network backup only.
- The webhook's JSON body has `system_filename`, `system_size_bytes` and
  `system_backups_kept`; on success `message` names both files.

## [2.2.8] - 2026-11-10

### Changed
- `docker-compose.yml` no longer sets Unraid's IDs and a Berlin time zone:
  `PUID`, `PGID`, `UMASK` and `TZ` default to `1000`, `1000`, `022` and
  `Etc/UTC` and can be set in `.env`. The optional settings moved from the
  compose file into `.env.example`. If you use the compose file and relied on
  the old values, add `PUID=99`, `PGID=100`, `UMASK=002` and `TZ=Europe/Berlin`
  to your `.env`.
- The Python dependencies of `requests` are pinned in `requirements.txt`, so
  every build of a release installs the same versions.

### Docs
- The README says that images are built from version tags and, rarely, by a
  manual run that also moves `latest`.
- The bug report form asks for the `starting` line at the top of the log.
### Fixed
- A problem while cleaning up old backups (a file removed in between, a share
  that refuses the delete) is now a `WARNING:` in the log. Before, it marked a
  backup that had been saved as failed and sent a failure webhook. The success
  webhook names the warnings.
- An answer to the backup command that isn't what the script expects (an HTML
  page from a proxy, a changed firmware answer) now gives the clear
  `Unexpected backup response, no download URL: ...` error with a hint to check
  `UCG_SITE`, instead of a raw JSON or key error.
- A `403` from the backup command is retried once after logging in again
  (fresh session and CSRF token) before the run fails.
- `CRON_SCHEDULE` is checked field by field: a value out of range (`61 25 * * *`),
  letters (`a b c d e`) or a line break stops the container with an `ERROR:`
  line. Before, crond never ran such a job and the container looked healthy.
- The start-up check now also covers `VERIFY_SSL`, `NOTIFY_ON_SUCCESS`,
  `RUN_ON_START` (`true` or `false` in any case; `yes` or `1` used to mean
  `false` without a word), `RETENTION_DAYS`, `WEBHOOK_FORMAT`, `WEBHOOK_URL`
  (must start with `http://` or `https://`) and `UCG_HOST` (a host name or IP
  address with an optional `:port`, no `https://` and no path). A bad value
  stops the container with an `ERROR:` line naming the setting. `docker exec`
  runs read the booleans the same way.
- A crontab that can't be installed now stops the container instead of
  starting it without a backup job.
- The `ucg-backup` wrapper gives the backup a `HOME` it can read, and runs
  Python directly when it isn't root. The container refuses to start with
  `LSIO_NON_ROOT_USER`, which never worked.
- A `WEBHOOK_URL` that can never work (no `http://`) is reported once, not
  retried for seven seconds.

## [2.2.7] - 2026-11-07

### Changed
- The base image moves to digest `d07ad0e` (Alpine 3.24.4, `apk-tools` 3.0.9,
  `tzdata` 2026f).

## [2.2.6] - 2026-11-03

### Security
- Security updates of the distribution packages, picked up by rebuilding the image:
  - `libexpat` 2.10.0-r0 (CVE-2026-117610, CVE-2026-118370)

## [2.2.5] - 2026-10-28

### Security
- Security updates of the distribution packages, picked up by rebuilding the image:
  - `python3` 3.14.10-r1

## [2.2.4] - 2026-10-27

### Security
- Security updates of the distribution packages, picked up by rebuilding the image:
  - `python3` 3.14.10-r0 (CVE-2026-114583, CVE-2026-115557, CVE-2026-12345)

## [2.2.3] - 2026-10-26

### Security
- Security updates of the distribution packages, picked up by rebuilding the image:
  - `curl` 8.23.0-r0 (CVE-2026-92392)
  - `libcurl` 8.23.0-r0 (CVE-2026-92392)

## [2.2.2] - 2026-10-24

### Changed
- Updated dependencies:
  - linuxserver/baseimage-alpine from `b661ece` to `7a59ee7`

## [2.2.1] - 2026-10-22

### Changed
- The build upgrades the Alpine packages before installing anything, so
  every image has the current fixes, not only those of the pinned base
  image. Before, packages the base image ships (such as musl, brotli,
  c-ares and ca-certificates) stayed at its state until the next base
  image update.

### Security
- Security updates of the distribution packages, picked up by rebuilding the image:
  - `musl` 1.2.6-r3 (CVE-2026-107891)

## [2.2.0] - 2026-10-20

### Changed
- The `/config` volume is gone: the container keeps no state, and its
  crontab is rebuilt from `CRON_SCHEDULE` at every start. An existing
  `/config` mapping does no harm; remove it (Unraid: *Config Directory*)
  and delete the folder when you like.
- `docker-compose.yml` reads the console login and the webhook URL from a
  `.env` file (see `.env.example`) instead of holding them inline.

### Fixed
- A download that is a web page or an error message instead of a backup
  fails the run, instead of being saved as a `.unf` and reported as `ok`.
- The run logs out of the console also when a step failed, so no session
  stays open.
- A negative `RETENTION_DAYS` fails the run with an `ERROR:`, like any other
  invalid value; it used to be treated as "keep everything".
- A `.partial` file left by a run that was killed half-way is removed after
  an hour.
- The retention log line also names the space freed.

### Docs
- The security notes no longer claim the password never reaches a file:
  s6-overlay keeps the container environment in
  `/run/s6/container_environment`, as in every linuxserver.io image.
- New `unraid/README-UNRAID.md` (Community Applications, manual template,
  updating); the README has an upgrade section, the test commands and
  links to the changelog and security policy.

## [2.1.4] - 2026-10-19

### Fixed
- A backup is written under a hidden name and renamed when complete, so a
  run that dies half-way leaves no partial `.unf` that the retention counts.
- Only one backup runs at a time: a scheduled run that starts while another
  one is still going (the start-up run, a manual `docker exec`) is skipped
  with a warning.
- The base image's own maintenance jobs stay in root's crontab; the backup
  is added to them instead of replacing them.
- A `CRON_SCHEDULE` that isn't five fields, or a missing `UCG_HOST`,
  `UCG_USERNAME` or `UCG_PASSWORD`, stops the container with an `ERROR:`
  line.

### Changed
- Every run logs the version first.
- New base image digest (`linuxserver/baseimage-alpine:3.24`).

## [2.1.3] - 2026-10-12

### Changed
- The image is built on the current `baseimage-alpine` 3.24 release, with
  the latest Alpine package updates.

## [2.1.2] - 2026-10-04

### Changed
- The container log starts with a TomJoad Images banner instead of the
  base image's "custom build" one.

## [2.1.1] - 2026-10-03

### Fixed
- **The container showed as unhealthy.** The health check looked for a
  process named `crond`, but the base image runs cron as `busybox crond`.
  It now checks the command line, so a running scheduler counts as healthy.

### Changed
- The Unraid template moved to `unraid/ucg-config-backup.xml`, is in English
  and carries its `TemplateURL`, so Unraid picks up template changes.
  `PUID` and `PGID` are shown by default, and Extra Parameters set
  `--security-opt no-new-privileges`.
- `docker-compose.yml` sets `no-new-privileges` and rotates the container
  log (10 MB, 3 files).

### Added
- CI builds the image and runs a smoke test on every push and pull request
  (settings check, cron, health check, ownership, start-up run, password
  never in a file), plus shellcheck and a template check.

## [2.1.0] - 2026-10-03

### Changed
- Images are signed with cosign 3 (new signature format). Verifying them needs
  a cosign 3.x client; `2.0.0` and older still verify with cosign 2 and 3.
- Updated the linuxserver.io base image to Alpine 3.24 (Python 3.14) and the
  Docker and cosign GitHub Actions used to build and sign the image.

## [2.0.0] - 2026-10-03

### Changed
- **Rebuilt on the linuxserver.io Alpine base image** (s6-overlay). The
  backup no longer runs as root: it runs as `PUID:PGID`, so `.unf` files can
  be edited and deleted over SMB (Unraid: `PUID=99`, `PGID=100`,
  `UMASK=002`, now preset in the template).
- The schedule comes from a crontab in the new **`/config`** volume, written
  at every start from `CRON_SCHEDULE`. Settings are read via `with-contenv`
  instead of `/proc/1/environ`.
- Images are built from `v*` tags only, no longer from every push to `main`;
  the `latest` tag follows the newest release.
- Shell access is `docker exec -it ucg-config-backup /bin/bash`; an on-demand
  backup is `docker exec ucg-config-backup /usr/local/bin/ucg-backup`.

### Added
- `PUID`, `PGID`, `UMASK`; `--version` flag; tests; `pip-audit`, `gitleaks`
  and Trivy in CI; `SECURITY.md`, issue templates, `LICENSE` (MIT).

### Upgrading
1. Add a `/config` volume (Unraid: the template's new *Config Directory*).
2. Set `PUID`/`PGID` (and `UMASK`). Existing backups stay owned by root; fix
   them once, e.g. `chown -R 99:100 /mnt/user/appdata/ucg-config-backup/backups`.
3. Don't use `--user` or `--init`.

## [1.1.0] - 2026-09-11

### Added
- `WEBHOOK_FORMAT=json` for structured notifications (Home Assistant),
  webhook retries; the webhook URL is no longer logged and configuration
  errors are reported via the webhook too.

## [1.0.0] - 2026-07-19

Initial release: local-API backup flow, cron scheduling, retention, webhook
notifications, multi-arch image, Unraid and Synology documentation.

[2.7.3]: https://github.com/Tom-Joad/ucg-config-backup/compare/v2.7.2...v2.7.3
[2.7.2]: https://github.com/Tom-Joad/ucg-config-backup/compare/v2.7.1...v2.7.2
[2.7.1]: https://github.com/Tom-Joad/ucg-config-backup/compare/v2.7.0...v2.7.1
[2.7.0]: https://github.com/Tom-Joad/ucg-config-backup/compare/v2.6.15...v2.7.0
[2.6.15]: https://github.com/Tom-Joad/ucg-config-backup/compare/v2.6.14...v2.6.15
[2.6.14]: https://github.com/Tom-Joad/ucg-config-backup/compare/v2.6.13...v2.6.14
[2.6.13]: https://github.com/Tom-Joad/ucg-config-backup/compare/v2.6.12...v2.6.13
[2.6.12]: https://github.com/Tom-Joad/ucg-config-backup/compare/v2.6.11...v2.6.12
[2.6.11]: https://github.com/Tom-Joad/ucg-config-backup/compare/v2.6.10...v2.6.11
[2.6.10]: https://github.com/Tom-Joad/ucg-config-backup/compare/v2.6.9...v2.6.10
[2.6.9]: https://github.com/Tom-Joad/ucg-config-backup/compare/v2.6.8...v2.6.9
[2.6.8]: https://github.com/Tom-Joad/ucg-config-backup/compare/v2.6.7...v2.6.8
[2.6.7]: https://github.com/Tom-Joad/ucg-config-backup/compare/v2.6.6...v2.6.7
[2.6.6]: https://github.com/Tom-Joad/ucg-config-backup/compare/v2.6.5...v2.6.6
[2.6.5]: https://github.com/Tom-Joad/ucg-config-backup/compare/v2.6.4...v2.6.5
[2.6.4]: https://github.com/Tom-Joad/ucg-config-backup/compare/v2.6.3...v2.6.4
[2.6.3]: https://github.com/Tom-Joad/ucg-config-backup/compare/v2.6.2...v2.6.3
[2.6.2]: https://github.com/Tom-Joad/ucg-config-backup/compare/v2.6.1...v2.6.2
[2.6.1]: https://github.com/Tom-Joad/ucg-config-backup/compare/v2.6.0...v2.6.1
[2.6.0]: https://github.com/Tom-Joad/ucg-config-backup/compare/v2.5.0...v2.6.0
[2.5.0]: https://github.com/Tom-Joad/ucg-config-backup/compare/v2.4.3...v2.5.0
[2.4.3]: https://github.com/Tom-Joad/ucg-config-backup/compare/v2.4.2...v2.4.3
[2.4.2]: https://github.com/Tom-Joad/ucg-config-backup/compare/v2.4.1...v2.4.2
[2.4.1]: https://github.com/Tom-Joad/ucg-config-backup/compare/v2.4.0...v2.4.1
[2.4.0]: https://github.com/Tom-Joad/ucg-config-backup/compare/v2.3.0...v2.4.0
[2.3.0]: https://github.com/Tom-Joad/ucg-config-backup/compare/v2.2.8...v2.3.0
[2.2.8]: https://github.com/Tom-Joad/ucg-config-backup/compare/v2.2.7...v2.2.8
[2.2.7]: https://github.com/Tom-Joad/ucg-config-backup/compare/v2.2.6...v2.2.7
[2.2.6]: https://github.com/Tom-Joad/ucg-config-backup/compare/v2.2.5...v2.2.6
[2.2.5]: https://github.com/Tom-Joad/ucg-config-backup/compare/v2.2.4...v2.2.5
[2.2.4]: https://github.com/Tom-Joad/ucg-config-backup/compare/v2.2.3...v2.2.4
[2.2.3]: https://github.com/Tom-Joad/ucg-config-backup/compare/v2.2.2...v2.2.3
[2.2.2]: https://github.com/Tom-Joad/ucg-config-backup/compare/v2.2.1...v2.2.2
[2.2.1]: https://github.com/Tom-Joad/ucg-config-backup/compare/v2.2.0...v2.2.1
[2.2.0]: https://github.com/Tom-Joad/ucg-config-backup/compare/v2.1.4...v2.2.0
[2.1.4]: https://github.com/Tom-Joad/ucg-config-backup/compare/v2.1.3...v2.1.4
[2.1.3]: https://github.com/Tom-Joad/ucg-config-backup/compare/v2.1.2...v2.1.3
[2.1.2]: https://github.com/Tom-Joad/ucg-config-backup/compare/v2.1.1...v2.1.2
[2.1.1]: https://github.com/Tom-Joad/ucg-config-backup/compare/v2.1.0...v2.1.1
[2.1.0]: https://github.com/Tom-Joad/ucg-config-backup/compare/v2.0.0...v2.1.0
[2.0.0]: https://github.com/Tom-Joad/ucg-config-backup/compare/v1.1.0...v2.0.0
[1.1.0]: https://github.com/Tom-Joad/ucg-config-backup/releases/tag/v1.1.0
