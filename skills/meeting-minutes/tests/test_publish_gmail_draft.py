# -*- coding: utf-8 -*-
"""Gmail Drafts publisher: one drafts.create, drafts.get confirm, no send."""
from __future__ import annotations

import base64
import json
import sys
from email import policy
from email.parser import BytesParser
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

import publish_gmail_draft as P  # noqa: E402

DRAFT = "r1650321974436598733"
MSG_ID = "18abc000def11111"
TOKEN = "ya29.TEST-SECRET-TOKEN-DO-NOT-LEAK"
HANGUL = "안녕하세요. 가상조직 김가상입니다."
BODY = (
    "subject: [ACME 시범사업] Daily 이슈 회의록 (9/1)\n"
    "to: owner@example.com\n"
    "cc: a@example.com\n"
    "\n"
    "이가상 책임님께\n"
    "\n"
    f"{HANGUL}\n"
    "\n"
    "■ 핵심 논의\n"
    "- 안건 1\n"
    "\n"
    "감사합니다.\n"
    "김가상 드림.\n"
)


class FakeGmail:
    def __init__(self, *, get_ok=True, get_id=None, create_id=DRAFT, post_error=None):
        self.calls: list[tuple] = []
        self.create_id = create_id
        self.message_id = MSG_ID
        self.get_ok = get_ok
        self.get_id = get_id
        self.post_error = post_error
        self.last_raw = None
        self.refresh_calls: list[dict] = []

    def __call__(self, token, method, url, payload=None):
        assert token == TOKEN
        self.calls.append((method, url, payload))
        if method == "POST" and url.rstrip("/").endswith("/drafts"):
            assert payload is not None
            self.last_raw = payload["message"]["raw"]
            if self.post_error:
                raise RuntimeError(self.post_error)
            return {"id": self.create_id, "message": {"id": self.message_id}}
        if method == "GET" and "/drafts/" in url:
            if not self.get_ok:
                raise RuntimeError("http 404 drafts.get")
            gid = self.create_id if self.get_id is None else self.get_id
            return {
                "id": gid,
                "message": {"id": self.message_id, "raw": self.last_raw},
            }
        raise AssertionError(f"unexpected {method} {url}")

    def methods(self):
        return [m for m, _, _ in self.calls]

    def urls(self):
        return [u for _, u, _ in self.calls]


def _md(tmp_path, text=BODY):
    p = tmp_path / "gmail.md"
    p.write_text(text, encoding="utf-8")
    return p


def _keys(payload):
    for key in ("ok", "reason", "draft_id", "message_id", "confirmed",
                "claim_inbox", "url", "readback_path", "eml_path"):
        assert key in payload, f"missing stdout key {key}"


def test_source_is_stdlib_not_googleapiclient_or_send():
    src = (SCRIPTS / "publish_gmail_draft.py").read_text(encoding="utf-8")
    assert "googleapiclient" not in src
    assert "from googleapiclient" not in src
    assert "import googleapiclient" not in src
    assert "drafts.send" not in src
    assert "messages.send" not in src
    assert "config.yaml" not in src
    assert "urllib.request" in src
    assert "users/me/drafts" in src


def test_happy_path_create_once_get_once_claim_inbox(tmp_path):
    gmail = FakeGmail()
    readback = tmp_path / "readback.txt"
    code, payload = P.publish(
        file_path=_md(tmp_path), token=TOKEN, readback_out=readback, call=gmail,
    )
    _keys(payload)
    assert code == 0
    assert payload["ok"] is True
    assert payload["confirmed"] is True
    assert payload["claim_inbox"] is True
    assert payload["draft_id"] == DRAFT
    assert payload["draft_id"] != str(_md(tmp_path))
    assert not str(payload["draft_id"]).endswith((".eml", ".md", ".txt"))
    assert payload["message_id"] == MSG_ID
    assert payload["url"] is None
    assert payload["eml_path"] is None
    assert Path(payload["readback_path"]).read_text(encoding="utf-8")
    assert HANGUL in Path(payload["readback_path"]).read_text(encoding="utf-8")
    assert gmail.methods().count("POST") == 1
    assert gmail.methods().count("GET") == 1
    assert gmail.urls()[0] == "https://gmail.googleapis.com/gmail/v1/" + "users/me/drafts"
    assert f"/drafts/{DRAFT}" in gmail.urls()[1]
    assert "format=raw" in gmail.urls()[1]


def test_create_json_raw_is_ascii_base64url_hangul_only_in_mime(tmp_path):
    gmail = FakeGmail()
    P.publish(file_path=_md(tmp_path), token=TOKEN, call=gmail)
    payload = gmail.calls[0][2]
    dumped = json.dumps(payload, ensure_ascii=True)
    assert dumped.isascii()
    raw = payload["message"]["raw"]
    assert raw.isascii()
    assert HANGUL not in dumped
    assert HANGUL not in raw
    pad = "=" * ((4 - len(raw) % 4) % 4)
    mime = base64.urlsafe_b64decode(raw + pad)
    assert HANGUL.encode("utf-8") in mime
    msg = BytesParser(policy=policy.default).parsebytes(mime)
    body = msg.get_body(preferencelist=("plain",))
    text = body.get_content() if body is not None else ""
    assert HANGUL in text


def test_no_token_exit_2_no_create(tmp_path):
    gmail = FakeGmail()
    code, payload = P.publish(
        file_path=_md(tmp_path), token=None, call=gmail,
    )
    _keys(payload)
    assert code == P.EXIT_USAGE
    assert payload["ok"] is False
    assert payload["reason"] == "no_token"
    assert payload["claim_inbox"] is False
    assert payload["confirmed"] is False
    assert gmail.calls == []


def test_cli_no_token_exit_2_json(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("GMAIL_OAUTH_TOKEN", raising=False)
    monkeypatch.setattr(P, "env_file_path", lambda: tmp_path / "missing.env")
    gmail = FakeGmail()
    monkeypatch.setattr(P, "gmail_http", gmail)
    code = P.main(["--file", str(_md(tmp_path))])
    assert code == P.EXIT_USAGE
    out = json.loads(capsys.readouterr().out)
    _keys(out)
    assert out["reason"] == "no_token"
    assert gmail.calls == []


def test_create_http_error_returns_api_error_no_get(tmp_path):
    """POST RuntimeError must not escape publish(); no GET, no claim."""
    gmail = FakeGmail(post_error="http 401 unauthorized")
    code, payload = P.publish(
        file_path=_md(tmp_path), token=TOKEN, call=gmail,
    )
    _keys(payload)
    assert code == P.EXIT_BLOCKED
    assert payload["ok"] is False
    assert payload["reason"] == "api_error"
    assert payload["claim_inbox"] is False
    assert payload["confirmed"] is False
    assert payload["draft_id"] is None
    assert gmail.methods().count("POST") == 1
    assert gmail.methods().count("GET") == 0


def test_confirm_fail_no_second_create(tmp_path):
    gmail = FakeGmail(get_ok=False)
    code, payload = P.publish(
        file_path=_md(tmp_path), token=TOKEN, call=gmail,
    )
    _keys(payload)
    assert code == P.EXIT_BLOCKED
    assert payload["ok"] is False
    assert payload["confirmed"] is False
    assert payload["claim_inbox"] is False
    assert payload["draft_id"] == DRAFT
    assert gmail.methods().count("POST") == 1
    assert gmail.methods().count("GET") == 1


def test_confirm_id_mismatch_no_second_create(tmp_path):
    gmail = FakeGmail(get_id="r-OTHER-ID")
    code, payload = P.publish(
        file_path=_md(tmp_path), token=TOKEN, call=gmail,
    )
    _keys(payload)
    assert code == P.EXIT_BLOCKED
    assert payload["confirmed"] is False
    assert payload["claim_inbox"] is False
    assert gmail.methods().count("POST") == 1


def test_send_on_argv_usage_exit_2_no_http(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("GMAIL_OAUTH_TOKEN", TOKEN)
    gmail = FakeGmail()
    monkeypatch.setattr(P, "gmail_http", gmail)
    code = P.main(["--file", str(_md(tmp_path)), "--send"])
    assert code == P.EXIT_USAGE
    out = json.loads(capsys.readouterr().out)
    _keys(out)
    assert out["ok"] is False
    assert gmail.calls == []


def test_body_over_1mib_fails_closed_no_create(tmp_path):
    gmail = FakeGmail()
    huge = _md(tmp_path, "subject: x\n\n" + ("가" * (P.MAX_BODY + 10)))
    code, payload = P.publish(file_path=huge, token=TOKEN, call=gmail)
    _keys(payload)
    assert code == P.EXIT_USAGE
    assert payload["reason"] == "body_too_large"
    assert payload["claim_inbox"] is False
    assert gmail.calls == []


def test_cli_happy_writes_readback(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("GMAIL_OAUTH_TOKEN", TOKEN)
    gmail = FakeGmail()
    monkeypatch.setattr(P, "gmail_http", gmail)
    readback = tmp_path / "out.txt"
    code = P.main([
        "--file", str(_md(tmp_path)), "--readback-out", str(readback),
    ])
    assert code == 0
    out = json.loads(capsys.readouterr().out)
    _keys(out)
    assert out["ok"] is True
    assert out["claim_inbox"] is True
    assert out["draft_id"] == DRAFT
    assert readback.is_file()
    assert HANGUL in readback.read_text(encoding="utf-8")
    captured = capsys.readouterr()
    assert TOKEN not in captured.out + captured.err


def test_token_from_dot_env_not_from_config_yaml(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("GMAIL_OAUTH_TOKEN", raising=False)
    env_dir = tmp_path / ".claude" / "channels" / "gmail"
    env_dir.mkdir(parents=True)
    (env_dir / ".env").write_text(f"GMAIL_OAUTH_TOKEN={TOKEN}\n", encoding="utf-8")
    (tmp_path / "config.yaml").write_text("GMAIL_OAUTH_TOKEN: FROM-YAML\n")
    monkeypatch.setattr(P, "env_file_path", lambda: env_dir / ".env")
    gmail = FakeGmail()
    monkeypatch.setattr(P, "gmail_http", gmail)
    code = P.main(["--file", str(_md(tmp_path))])
    assert code == 0
    assert gmail.methods().count("POST") == 1
    captured = capsys.readouterr()
    assert TOKEN not in captured.out + captured.err
    assert "FROM-YAML" not in captured.out
