#!/usr/bin/env python3
"""Publish a Slack canvas via Web API (stdlib urllib). Not MCP.

One canvases.create from a disk markdown file, then canvases.access.set + DM,
then files.info ACL. Missing token → exit 2 {ok:false, reason:no_token}.
ACL miss after one create → exit 8, no second create, no URL-as-success.

    python scripts/publish_canvas.py --file <canvas.md> --title <title> \\
        --user-id {{slack_user_id}} [--bot-dm-id {{slack_bot_dm_id}}]
"""
from __future__ import annotations

import argparse
import re
import json
import os
import pathlib
import sys
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import mm_readback  # noqa: E402

SLACK_API = "https://slack.com/api"
HTTP_TIMEOUT = 30
MAX_BODY = 1_048_576  # 1 MiB — fail closed; never split into a second create
EXIT_USAGE = 2
EXIT_BLOCKED = 8
ENV_TOKEN = "SLACK_BOT_TOKEN"
ENV_REL = pathlib.Path(".claude") / "channels" / "slack" / ".env"


def redact(text: str, token: str) -> str:
    if token and token in text:
        return text.replace(token, "[redacted]")
    return text


def env_file_path() -> pathlib.Path:
    return pathlib.Path.home() / ENV_REL


def load_token() -> str | None:
    """Env first, else ~/.claude/channels/slack/.env. Never config.yaml / .claude.json."""
    env = (os.environ.get(ENV_TOKEN) or "").strip()
    if env:
        return env
    path = env_file_path()
    if not path.is_file():
        return None
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if line.startswith(f"{ENV_TOKEN}="):
            value = line.split("=", 1)[1].strip().strip('"').strip("'")
            return value or None
    return None


_DEEP_HEADING = re.compile(r"^(#{4,6})[ \t]+(.*\S)[ \t]*$")
_INDENTED_QUOTE = re.compile(r"^([ \t]+)>(\s?)(.*)$")
_LIST_QUOTE = re.compile(
    r"^([ \t]*)(?:[-*·]|\d+[.)])[ \t]+(\[[ xX]\][ \t]+)?>+[ \t]*(.*)$"
)
_AXIS_ITEM = re.compile(r"^(\d+)\)[ \t]+(.*\S)[ \t]*$")
_BULLET = re.compile(r"^[ \t]*[-*+][ \t]+")
_LIST_MARKER = re.compile(r"^[ \t]*(?:[-*+]|\d+[.)])[ \t]")
_CONTINUATION = re.compile(r"^ +(\S.*)$")


def _bold_heading(title: str) -> str:
    text = title.strip()
    if len(text) >= 4 and text.startswith("**") and text.endswith("**"):
        return text
    return f"**{text}**"


def _plain_bullet(indent: str, box: str, body: str) -> str:
    if box:
        return f"{indent}- {box}{body}".rstrip()
    if body:
        return f"{indent}- {body}".rstrip()
    return f"{indent}-"


def _rewrite_canvas_line(line: str) -> str:
    heading = _DEEP_HEADING.match(line)
    if heading:
        return _bold_heading(heading.group(2))
    indented = _INDENTED_QUOTE.match(line)
    if indented:
        body = indented.group(3)
        return f"- {body}" if body else "-"
    listed = _LIST_QUOTE.match(line)
    if listed:
        return _plain_bullet(listed.group(1), listed.group(2) or "", listed.group(3))
    axis_item = _AXIS_ITEM.match(line)
    if axis_item:
        return f"### {axis_item.group(1)}) {axis_item.group(2)}"
    return line


def _nest_continuation(line: str, bullet_col: int | None) -> tuple[str, int | None]:
    """Indented plain text under a bullet → sibling sub-bullets of that bullet.

    Returns the line and the content column of the last real bullet; the
    column is kept across converted lines so `Q)`/`A)` stay siblings.
    """
    bullet = _BULLET.match(line)
    if bullet:
        return line, len(bullet.group(0))
    cont = _CONTINUATION.match(line)
    if cont and bullet_col is not None and not _LIST_MARKER.match(line):
        return f"{' ' * bullet_col}- {cont.group(1)}", bullet_col
    return line, None


def prepare_markdown(text: str) -> str:
    """Canvas rejects heading depth >= 4 and BlockQuote inside list items.

    `####` and deeper → bold (Slack `canvas_creation_failed`, depth 4,
    2026-09-30). Flatten `>>` → `>`. Demote indented `>` and a list item
    whose body starts with `>`/`>>` to a `- ` bullet. Top-level `>` stays.
    Top-level axis item `1) …` → `###` heading (Slack rejects "bullet within
    numbered list"; a bold paragraph glued onto the previous bullet), and
    indented plain lines (`①…`, `Q)`/`A)`) under a bullet → sub-bullets,
    2026-11-27.
    """
    out = text.replace("\r\n", "\n").replace("\r", "\n")
    while ">>" in out:
        out = out.replace(">>", ">")
    lines: list[str] = []
    bullet_col: int | None = None
    for raw in out.split("\n"):
        line, bullet_col = _nest_continuation(_rewrite_canvas_line(raw), bullet_col)
        lines.append(line)
    return "\n".join(lines)


class _HtmlText(HTMLParser):
    """Strip canvas HTML to text for semantic verify. Never vault-embed the HTML."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip = 0
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag in {"script", "style"}:
            self._skip += 1
        elif tag in {"p", "div", "h1", "h2", "h3", "h4", "h5", "h6",
                     "li", "br", "tr", "section"}:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style"} and self._skip:
            self._skip -= 1
        elif tag in {"p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li"}:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.parts.append(data)


def html_to_text(html: str) -> str:
    parser = _HtmlText()
    parser.feed(html or "")
    parser.close()
    lines = [" ".join(ln.split()) for ln in "".join(parser.parts).splitlines()]
    return "\n".join(ln for ln in lines if ln)


def _ids_from(value) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value] if value.startswith("U") else []
    if isinstance(value, dict):
        out: list[str] = []
        for key in ("user_id", "id", "user"):
            out.extend(_ids_from(value.get(key)))
        return out
    if isinstance(value, (list, tuple)):
        out = []
        for item in value:
            out.extend(_ids_from(item))
        return out
    return out


def access_user_ids_from_file(file_obj: dict) -> list[str]:
    """Live ACL from files.info: dm_mpdm_users_with_file_access + equivalent lists."""
    if not isinstance(file_obj, dict):
        return []
    seen: list[str] = []
    for key in (
        "dm_mpdm_users_with_file_access",
        "editors",
        "users_with_edit_access",
        "users_with_view_access",
    ):
        for uid in _ids_from(file_obj.get(key)):
            if uid not in seen:
                seen.append(uid)
    shares = file_obj.get("shares")
    if isinstance(shares, dict):
        for bucket in shares.values():
            if isinstance(bucket, dict):
                for rows in bucket.values():
                    for uid in _ids_from(rows):
                        if uid not in seen:
                            seen.append(uid)
            else:
                for uid in _ids_from(bucket):
                    if uid not in seen:
                        seen.append(uid)
    return seen


def slack_call(
    token: str,
    method: str,
    payload: dict | None = None,
    *,
    query: dict | None = None,
) -> dict:
    if query is not None:
        url = f"{SLACK_API}/{method}?{urllib.parse.urlencode(query)}"
        data = None
        http_method = "GET"
    else:
        url = f"{SLACK_API}/{method}"
        data = json.dumps(payload or {}, ensure_ascii=False).encode("utf-8")
        http_method = "POST"
    req = urllib.request.Request(url, data=data, method=http_method)
    req.add_header("Authorization", f"Bearer {token}")
    req.add_header("Content-Type", "application/json; charset=utf-8")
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


def slack_download(token: str, url: str) -> bytes:
    req = urllib.request.Request(url)
    req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp:
        return resp.read()


def _emit(payload: dict, human: str, token: str = "") -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stderr.write(redact(human, token) + "\n")


def _fail(reason: str, code: int, token: str = "", **extra) -> int:
    payload = {"ok": False, "reason": reason, **extra}
    for key in ("canvas_id", "url", "dest", "user_ids", "access_user_ids", "openable"):
        payload.setdefault(key, None if key != "user_ids" and key != "access_user_ids" else [])
    if "user_ids" not in extra:
        payload["user_ids"] = extra.get("user_ids") or []
    if "access_user_ids" not in extra:
        payload["access_user_ids"] = extra.get("access_user_ids") or []
    if "openable" not in extra:
        payload["openable"] = False
    if code != 0:
        payload["url"] = None
    _emit(payload, f"publish_canvas {reason}", token)
    return code


def publish(
    *,
    file_path: pathlib.Path,
    title: str,
    user_id: str,
    bot_dm_id: str = "",
    dest: str = "",
    channel_id: str = "",
    user_asked_channel: bool = False,
    readback_out: pathlib.Path | None = None,
    token: str | None = None,
    call=None,
    download=None,
) -> tuple[int, dict]:
    """Create once, share, ACL-check. Returns (exit_code, payload)."""
    call = call or slack_call
    download = download or slack_download
    user_id = (user_id or "").strip()
    dest = (dest or user_id).strip()
    bot_dm_id = (bot_dm_id or "").strip()
    channel_id = (channel_id or "").strip()
    user_ids = [user_id] if user_id else []

    if not token:
        return EXIT_USAGE, {"ok": False, "reason": "no_token", "url": None,
                            "dest": dest, "user_ids": user_ids,
                            "access_user_ids": [], "openable": False,
                            "canvas_id": None}

    # dest must be the user. Empty --bot-dm-id must not let dest=D* (bot DM) through.
    if dest != user_id or dest.startswith("D") or (bot_dm_id and dest == bot_dm_id):
        return EXIT_BLOCKED, {"ok": False, "reason": "bot_dm", "url": None,
                               "dest": dest, "user_ids": user_ids,
                               "access_user_ids": [], "openable": False,
                               "canvas_id": None}

    if dest.startswith("C") and not user_asked_channel:
        return EXIT_BLOCKED, {"ok": False, "reason": "unsolicited_channel",
                               "url": None, "dest": dest, "user_ids": user_ids,
                               "access_user_ids": [], "openable": False,
                               "canvas_id": None}

    if not file_path.is_file():
        return EXIT_USAGE, {"ok": False, "reason": "no_file", "url": None,
                            "dest": dest, "user_ids": user_ids,
                            "access_user_ids": [], "openable": False,
                            "canvas_id": None}

    markdown = prepare_markdown(file_path.read_text(encoding="utf-8-sig"))
    if len(markdown.encode("utf-8")) > MAX_BODY:
        return EXIT_USAGE, {"ok": False, "reason": "body_too_large", "url": None,
                             "dest": dest, "user_ids": user_ids,
                             "access_user_ids": [], "openable": False,
                             "canvas_id": None}

    create_payload: dict = {
        "title": title,
        "document_content": {"type": "markdown", "markdown": markdown},
    }
    if user_asked_channel and channel_id:
        create_payload["channel_id"] = channel_id

    created = call(token, "canvases.create", create_payload)
    if not created.get("ok"):
        err = str(created.get("error") or "create_failed")
        return EXIT_USAGE, {"ok": False, "reason": err, "url": None,
                            "dest": dest, "user_ids": user_ids,
                            "access_user_ids": [], "openable": False,
                            "canvas_id": None}

    canvas_id = str(created.get("canvas_id") or created.get("id") or "").strip()
    base = {
        "canvas_id": canvas_id, "dest": dest, "user_ids": user_ids,
        "access_user_ids": [], "openable": False, "url": None,
    }
    if not canvas_id:
        return EXIT_USAGE, {"ok": False, "reason": "create_failed", **base}

    # One create only. ACL miss later must not call canvases.create again.
    access = call(token, "canvases.access.set", {
        "canvas_id": canvas_id,
        "access_level": "write",
        "user_ids": [user_id],
    })
    if not isinstance(access, dict) or not access.get("ok"):
        return EXIT_BLOCKED, {
            "ok": False, "reason": "access_set_failed", **base,
        }

    info = call(token, "files.info", query={"file": canvas_id})
    file_obj = info.get("file") if isinstance(info, dict) else None
    if not isinstance(file_obj, dict):
        file_obj = {}
    permalink = str(file_obj.get("permalink") or "").strip() or None

    dm_channel = ""
    opened = call(token, "conversations.open", {"users": user_id})
    if opened.get("ok"):
        ch = opened.get("channel") or {}
        dm_channel = str((ch.get("id") if isinstance(ch, dict) else "") or "").strip()
        if dm_channel and permalink:
            call(token, "chat.postMessage", {
                "channel": dm_channel,
                "text": f"{title}\n{permalink}",
            })

    live = call(token, "files.info", query={"file": canvas_id})
    live_file = live.get("file") if isinstance(live, dict) else None
    if not isinstance(live_file, dict):
        live_file = file_obj
    acl = access_user_ids_from_file(live_file)
    permalink = str(live_file.get("permalink") or permalink or "").strip() or None
    openable = bool(user_id and user_id in acl and dm_channel and permalink)
    payload = {
        "ok": openable,
        "canvas_id": canvas_id,
        "url": permalink if openable else None,
        "dest": dest,
        "user_ids": user_ids,
        "access_user_ids": acl,
        "openable": openable,
        "dm_channel": dm_channel or None,
    }
    if not openable:
        payload["reason"] = "user_not_on_acl" if user_id not in acl else "not_openable"
        return EXIT_BLOCKED, payload

    private = str(live_file.get("url_private_download") or "").strip()
    if readback_out and private:
        raw = download(token, private)
        text = html_to_text(raw.decode("utf-8", errors="replace"))
        readback_out.parent.mkdir(parents=True, exist_ok=True)
        readback_out.write_text(text, encoding="utf-8")
        payload["readback_path"] = str(readback_out)
        payload["readback_missing"] = mm_readback.missing_lines(markdown, text)
    return 0, payload


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8")
            except (ValueError, OSError):
                pass
    p = argparse.ArgumentParser(prog="publish_canvas", description=__doc__)
    p.add_argument("--file", required=True, help="canvas.md on disk; never retype Korean")
    p.add_argument("--title", required=True)
    p.add_argument("--user-id", required=True, help="slack_user_id dest (never bot DM)")
    p.add_argument("--bot-dm-id", default="", help="refuse dest equal to this")
    p.add_argument("--dest", default="", help="defaults to --user-id")
    p.add_argument("--channel-id", default="")
    p.add_argument("--user-asked-channel", action="store_true")
    p.add_argument("--readback-out", help="stripped HTML text for mm_run verify")
    args = p.parse_args(argv)
    token = load_token()
    dest = (args.dest or args.user_id).strip()
    user_ids = [args.user_id.strip()] if args.user_id else []
    if not token:
        return _fail("no_token", EXIT_USAGE, dest=dest, user_ids=user_ids)
    try:
        code, payload = publish(
            file_path=pathlib.Path(args.file),
            title=args.title,
            user_id=args.user_id,
            bot_dm_id=args.bot_dm_id,
            dest=args.dest,
            channel_id=args.channel_id,
            user_asked_channel=args.user_asked_channel,
            readback_out=pathlib.Path(args.readback_out) if args.readback_out else None,
            token=token,
        )
    except RuntimeError as exc:
        return _fail("api_error", EXIT_USAGE, token, dest=dest, user_ids=user_ids,
                     detail=redact(str(exc), token)[:200])
    human = "publish_canvas ok" if payload.get("ok") else f"publish_canvas {payload.get('reason')}"
    _emit(payload, human, token)
    return code


if __name__ == "__main__":
    sys.exit(main())
