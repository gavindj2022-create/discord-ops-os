"""Shared helpers for the Limitless Discord hub scripts.

Config lives next to this file:
  config.json    — bot token (+ optional guild_id override)
  webhooks.json  — webhook URLs, written by build_server.py
  ids.json       — guild/channel/role IDs, written by build_server.py
"""

import json
import logging
import os
import random
import socket
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

try:
    import requests
except ModuleNotFoundError:
    requests = None

# Windows consoles default to cp1252; emoji in status output would crash
# scheduled runs otherwise.
if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

API = "https://discord.com/api/v10"
HERE = Path(__file__).parent

GOLD = 0xD4AF37
FOOTER = "Limitless · Alfred"
SUPPRESS_NOTIFICATIONS_FLAG = 1 << 12


def load_json(name):
    path = HERE / name
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(name, data):
    path = HERE / name
    temp = path.with_name(f".{path.name}.{time.time_ns()}.tmp")
    try:
        with temp.open("w", encoding="utf-8", newline="\n") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, path)
    finally:
        try:
            temp.unlink(missing_ok=True)
        except OSError:
            pass


def bot_headers():
    token = load_json("config.json").get("bot_token", "")
    if not token:
        raise SystemExit("config.json is missing bot_token")
    return {"Authorization": f"Bot {token}"}


class _StdlibResponse:
    def __init__(self, status_code, text):
        self.status_code = status_code
        self.text = text

    def json(self):
        return json.loads(self.text)


class TransientNetworkError(RuntimeError):
    """The network never carried the request (DNS/connect failure)."""


# Home-line DNS drops are routine here: the bot logged 37 getaddrinfo
# failures in one day, which silently cost three scheduled briefs. These
# are connection-establishment failures, so the request never left the
# machine and replaying it cannot double-post.
_TRANSIENT_EXC = [socket.gaierror, ConnectionError, TimeoutError, urllib.error.URLError]
if requests:
    _TRANSIENT_EXC += [requests.exceptions.ConnectionError, requests.exceptions.Timeout]
_TRANSIENT_EXC = tuple(_TRANSIENT_EXC)

_RETRY_DELAYS = (1.0, 3.0, 7.0)


def _request_once(method, url, *, headers=None, timeout=30, **kwargs):
    if requests:
        return requests.request(method, url, headers=headers, timeout=timeout, **kwargs)

    payload = kwargs.pop("json", None)
    body = None
    req_headers = dict(headers or {})
    if payload is not None:
        body = json.dumps(payload).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/json")
    request = urllib.request.Request(url, data=body, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            text = response.read().decode("utf-8", errors="replace")
            return _StdlibResponse(response.status, text)
    except urllib.error.HTTPError as exc:
        # A real HTTP status, not a transport failure — hand it back as a
        # response so callers keep their existing status-code handling.
        text = exc.read().decode("utf-8", errors="replace")
        return _StdlibResponse(exc.code, text)


def _request(method, url, *, headers=None, timeout=30, retries=len(_RETRY_DELAYS), **kwargs):
    last = None
    for attempt in range(retries + 1):
        try:
            return _request_once(method, url, headers=headers, timeout=timeout, **kwargs)
        except _TRANSIENT_EXC as exc:
            last = exc
            if attempt >= retries:
                break
            delay = _RETRY_DELAYS[min(attempt, len(_RETRY_DELAYS) - 1)]
            time.sleep(delay + random.uniform(0, 0.4))
    raise TransientNetworkError(f"{method} {url.split('?')[0]}: {last}") from last


def api(method, path, *, headers=None, retries=5, **kwargs):
    """Discord REST call with 429 handling."""
    url = path if path.startswith("http") else API + path
    for _ in range(retries):
        r = _request(method, url, headers=headers or bot_headers(), timeout=30, **kwargs)
        if r.status_code == 429:
            wait = r.json().get("retry_after", 1)
            time.sleep(float(wait) + 0.2)
            continue
        if r.status_code >= 400:
            raise RuntimeError(f"{method} {path} -> {r.status_code}: {r.text[:300]}")
        return r.json() if r.text else None
    raise RuntimeError(f"{method} {path}: rate-limited after {retries} retries")


def embed(
    title=None,
    description=None,
    fields=None,
    color=GOLD,
    footer=FOOTER,
    timestamp=False,
    thumbnail=None,
    image=None,
    author=None,
    url=None,
):
    e = {"color": color}
    if title:
        e["title"] = title
    if url:
        e["url"] = url
    if description:
        e["description"] = description
    if fields:
        e["fields"] = fields
    if footer:
        e["footer"] = {"text": footer}
    if timestamp:
        e["timestamp"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    if thumbnail:
        e["thumbnail"] = {"url": thumbnail}
    if image:
        e["image"] = {"url": image}
    if author:
        e["author"] = {"name": author}
    return e


def _webhook_channel_key(webhook_url):
    target = str(webhook_url or "").split("?", 1)[0]
    ids_data = load_json("ids.json")
    from minimal_os_routes import resolve_webhook_lane
    for key, value in load_json("webhooks.json").items():
        if str(value).split("?", 1)[0] == target:
            return resolve_webhook_lane(str(key), ids_data)
    return None


def _notification_decision(webhook_url, content, notification_kind, severity, event_id):
    from notify_gate import route_notification, sanitize_content
    channel = _webhook_channel_key(webhook_url)
    decision = route_notification(
        notification_kind or "silent",
        severity,
        channel=channel,
        event_id=event_id,
    )
    allow = bool(notification_kind and decision.get("allowed"))
    return decision, sanitize_content(content, allow_mentions=allow), allow


def post_webhook(webhook_url, embeds=None, content=None, wait=True, *,
                 notification_kind=None, severity="info", event_id=None):
    """Post to a webhook. Returns the created message (when wait=True)."""
    decision, content, allow_mentions = _notification_decision(
        webhook_url, content, notification_kind, severity, event_id)
    payload = {}
    if content:
        payload["content"] = content
    if embeds:
        payload["embeds"] = embeds
    payload["allowed_mentions"] = {
        "parse": ["everyone"] if allow_mentions else [],
        "replied_user": False,
    }
    # Discord's silent-message flag prevents a push even when the recipient
    # has the channel set to "All Messages". Critical, policy-approved alerts
    # deliberately omit the flag so their @here mention can notify.
    if not allow_mentions:
        payload["flags"] = SUPPRESS_NOTIFICATIONS_FLAG
    sep = "&" if "?" in webhook_url else "?"
    url = webhook_url + (f"{sep}wait=true" if wait else "")
    r = _request("POST", url, json=payload, timeout=30)
    if r.status_code == 429:
        time.sleep(float(r.json().get("retry_after", 1)) + 0.2)
        r = _request("POST", url, json=payload, timeout=30)
    if r.status_code >= 400:
        raise RuntimeError(f"webhook post -> {r.status_code}: {r.text[:300]}")
    if allow_mentions:
        from notify_gate import record_ping
        record_ping(
            notification_kind,
            severity,
            channel=decision.get("channel"),
            event_id=event_id,
        )
    return r.json() if r.text else None


def post_webhook_file(webhook_url, file_path, content=None, wait=True, *,
                      notification_kind=None, severity="info", event_id=None):
    """Post one local file to a webhook. Requires requests.

    Returns the created message (wait=True), whose attachments[0].url is the
    file's CDN link — usable as a clickable embed url."""
    if not requests:
        raise RuntimeError("requests is required for webhook file uploads")
    import mimetypes
    path = Path(file_path)
    mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    sep = "&" if "?" in webhook_url else "?"
    url = webhook_url + (f"{sep}wait=true" if wait else "")
    decision, content, allow_mentions = _notification_decision(
        webhook_url, content, notification_kind, severity, event_id)
    payload = {
        "content": content or "",
        "allowed_mentions": {
            "parse": ["everyone"] if allow_mentions else [],
            "replied_user": False,
        },
    }
    if not allow_mentions:
        payload["flags"] = SUPPRESS_NOTIFICATIONS_FLAG
    with path.open("rb") as fh:
        files = {"file": (path.name, fh, mime)}
        data = {"payload_json": json.dumps(payload)}
        r = requests.post(url, data=data, files=files, timeout=120)
    if r.status_code == 429:
        time.sleep(float(r.json().get("retry_after", 1)) + 0.2)
        with path.open("rb") as fh:
            files = {"file": (path.name, fh, mime)}
            data = {"payload_json": json.dumps(payload)}
            r = requests.post(url, data=data, files=files, timeout=120)
    if r.status_code >= 400:
        raise RuntimeError(f"webhook file post -> {r.status_code}: {r.text[:300]}")
    if allow_mentions:
        from notify_gate import record_ping
        record_ping(
            notification_kind,
            severity,
            channel=decision.get("channel"),
            event_id=event_id,
        )
    return r.json() if r.text else None


def edit_webhook_message(webhook_url, message_id, embeds):
    url = f"{webhook_url}/messages/{message_id}"
    r = _request("PATCH", url, json={"embeds": embeds}, timeout=30)
    if r.status_code >= 400:
        raise RuntimeError(f"webhook edit -> {r.status_code}: {r.text[:300]}")
    return r.json()


def syslog(message, level="info"):
    """Report an automation event into #logs. Never raises.

    Also mirrors into python logging ("alfred.syslog"), so processes that
    configure a file handler (alfred_bot.py) keep a local crash-diagnosable
    record; in bare scripts with no handlers this is a no-op."""
    try:
        logging.getLogger("alfred.syslog").log(
            {"info": logging.INFO, "warn": logging.WARNING,
             "error": logging.ERROR}.get(level, logging.INFO),
            message)
    except Exception:
        pass
    try:
        hooks = load_json("webhooks.json")
        url = hooks.get("logs")
        if not url:
            return
        icon = {"info": "·", "warn": "⚠", "error": "✖"}.get(level, "·")
        post_webhook(url, content=f"`{time.strftime('%H:%M')}` {icon} {message}", wait=False)
    except Exception:
        pass


def progress_bar(pct, width=10):
    filled = round(pct / 100 * width)
    return "▰" * filled + "▱" * (width - filled)
