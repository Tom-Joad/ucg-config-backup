#!/usr/bin/env python3
"""Trigger and download UniFi OS backups via the console's local API.

Used instead of pulling pre-existing autobackup files because "Automated
System Backups" on UniFi OS requires the console to be connected to
Ubiquiti's cloud. This talks to the same local API the console's own
"Download Backup" buttons use, so it works fully offline/local-only. Two
files are saved per run: the Network application's backup (.unf) and the
console's system backup for all applications and settings (.unifi). Either
one can be switched off, e.g. the Network backup on a console without the
Network application (a UniFi NVR running Protect).
"""
import datetime
import hashlib
import json
import os
import pathlib
import re
import signal
import socket
import stat
import ssl
import sys
import time
import urllib.parse

import requests
import requests.adapters
import urllib3


# Some local DNS servers (Cloudflare Gateway with an IPv4-only override, among
# others) answer the AAAA query for a name with NXDOMAIN instead of an empty
# NOERROR. glibc takes the A record anyway; musl, which the Alpine image uses,
# fails the whole lookup, so local webhook names became unreachable. When an
# AF_UNSPEC lookup says the name doesn't exist, ask for IPv4 and for IPv6
# alone; names that really don't exist still fail with the first error.
# Loading the module again (tests do) must not wrap the wrapper.
_getaddrinfo = getattr(socket.getaddrinfo, "original", socket.getaddrinfo)
_NOT_FOUND = {socket.EAI_NONAME, getattr(socket, "EAI_NODATA", socket.EAI_NONAME)}


def getaddrinfo_with_fallback(host, port, family=0, type=0, proto=0, flags=0):  # noqa: A002 - socket's own signature
    try:
        return _getaddrinfo(host, port, family, type, proto, flags)
    except socket.gaierror as exc:
        if family != socket.AF_UNSPEC or exc.errno not in _NOT_FOUND:
            raise
        for single in (socket.AF_INET, socket.AF_INET6):
            try:
                return _getaddrinfo(host, port, single, type, proto, flags)
            except socket.gaierror:
                continue
        raise


getaddrinfo_with_fallback.original = _getaddrinfo
socket.getaddrinfo = getaddrinfo_with_fallback

VERSION = "2.6.15"

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# Settings come from the environment. Under cron, /usr/local/bin/ucg-backup
# fills it from the container environment (with-contenv). Nothing at module
# level may raise: a broken environment has to reach the top-level guard
# below so it still gets reported via the webhook.

# One process backs up one console. With several consoles configured, the
# wrapper runs this script once per console and sets UCG_CONSOLE to its
# number; unset, there is only one console. Console 1 reads the settings
# without a suffix, console N (2 or more) the same names ending in _N.
CONSOLE_SET = os.environ.get("UCG_CONSOLE", "").strip()
MULTI = bool(CONSOLE_SET)
if not CONSOLE_SET:
    CONSOLE = 1
elif re.fullmatch(r"[1-9][0-9]{0,3}", CONSOLE_SET):
    CONSOLE = int(CONSOLE_SET)
else:
    CONSOLE = None  # rejected in main()
SUFFIX = f"_{CONSOLE}" if CONSOLE and CONSOLE > 1 else ""


def var(name):
    # The name of a per-console setting for the console of this run.
    return name + SUFFIX


# Trimmed like the init step does, so a value the container accepted also works here.
HOST = os.environ.get(var("UCG_HOST"), "").strip()
USERNAME = os.environ.get(var("UCG_USERNAME"), "")
PASSWORD = os.environ.get(var("UCG_PASSWORD"), "")
SITE = os.environ.get(var("UCG_SITE"), "").strip() or "default"
# The site goes into a URL path, the console's name into a folder name: only
# the characters a UniFi site name has.
SITE_RE = re.compile(r"[A-Za-z0-9_-]+")
# The folder below /backups; console 1 writes to /backups itself unless it
# has a name.
NAME = os.environ.get(var("UCG_NAME"), "").strip() or (f"console-{CONSOLE}" if SUFFIX else "")
# How webhooks and the log name the console: not at all for a single console
# without a name, so its messages stay as they were before several consoles.
LABEL = (NAME or f"console-{CONSOLE_SET}") if MULTI or NAME else None


def read_bool(name, default):
    # "true"/"false" in any case. Anything else is None, rejected in main():
    # "yes" quietly meaning false would turn certificate checks off for
    # someone who thought they had asked for them.
    value = os.environ.get(name, "").strip().lower() or default
    return {"true": True, "false": False}.get(value)


VERIFY_SSL = read_bool(var("VERIFY_SSL"), "false")
BACKUP_DIR = pathlib.Path(os.environ.get("LOCAL_BACKUP_DIR", "/backups")) / NAME
try:
    RETENTION_DAYS = int(os.environ.get("RETENTION_DAYS", "").strip() or "30")
except ValueError:
    RETENTION_DAYS = None  # rejected in main(), so the failure goes out via the webhook
if RETENTION_DAYS is not None and RETENTION_DAYS < 0:
    RETENTION_DAYS = None
WEBHOOK_URL = os.environ.get("WEBHOOK_URL", "").strip()
WEBHOOK_FORMAT = os.environ.get("WEBHOOK_FORMAT", "text").strip().lower() or "text"
NOTIFY_ON_SUCCESS = read_bool("NOTIFY_ON_SUCCESS", "false")
NETWORK_BACKUP = read_bool(var("NETWORK_BACKUP"), "true")
SYSTEM_BACKUP = read_bool(var("SYSTEM_BACKUP"), "true")

LOG_LEVELS = {"DEBUG": 10, "INFO": 20, "WARNING": 30, "ERROR": 40}
LOG_LEVEL = os.environ.get("LOG_LEVEL", "").strip().upper() or "INFO"  # rejected in main() if unknown


def read_fingerprint(value):
    # SHA-256 fingerprint as 64 hex digits, with or without colons, any case.
    # Returns the plain lower-case form, "" when unset, None when malformed.
    value = value.strip().replace(":", "").lower()
    if not value or re.fullmatch(r"[0-9a-f]{64}", value):
        return value
    return None


CERT_SHA256 = read_fingerprint(os.environ.get(var("UCG_CERT_SHA256"), ""))
# Seconds a whole run may take (login to logout). The per-request timeouts
# only limit one wait each; a console that keeps answering slowly would hold
# the lock for good and every later run would be skipped.
try:
    RUN_TIMEOUT = int(os.environ.get("RUN_TIMEOUT", "").strip() or "1800")
except ValueError:
    RUN_TIMEOUT = None  # rejected in main()
if RUN_TIMEOUT is not None and RUN_TIMEOUT < 1:
    RUN_TIMEOUT = None

# Seconds to wait before each webhook retry. Home Assistant is briefly
# unreachable while it restarts, and the default 03:00 run can land in a
# maintenance window -- retry a little, but never block the run for long.
WEBHOOK_RETRY_DELAYS = (2, 5)

# Mistakes in WEBHOOK_URL that no retry can fix.
INVALID_URL_ERRORS = (
    requests.exceptions.MissingSchema,
    requests.exceptions.InvalidSchema,
    requests.exceptions.InvalidURL,
)

# The ping address of a check on Healthchecks.io: its UUID, or the ping key of
# the project and the name of the check. Without a signal like /fail behind it.
HEALTHCHECKS_HOST = "hc-ping.com"
HEALTHCHECKS_PATH_RE = re.compile(r"/([0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}|[A-Za-z0-9_-]{22}/[A-Za-z0-9_-]+)")

# A run killed half-way (SIGKILL, a container stop) leaves its hidden
# .partial file behind. Older ones than this can't belong to a running backup.
PARTIAL_MAX_AGE_S = 3600

# A real backup is far bigger than this (encrypted .unf, archive .unifi); an
# error text or a stub is not. Smaller than this is never kept as a backup.
MIN_BACKUP_BYTES = 1024
# Retention never removes the newest files of each kind, however old they
# are: a console that answers with errors for a while must not make the
# last good backups expire.
KEEP_NEWEST = 3

# The saved files of each kind, below BACKUP_DIR.
NETWORK_FILES = "ucg-backup-*.unf"
SYSTEM_FILES = "ucg-system-backup-*"

# What a console sends instead of a backup when something is off (a login
# page, an error object). A .unf file is encrypted binary.
NOT_A_BACKUP_TYPES = ("text/html", "application/json")

# The system backup's extension comes from the name the console gives the
# download (".unifi" today); this is the fallback when it names none.
SYSTEM_BACKUP_SUFFIX = ".unifi"
# The console builds the system backup while the request waits.
SYSTEM_BACKUP_TIMEOUT = (15, 300)

BASE = f"https://{HOST}"


class ConfigError(RuntimeError):
    """A setting is missing or wrong; logged as `config_invalid`."""


class CertificateMismatch(RuntimeError):
    """The console presents another certificate than the pinned one; logged as `certificate_mismatch`."""


class RunTimeout(RuntimeError):
    """The run took longer than RUN_TIMEOUT."""


def error_text(exc):
    return str(exc) or type(exc).__name__


def log(event, level="INFO", always=False, **fields):
    # One JSON object per line, the log format of the Python apps here:
    # `ts` in local time with its offset (UTC prints as Z), `level`, `event`,
    # then the fields. `always` is for the `starting` line, which LOG_LEVEL
    # must not hide.
    if not always and LOG_LEVELS[level] < LOG_LEVELS.get(LOG_LEVEL, LOG_LEVELS["INFO"]):
        return
    ts = datetime.datetime.now().astimezone().isoformat(timespec="milliseconds").replace("+00:00", "Z")
    print(json.dumps({"ts": ts, "level": level, "event": event, **fields}, ensure_ascii=False, separators=(",", ":")), flush=True)


def redact_url(url):
    # The URL path is usually the secret (HA webhook id, ntfy topic,
    # Healthchecks UUID), so only scheme and host ever reach the log.
    parts = urllib.parse.urlsplit(url)
    return f"{parts.scheme}://{parts.netloc.rpartition('@')[2]}/..."


def webhook_url(ok):
    # Healthchecks.io takes any request to a check's ping address as a
    # success, whatever the body says; a failure has to go to .../fail.
    parts = urllib.parse.urlsplit(WEBHOOK_URL)
    path = parts.path.rstrip("/")
    if ok or parts.hostname != HEALTHCHECKS_HOST or not HEALTHCHECKS_PATH_RE.fullmatch(path):
        return WEBHOOK_URL
    return urllib.parse.urlunsplit(parts._replace(path=f"{path}/fail"))


def build_payload(ok, message, run):
    # Every key is always present (null when unknown): Home Assistant
    # templates turn a missing key into `undefined`, but can handle null.
    return {
        "status": "ok" if ok else "failed",
        "message": message,
        "console": run["console"],
        "filename": run["filename"],
        "size_bytes": run["size_bytes"],
        "duration_s": round(time.monotonic() - run["started"], 1),
        "host": HOST or None,
        "site": SITE,
        "retention_days": RETENTION_DAYS,
        "backups_kept": run["backups_kept"],
        "system_filename": run["system_filename"],
        "system_size_bytes": run["system_size_bytes"],
        "system_backups_kept": run["system_backups_kept"],
        "timestamp": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "version": VERSION,
    }


def notify(ok, message, run):
    if not WEBHOOK_URL:
        return
    if WEBHOOK_FORMAT == "json":
        # requests sets Content-Type: application/json itself; Home
        # Assistant's webhook trigger only parses JSON and form bodies.
        body = {"json": build_payload(ok, message, run)}
    else:
        if WEBHOOK_FORMAT != "text":
            log("webhook_format_unknown", "WARNING", format=WEBHOOK_FORMAT, fallback="text")
        # The console's name only when there are several, so a single
        # console's text stays as it was.
        label = f" [{run['console']}]" if MULTI and run["console"] else ""
        body = {"data": f"UCG backup {'OK' if ok else 'FAILED'}{label}: {message}".encode()}

    url = webhook_url(ok)
    target = redact_url(url)
    for attempt in range(len(WEBHOOK_RETRY_DELAYS) + 1):
        # A failing webhook must never fail the backup run, hence the broad
        # catch. Only the exception type is logged: requests puts the full
        # URL (and with it the secret) into its messages.
        try:
            resp = requests.post(url, timeout=10, **body)
        except INVALID_URL_ERRORS as exc:
            # A URL without a scheme can never work; retrying only delays the run.
            log("webhook_url_invalid", "WARNING", error=type(exc).__name__)
            return
        except Exception as exc:  # noqa: BLE001
            problem = type(exc).__name__
        else:
            if resp.history and resp.request.method != "POST":
                # A 301, 302 or 303 turns the POST into a GET without the
                # message, whatever the answer to that is. (307 and 308 keep it.)
                log("webhook_rejected", "WARNING", target=target, problem=(
                    f"HTTP {resp.history[0].status_code} redirect, the message was not delivered; "
                    "set WEBHOOK_URL to the final address"
                ))
                return
            if resp.status_code < 300:
                return
            problem = f"HTTP {resp.status_code}"
            if resp.status_code < 500:
                log("webhook_rejected", "WARNING", target=target, problem=problem)
                return
        if attempt < len(WEBHOOK_RETRY_DELAYS):
            delay = WEBHOOK_RETRY_DELAYS[attempt]
            log("webhook_retry", "WARNING", target=target, problem=problem, delay_s=delay)
            time.sleep(delay)
        else:
            log("webhook_failed", "WARNING", target=target, problem=problem, attempts=attempt + 1)


def refresh_csrf(session, resp):
    # UniFi OS rotates the CSRF token on some firmware versions; if a
    # response hands back a new one, subsequent requests must use it or
    # they get rejected with 403 even though the session cookie is fine.
    new_token = resp.headers.get("x-updated-csrf-token") or resp.headers.get("x-csrf-token")
    if new_token:
        session.headers["X-CSRF-Token"] = new_token


def effective_settings():
    # For the `starting` line: what this run uses, never the password or the
    # webhook URL (only whether one is set). An unusable value shows as "invalid".
    def shown(value, ok=True):
        return value if ok and value is not None else "invalid"
    return {
        **({"console": LABEL} if LABEL else {}),
        "host": HOST or None, "site": SITE, "user": USERNAME or None,
        "verify_ssl": VERIFY_SSL if VERIFY_SSL is not None else "invalid",
        "cert_pin": "set" if CERT_SHA256 else shown("off", CERT_SHA256 is not None),
        "network_backup": NETWORK_BACKUP if NETWORK_BACKUP is not None else "invalid",
        "system_backup": SYSTEM_BACKUP if SYSTEM_BACKUP is not None else "invalid",
        "retention_days": shown(RETENTION_DAYS), "run_timeout": shown(RUN_TIMEOUT),
        "webhook": "set" if WEBHOOK_URL else "off",
        "notify_on_success": NOTIFY_ON_SUCCESS if NOTIFY_ON_SUCCESS is not None else "invalid",
        "backup_dir": str(BACKUP_DIR),
        "log_level": LOG_LEVEL if LOG_LEVEL in LOG_LEVELS else "invalid",
    }


def start_deadline(seconds):
    # SIGALRM interrupts a blocked read, which a requests timeout does not
    # (it is per wait, so a trickling download never trips it).
    def expired(signum, frame):
        raise RunTimeout(
            f"The run took longer than RUN_TIMEOUT ({seconds} s) and was stopped. "
            "Is the console answering slowly, or the download stuck?"
        )
    signal.signal(signal.SIGALRM, expired)
    signal.alarm(seconds)


def colon_hex(fingerprint):
    return ":".join(fingerprint[i:i + 2] for i in range(0, len(fingerprint), 2)).upper()


def console_fingerprint():
    # SHA-256 of the certificate the console presents, as 64 lower-case hex
    # digits; None when no TLS connection comes up (login reports that).
    # Nothing is sent over it, so the certificate is not verified here.
    parts = urllib.parse.urlsplit(f"//{HOST}")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    try:
        with socket.create_connection((parts.hostname, parts.port or 443), timeout=5) as sock:
            with context.wrap_socket(sock, server_hostname=parts.hostname) as tls:
                return hashlib.sha256(tls.getpeercert(binary_form=True)).hexdigest()
    except (OSError, ValueError):
        return None


class PinnedAdapter(requests.adapters.HTTPAdapter):
    # Every connection of the session must present the pinned certificate
    # (urllib3 compares the SHA-256 after the handshake).
    def init_poolmanager(self, *args, **kwargs):
        super().init_poolmanager(*args, assert_fingerprint=CERT_SHA256, **kwargs)

    # Connections through a proxy come from a pool of their own.
    def proxy_manager_for(self, proxy, **proxy_kwargs):
        return super().proxy_manager_for(proxy, assert_fingerprint=CERT_SHA256, **proxy_kwargs)


def check_console_certificate(session):
    # Logs the console's fingerprint so it can be copied into
    # UCG_CERT_SHA256, and with a pin set refuses any other certificate.
    actual = console_fingerprint()
    if actual:
        log("console_certificate", sha256=colon_hex(actual), pinned=bool(CERT_SHA256))
    if not CERT_SHA256:
        return
    if actual and actual != CERT_SHA256:
        raise CertificateMismatch(
            f"The console's certificate does not match {var('UCG_CERT_SHA256')}. Expected {colon_hex(CERT_SHA256)}, "
            f"got {colon_hex(actual)}. If the certificate was renewed on purpose, set the new fingerprint."
        )
    # The pin replaces the CA and host name checks, whatever VERIFY_SSL says.
    session.verify = False
    session.mount("https://", PinnedAdapter())


def main(run):
    log("starting", always=True, version=VERSION, **effective_settings())
    if CONSOLE is None:
        raise ConfigError(f"UCG_CONSOLE must be the number of a console (1 or more), got '{CONSOLE_SET}'")
    missing = [
        var(name) for name, value in (("UCG_HOST", HOST), ("UCG_USERNAME", os.environ.get(var("UCG_USERNAME"))), ("UCG_PASSWORD", os.environ.get(var("UCG_PASSWORD"))))
        if not value
    ]
    if missing:
        raise ConfigError(f"Missing required setting(s): {', '.join(missing)}")
    bad_bools = [
        name for name, value in (
            (var("VERIFY_SSL"), VERIFY_SSL), ("NOTIFY_ON_SUCCESS", NOTIFY_ON_SUCCESS),
            (var("NETWORK_BACKUP"), NETWORK_BACKUP), (var("SYSTEM_BACKUP"), SYSTEM_BACKUP),
        )
        if value is None
    ]
    if bad_bools:
        raise ConfigError(f"{' and '.join(bad_bools)} must be 'true' or 'false'")
    if not NETWORK_BACKUP and not SYSTEM_BACKUP:
        raise ConfigError(f"{var('NETWORK_BACKUP')} and {var('SYSTEM_BACKUP')} are both 'false', so there is nothing to back up")
    if LOG_LEVEL not in LOG_LEVELS:
        raise ConfigError(f"LOG_LEVEL must be one of {', '.join(LOG_LEVELS)}, got '{LOG_LEVEL}'")
    if CERT_SHA256 is None:
        raise ConfigError(f"{var('UCG_CERT_SHA256')} must be a SHA-256 fingerprint: 64 hex digits, with or without colons")
    if "/" in HOST:  # also covers a leading https://
        raise ConfigError(f"{var('UCG_HOST')} must be a host name or IP address (optionally with :port), without https:// or a path")
    if RETENTION_DAYS is None:
        raise ConfigError(
            f"RETENTION_DAYS must be a whole number of 0 or more, got '{os.environ['RETENTION_DAYS']}'"
        )
    if RUN_TIMEOUT is None:
        raise ConfigError(f"RUN_TIMEOUT must be a whole number of seconds, 1 or more, got '{os.environ['RUN_TIMEOUT']}'")
    if not SITE_RE.fullmatch(SITE):
        raise ConfigError(f"{var('UCG_SITE')} may only contain letters, digits, '-' and '_' (it is the site's internal name, 'default' unless you changed it)")
    if NAME and not SITE_RE.fullmatch(NAME):
        raise ConfigError(f"{var('UCG_NAME')} may only contain letters, digits, '-' and '_' (it is the name of the console's folder)")

    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    start_deadline(RUN_TIMEOUT)

    session = requests.Session()
    # Nothing from the environment: the login must not go through a proxy
    # (HTTPS_PROXY, ALL_PROXY) that could answer in the console's place, and
    # requests would let REQUESTS_CA_BUNDLE overrule VERIFY_SSL=false. With
    # VERIFY_SSL=true such a CA bundle is still the one to check against.
    session.trust_env = False
    session.verify = VERIFY_SSL and (os.environ.get("REQUESTS_CA_BUNDLE") or os.environ.get("CURL_CA_BUNDLE") or True)
    check_console_certificate(session)

    log("login", "DEBUG", host=HOST, user=USERNAME)
    login(session)
    # Logged out on every path, so a failed run leaves no session open on
    # the console.
    network_error = system_error = None
    try:
        if NETWORK_BACKUP:
            try:
                save_backup(session, run)
            except Exception as exc:  # noqa: BLE001 - raised again below, the system backup doesn't depend on it
                network_error = exc
        # The deadline fires only once, so nothing more is requested after it.
        if SYSTEM_BACKUP and not isinstance(network_error, RunTimeout):
            if network_error:
                log("network_backup_failed", "WARNING", error=error_text(network_error))
            try:
                save_system_backup(session, run)
            except Exception as exc:  # noqa: BLE001 - raised again below, after the retention
                system_error = exc
    finally:
        logout(session)

    # Also when one of the two failed, or the other kind would pile up for as
    # long as that lasts. A kind that failed is left alone: its old backups
    # are the last good ones.
    if run["filename"] or run["system_filename"]:
        failed = {kind for kind, error in ((NETWORK_FILES, network_error), (SYSTEM_FILES, system_error)) if error}
        try:
            apply_retention(run, skip=failed)
        except OSError as exc:  # e.g. the folder can't be listed
            run["retention_warnings"] = run.get("retention_warnings", 0) + 1  # the listing itself failed
            log("retention_failed", "WARNING", error=str(exc))
    if network_error and system_error:
        raise RuntimeError(f"Network backup: {error_text(network_error).rstrip('.')}. System backup: {error_text(system_error)}") from system_error
    if network_error or system_error:
        raise network_error or system_error
    log("backup_completed", filename=run["filename"], system_filename=run["system_filename"])


def logout(session):
    # Best effort: the run's own result matters more than the goodbye.
    try:
        session.post(f"{BASE}/api/auth/logout", timeout=10)
    except requests.RequestException:
        pass


def login(session):
    resp = session.post(
        f"{BASE}/api/auth/login",
        json={"username": USERNAME, "password": PASSWORD},
        timeout=15,
    )
    if resp.status_code == 401:
        raise RuntimeError(
            f"Login rejected (401). Check {var('UCG_USERNAME')}/{var('UCG_PASSWORD')}, and make sure "
            "the account is a *local* admin without 2FA enabled."
        )
    resp.raise_for_status()

    csrf_token = resp.headers.get("x-csrf-token") or session.cookies.get("csrf_token", "")
    if not csrf_token:
        raise RuntimeError(
            "No CSRF token received after login. The account may require 2FA, "
            "which this script does not support -- use a dedicated local account without it."
        )
    session.headers.update({"X-CSRF-Token": csrf_token})
    refresh_csrf(session, resp)


def request_backup(session):
    return session.post(
        f"{BASE}/proxy/network/api/s/{SITE}/cmd/backup",
        json={"cmd": "backup", "days": "0"},
        timeout=30,
    )


def backup_download_path(resp):
    # Anything but a JSON object with a non-empty `data` list whose first item
    # has a string `url` (an HTML page from a proxy, a changed firmware
    # answer, `"url": null`) gets the same clear message instead of a
    # JSONDecodeError or KeyError. The body itself is not quoted: it is the
    # console's text and doesn't belong in a log or a webhook.
    try:
        url = resp.json()["data"][0]["url"]
    except (ValueError, LookupError, TypeError):
        url = None
    if not isinstance(url, str) or not url:
        raise RuntimeError(
            f"Unexpected backup response (HTTP {resp.status_code}, {len(resp.content or b'')} bytes), "
            f"no download URL -- check that {var('UCG_SITE')} is the right site name."
        )
    # The path is joined onto the console's own address. One with a scheme or
    # host would send the session cookie elsewhere.
    parts = urllib.parse.urlsplit(url)
    if parts.scheme or parts.netloc or ".." in parts.path.split("/") or "\\" in url or any(c.isspace() for c in url):
        raise RuntimeError("The console's download URL is not a path on the console itself, not following it.")
    return url


def save_backup(session, run):
    log("backup_triggered", "DEBUG", site=SITE)
    resp = request_backup(session)
    if resp.status_code == 403:
        # A stale CSRF token or session gives a 403 as well: log in again
        # once, with a fresh session and token, before giving up.
        log("backup_rejected_retrying", "WARNING", status=403)
        logout(session)  # the first session would otherwise stay open on the console
        session.cookies.clear()
        login(session)
        resp = request_backup(session)
    if resp.status_code == 403:
        raise RuntimeError(
            "Backup command rejected (403), also after logging in again. Most likely "
            f"cause: {var('UCG_USERNAME')} does not have full Administrator / Full Management "
            "rights on the Network application (e.g. it's a Limited Admin or View Only "
            "role) -- grant it full management access and try again."
        )
    if resp.status_code == 404:
        # What UniFi OS answers for an application it doesn't run.
        raise RuntimeError(
            "Backup command not found (404): the console may not run the Network application (a UniFi "
            f"NVR with Protect, for example), or {var('UCG_SITE')} is not a site on it. On a console without the "
            f"Network application, set {var('NETWORK_BACKUP')}=false to save the system backup only."
        )
    resp.raise_for_status()
    refresh_csrf(session, resp)
    download_path = backup_download_path(resp)
    if download_path.startswith("/proxy/"):
        download_url = f"{BASE}{download_path}"
    elif download_path.startswith("/"):
        download_url = f"{BASE}/proxy/network{download_path}"
    else:
        download_url = f"{BASE}/proxy/network/{download_path}"

    log("download_started", "DEBUG", url=download_url)
    dl = session.get(download_url, timeout=60)
    dl.raise_for_status()
    filename = f"ucg-backup-{datetime.datetime.now():%Y%m%d-%H%M%S}.unf"
    run["filename"] = store_download(dl, filename)
    run["size_bytes"] = len(dl.content)


def system_backup_suffix(resp):
    # The extension of the name the console gives the download, so the file
    # can be handed back to the console's restore dialog as it is.
    disposition = resp.headers.get("content-disposition", "")
    match = re.search(r"filename\*?=[^;]*?(\.[A-Za-z0-9]{1,10})[\"']?\s*(?:;|$)", disposition)
    return match.group(1).lower() if match else SYSTEM_BACKUP_SUFFIX


def save_system_backup(session, run):
    # The "Download Backup" button of the console itself ("Backup for All
    # Applications and Settings"). It doesn't depend on the Network backup.
    log("system_download_started", "DEBUG")
    dl = session.get(f"{BASE}/api/backup/download", timeout=SYSTEM_BACKUP_TIMEOUT)
    if dl.status_code in (401, 403, 404):
        if dl.status_code == 404:
            reason = "this console does not offer it, its UniFi OS may be too old"
        else:
            reason = f"{var('UCG_USERNAME')} may not be allowed to download it, it needs full rights on the console itself"
        hint = (
            f"The Network backup of this run is saved. Set {var('SYSTEM_BACKUP')}=false to back up the Network application only."
            if run["filename"] else "Nothing was saved in this run."
        )
        raise RuntimeError(f"System backup download rejected ({dl.status_code}): {reason}. {hint}")
    dl.raise_for_status()
    filename = f"ucg-system-backup-{datetime.datetime.now():%Y%m%d-%H%M%S}{system_backup_suffix(dl)}"
    run["system_filename"] = store_download(dl, filename)
    run["system_size_bytes"] = len(dl.content)


def looks_like_text(content):
    # An error message in plain text, a stub page, `null`: what a console
    # sends instead of a backup. Encrypted or compressed data is never
    # entirely printable (and has NUL bytes), so the first kilobyte decides.
    head = content[:1024]
    try:
        text = head.decode("utf-8")
    except UnicodeDecodeError as exc:
        if exc.start < len(head) - 4:  # not just a character cut off at the end
            return False
        text = head[:exc.start].decode("utf-8")
    return all(c.isprintable() or c in "\r\n\t" for c in text)


def check_download(dl):
    # Checks that a download is a backup before it is kept and counted.
    if not dl.content:
        raise RuntimeError("Downloaded backup file is empty.")
    content_type = dl.headers.get("content-type", "").split(";")[0].strip().lower()
    if content_type in NOT_A_BACKUP_TYPES:
        raise RuntimeError(f"Download returned {content_type} instead of a backup file.")
    # A cut-off transfer: requests usually raises, but not every proxy
    # closes the connection cleanly.
    expected = dl.headers.get("content-length", "")
    if expected.isdigit() and not dl.headers.get("content-encoding") and int(expected) != len(dl.content):
        raise RuntimeError(f"Download is incomplete ({len(dl.content)} of {expected} bytes).")
    if len(dl.content) < MIN_BACKUP_BYTES:
        raise RuntimeError(
            f"Download is only {len(dl.content)} bytes, too small for a backup (minimum {MIN_BACKUP_BYTES}); "
            "not kept. The console probably answered with an error."
        )
    if looks_like_text(dl.content):
        raise RuntimeError("Download is plain text, not a backup file; not kept. The console probably answered with an error.")


def write_durably(partial, target, content):
    # Data to disk before the rename, so a power cut never leaves a complete
    # name on an empty file; then the rename itself.
    fd = os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o666)
    with os.fdopen(fd, "wb") as handle:
        handle.write(content)
        handle.flush()
        os.fsync(handle.fileno())
    partial.replace(target)
    try:
        dir_fd = os.open(target.parent, os.O_RDONLY)
    except OSError:  # a share that can't open a folder: the file itself is safe
        return
    try:
        os.fsync(dir_fd)
    except OSError:
        pass
    finally:
        os.close(dir_fd)


def store_download(dl, filename):
    check_download(dl)
    target = BACKUP_DIR / filename
    # Written under a hidden name and renamed when complete: a run that dies
    # half-way leaves no partial backup that retention would count as one.
    partial = BACKUP_DIR / f".{filename}.partial"
    try:
        write_durably(partial, target, dl.content)
    finally:
        partial.unlink(missing_ok=True)
    log("backup_saved", file=filename, size_bytes=len(dl.content))
    return filename


def expire(f, cutoff, run):
    # Deletes f when it is older than cutoff and returns its size, else None.
    # The backup is already saved: a file that can't be inspected or removed
    # (gone in between, read-only share) is a warning, not a failed run.
    try:
        st = f.stat()
        if st.st_mtime < cutoff:
            f.unlink()
            return st.st_size
    except FileNotFoundError:
        pass
    except OSError as exc:
        run["retention_warnings"] += 1
        log("remove_failed", "WARNING", file=f.name, error=str(exc))
    return None


def files_to_expire(pattern):
    # Every file of one kind except the newest KEEP_NEWEST real backups.
    # Files below MIN_BACKUP_BYTES (left by versions that kept error texts)
    # don't count as backups and don't protect anything.
    entries = []
    for f in BACKUP_DIR.glob(pattern):
        try:
            st = f.stat()
        except FileNotFoundError:
            continue
        # Files only: with several consoles, /backups also holds the other
        # consoles' folders, and one named like "ucg-system-backup-x" matches.
        if not stat.S_ISREG(st.st_mode):
            continue
        entries.append((st.st_mtime, st.st_size >= MIN_BACKUP_BYTES, f))
    entries.sort(key=lambda e: e[0], reverse=True)
    protected = set(list(f for _, good, f in entries if good)[:KEEP_NEWEST])
    return [f for _, _, f in entries if f not in protected]


def apply_retention(run, skip=()):
    # skip: the kinds (NETWORK_FILES, SYSTEM_FILES) whose backups all stay.
    now = time.time()
    run["retention_warnings"] = 0
    for pattern in (".ucg-backup-*.unf.partial", ".ucg-system-backup-*.partial"):
        for f in BACKUP_DIR.glob(pattern):
            if expire(f, now - PARTIAL_MAX_AGE_S, run) is not None:
                log("partial_removed", file=f.name)

    if RETENTION_DAYS > 0:
        cutoff = now - RETENTION_DAYS * 86400
        sizes = [
            expire(f, cutoff, run)
            for pattern in (NETWORK_FILES, SYSTEM_FILES) if pattern not in skip
            for f in files_to_expire(pattern)
        ]
        sizes = [size for size in sizes if size is not None]
        if sizes:
            log("retention_done", removed=len(sizes), older_than_days=RETENTION_DAYS, freed_bytes=sum(sizes))
    run["backups_kept"] = sum(1 for f in BACKUP_DIR.glob(NETWORK_FILES) if os.path.isfile(f))
    run["system_backups_kept"] = sum(1 for f in BACKUP_DIR.glob(SYSTEM_FILES) if os.path.isfile(f))


def success_message(run):
    message = ", ".join(name for name in (run["filename"], run.get("system_filename")) if name)
    if run.get("retention_warnings"):
        message += f" (retention had {run['retention_warnings']} warning(s), see the log)"
    return message


def new_run():
    return {
        "started": time.monotonic(), "console": LABEL, "filename": None, "size_bytes": None, "backups_kept": None,
        "system_filename": None, "system_size_bytes": None, "system_backups_kept": None,
    }


if __name__ == "__main__":
    if "--version" in sys.argv[1:]:
        print(VERSION)
        sys.exit(0)
    run = new_run()
    if "--skipped" in sys.argv[1:]:
        # Called by the cron wrapper when it has skipped runs in a row
        # because an earlier one still holds the lock.
        count = sys.argv[sys.argv.index("--skipped") + 1]
        message = (
            f"{count} backup runs in a row were skipped because an earlier run is still going. "
            "It may be stuck; it ends itself after RUN_TIMEOUT. If this repeats, restart the container."
        )
        run["console"] = None  # one alarm for the whole run, whichever console hangs
        log("runs_skipped", "ERROR", skipped=count, error=message)
        notify(False, message, run)
        sys.exit(1)
    try:
        try:
            main(run)
        finally:
            signal.alarm(0)  # the deadline is for the backup, not for the webhook after it
    except Exception as exc:  # noqa: BLE001 - top-level guard, must always notify+exit non-zero
        message = error_text(exc)
        event = {ConfigError: "config_invalid", CertificateMismatch: "certificate_mismatch"}.get(type(exc), "run_failed")
        log(event, "ERROR", error=message)
        notify(False, message, run)
        sys.exit(1)
    if NOTIFY_ON_SUCCESS:
        notify(True, success_message(run), run)
