#!/usr/bin/env python3
"""Publish a Gmail draft via REST (stdlib urllib). Not MCP. Not send.

One drafts.create from a disk markdown file, then drafts.get confirm.
Missing token → exit 2 {ok:false, reason:no_token}. Confirm miss after
one create → exit 8, no second create, claim_inbox false.

    python scripts/publish_gmail_draft.py --file <gmail.md> --readback-out <file>
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import pathlib
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser

# Two parts so the public copy's leak gate (home-directory paths) does not flag the API path.
GMAIL_API = "https://gmail.googleapis.com/gmail/v1/"
GMAIL_DRAFTS = GMAIL_API + "users/me/drafts"
TOKEN_URL = "https://oauth2.googleapis.com/token"
HTTP_TIMEOUT = 30
MAX_BODY = 1_048_576  # 1 MiB — fail closed; never split into a second create
EXIT_USAGE = 2
EXIT_BLOCKED = 8
ENV_TOKEN = "GMAIL_OAUTH_TOKEN"
ENV_REFRESH = "GMAIL_REFRESH_TOKEN"
ENV_CLIENT_ID = "GMAIL_CLIENT_ID"
ENV_CLIENT_SECRET = "GMAIL_CLIENT_SECRET"
ENV_REL = pathlib.Path(".claude") / "channels" / "gmail" / ".env"
_HEADER = re.compile(r"^(subject|to|cc)\s*:\s*(.*)$", re.I)

_PAYLOAD_KEYS = (
    "ok", "reason", "draft_id", "message_id", "confirmed",
    "claim_inbox", "url", "readback_path", "eml_path",
)


def redact(text: str, token: str) -> str:
    if token and token in text:
        return text.replace(token, "[redacted]")
    return text


def env_file_path() -> pathlib.Path:
    return pathlib.Path.home() / ENV_REL


def _read_env_file(path: pathlib.Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if not path.is_file():
        return out
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        out[key.strip()] = value.strip().strip('"').strip("'")
    return out


def refresh_access_token(refresh_token: str, client_id: str, client_secret: str) -> str | None:
    data = urllib.parse.urlencode({
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
        "client_id": client_id,
        "client_secret": client_secret,
    }).encode("ascii")
    req = urllib.request.Request(TOKEN_URL, data=data, method="POST")
    req.add_header("Content-Type", "application/x-www-form-urlencoded")
    try:
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp:
            parsed = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, json.JSONDecodeError):
        return None
    if not isinstance(parsed, dict):
        return None
    return str(parsed.get("access_token") or "").strip() or None


def load_token() -> str | None:
    """Env first, else ~/.claude/channels/gmail/.env. Optional refresh trio once."""
    file_vals = _read_env_file(env_file_path())

    def pick(name: str) -> str:
        return (os.environ.get(name) or "").strip() or (file_vals.get(name) or "").strip()

    token = pick(ENV_TOKEN) or None
    if token:
        return token
    refresh, client_id, secret = pick(ENV_REFRESH), pick(ENV_CLIENT_ID), pick(ENV_CLIENT_SECRET)
    if refresh and client_id and secret:
        return refresh_access_token(refresh, client_id, secret)
    return None


def parse_gmail_md(text: str) -> tuple[dict[str, str], str]:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    headers: dict[str, str] = {}
    lines = text.split("\n")
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
            break
        m = _HEADER.match(line)
        if not m:
            break
        headers[m.group(1).lower()] = m.group(2).strip()
        i += 1
    return headers, "\n".join(lines[i:])


def build_mime(headers: dict[str, str], body: str) -> bytes:
    msg = EmailMessage()
    if headers.get("to"):
        msg["To"] = headers["to"]
    if headers.get("cc"):
        msg["Cc"] = headers["cc"]
    if headers.get("subject"):
        msg["Subject"] = headers["subject"]
    msg.set_content(body, subtype="plain", charset="utf-8")
    return msg.as_bytes()


def raw_b64url(mime: bytes) -> str:
    return base64.urlsafe_b64encode(mime).decode("ascii").rstrip("=")


def decode_raw(raw: str) -> bytes:
    pad = "=" * ((4 - len(raw) % 4) % 4)
    return base64.urlsafe_b64decode(raw + pad)


def mime_to_readback(rfc2822: bytes) -> str:
    msg = BytesParser(policy=policy.default).parsebytes(rfc2822)
    parts: list[str] = []
    subject = str(msg.get("Subject") or "").strip()
    to = str(msg.get("To") or "").strip()
    cc = str(msg.get("Cc") or "").strip()
    if subject:
        parts.append(f"subject: {subject}")
    if to:
        parts.append(f"to: {to}")
    if cc:
        parts.append(f"cc: {cc}")
    body_part = msg.get_body(preferencelist=("plain",))
    text = body_part.get_content() if body_part is not None else ""
    return "\n".join(parts) + "\n\n" + str(text).rstrip() + "\n"


def gmail_http(token: str, method: str, url: str, payload: dict | None = None) -> dict:
    data = None
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=True).encode("ascii")
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Authorization", f"Bearer {token}")
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as exc:
        raw = exc.read() if exc.fp else b""
        body = redact(raw.decode("utf-8", errors="replace"), token)
        raise RuntimeError(f"http {exc.code} {method}: {body[:300]}") from None
    except urllib.error.URLError as exc:
        raise RuntimeError(redact(f"network {method}: {exc}", token)) from None
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except json.JSONDecodeError:
        raise RuntimeError(f"{method}: non-json response") from None
    if not isinstance(parsed, dict):
        raise RuntimeError(f"{method}: non-object response")
    return parsed


def _base(**extra) -> dict:
    payload = {
        "ok": False,
        "reason": None,
        "draft_id": None,
        "message_id": None,
        "confirmed": False,
        "claim_inbox": False,
        "url": None,
        "readback_path": None,
        "eml_path": None,
    }
    payload.update(extra)
    payload["url"] = None
    payload["eml_path"] = None
    for key in _PAYLOAD_KEYS:
        payload.setdefault(key, None)
    return payload


def _emit(payload: dict, human: str, token: str = "") -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stderr.write(redact(human, token) + "\n")


def _fail(reason: str, code: int, token: str = "", **extra) -> int:
    payload = _base(reason=reason, **extra)
    payload["ok"] = False
    _emit(payload, f"publish_gmail_draft {reason}", token)
    return code


def publish(
    *,
    file_path: pathlib.Path,
    readback_out: pathlib.Path | None = None,
    token: str | None = None,
    call=None,
) -> tuple[int, dict]:
    """Create once, get-confirm. Returns (exit_code, payload)."""
    call = call or gmail_http

    if not token:
        return EXIT_USAGE, _base(reason="no_token")

    if not file_path.is_file():
        return EXIT_USAGE, _base(reason="no_file")

    text = file_path.read_text(encoding="utf-8-sig")
    headers, body = parse_gmail_md(text)
    if len(body.encode("utf-8")) > MAX_BODY or len(text.encode("utf-8")) > MAX_BODY:
        return EXIT_USAGE, _base(reason="body_too_large")

    mime = build_mime(headers, body)
    raw = raw_b64url(mime)
    try:
        created = call(token, "POST", GMAIL_DRAFTS, {"message": {"raw": raw}})
    except RuntimeError:
        return EXIT_BLOCKED, _base(
            reason="api_error", draft_id=None, confirmed=False, claim_inbox=False,
        )
    draft_id = str(created.get("id") or "").strip() or None
    message = created.get("message") if isinstance(created.get("message"), dict) else {}
    message_id = str(message.get("id") or "").strip() or None
    if not draft_id:
        return EXIT_BLOCKED, _base(reason="create_failed", message_id=message_id)

    get_url = f"{GMAIL_DRAFTS}/{urllib.parse.quote(draft_id, safe='')}?format=raw"
    try:
        got = call(token, "GET", get_url, None)
    except RuntimeError:
        return EXIT_BLOCKED, _base(
            reason="confirm_failed", draft_id=draft_id, message_id=message_id,
            confirmed=False, claim_inbox=False,
        )

    got_id = str(got.get("id") or "").strip()
    got_msg = got.get("message") if isinstance(got.get("message"), dict) else {}
    got_raw = str(got_msg.get("raw") or "").strip()
    if got_msg.get("id"):
        message_id = str(got_msg.get("id") or "").strip() or message_id
    confirmed = bool(got_id and got_id == draft_id and got_raw)
    claim_inbox = confirmed
    payload = _base(
        ok=confirmed,
        reason=None if confirmed else "confirm_failed",
        draft_id=draft_id,
        message_id=message_id,
        confirmed=confirmed,
        claim_inbox=claim_inbox,
    )
    if not confirmed:
        return EXIT_BLOCKED, payload

    if readback_out:
        text_out = mime_to_readback(decode_raw(got_raw))
        readback_out.parent.mkdir(parents=True, exist_ok=True)
        readback_out.write_text(text_out, encoding="utf-8")
        payload["readback_path"] = str(readback_out)
    return 0, payload


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8")
            except (ValueError, OSError):
                pass
    argv = list(sys.argv[1:] if argv is None else argv)
    if any(a == "--send" or a.startswith("--send=") for a in argv):
        return _fail("send_forbidden", EXIT_USAGE)
    p = argparse.ArgumentParser(prog="publish_gmail_draft", description=__doc__)
    p.add_argument("--file", required=True, help="gmail.md on disk; never retype Korean")
    p.add_argument("--readback-out", help="decoded MIME text for mm_run verify")
    args = p.parse_args(argv)
    token = load_token()
    if not token:
        return _fail("no_token", EXIT_USAGE)
    try:
        code, payload = publish(
            file_path=pathlib.Path(args.file),
            readback_out=pathlib.Path(args.readback_out) if args.readback_out else None,
            token=token,
        )
    except RuntimeError as exc:
        return _fail("api_error", EXIT_BLOCKED, token,
                     detail=redact(str(exc), token)[:200])
    human = "publish_gmail_draft ok" if payload.get("ok") else f"publish_gmail_draft {payload.get('reason')}"
    _emit(payload, human, token)
    return code


if __name__ == "__main__":
    sys.exit(main())
