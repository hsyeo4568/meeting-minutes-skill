# -*- coding: utf-8 -*-
"""Canvas publisher: one Web API create, ACL+openable, no MCP, no Recreate."""
from __future__ import annotations

import json
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

import mm_readback as RB  # noqa: E402
import publish_canvas as P  # noqa: E402

USER = "U0ACMEUSER01"
BOT_DM = "D0BOTDMCHAN1"
BOT_USER = "U0BOTAPP001"
CANVAS = "F0TESTCANVAS"
PERMALINK = "https://example.slack.com/docs/T0FAKE/F0TESTCANVAS"
TOKEN = "TEST-BOT-SECRET-TOKEN-DO-NOT-LEAK"
BODY = "# 정기 회의록\n\n## 핵심 논의\n- 안건 1\n"


class FakeSlack:
    def __init__(self, acl=None, permalink=PERMALINK, create_ok=True, access_ok=True):
        self.calls: list[tuple] = []
        self.acl = acl if acl is not None else [USER]
        self.permalink = permalink
        self.create_ok = create_ok
        self.access_ok = access_ok
        self.downloads: list[str] = []

    def __call__(self, token, method, payload=None, *, query=None):
        assert token == TOKEN
        self.calls.append((method, payload, query))
        if method == "canvases.create":
            if not self.create_ok:
                return {"ok": False, "error": "canvas_creation_failed"}
            return {"ok": True, "canvas_id": CANVAS}
        if method == "conversations.canvases.create":
            raise AssertionError("conversations.canvases.create is banned")
        if method == "canvases.access.set":
            return {"ok": True} if self.access_ok else {"ok": False, "error": "access_denied"}
        if method == "conversations.open":
            return {"ok": True, "channel": {"id": "D0USERDM0001"}}
        if method == "chat.postMessage":
            return {"ok": True, "ts": "1.0"}
        if method == "files.info":
            return {
                "ok": True,
                "file": {
                    "id": CANVAS,
                    "permalink": self.permalink,
                    "url_private_download": "https://files.slack.com/canvas.html",
                    "user": BOT_USER,
                    "dm_mpdm_users_with_file_access": [
                        {"user_id": uid} for uid in self.acl
                    ],
                },
            }
        raise AssertionError(f"unexpected method {method}")

    def download(self, token, url):
        self.downloads.append(url)
        html = (
            "<h1>정기 회의록</h1>"
            "<h2>핵심 논의</h2><div data-section-style='x'><ul><li>안건 1</li></ul></div>"
        )
        return html.encode("utf-8")

    def methods(self):
        return [m for m, _, _ in self.calls]

    def payloads(self, method):
        return [p for m, p, _ in self.calls if m == method]


def _md(tmp_path, text=BODY):
    p = tmp_path / "canvas.md"
    p.write_text(text, encoding="utf-8")
    return p


def test_source_is_stdlib_not_mcp_or_sdk():
    src = (SCRIPTS / "publish_canvas.py").read_text(encoding="utf-8")
    assert "import slack_sdk" not in src
    assert "from slack_sdk" not in src
    assert "create_canvas" not in src
    assert "read_canvas" not in src
    assert "GetDynamicTools" not in src
    assert "conversations.canvases.create" not in src
    assert "canvases.create" in src
    assert "urllib.request" in src


def test_happy_path_one_create_acl_openable(tmp_path):
    slack = FakeSlack()
    code, payload = P.publish(
        file_path=_md(tmp_path), title="정기", user_id=USER, token=TOKEN,
        call=slack, download=slack.download,
    )
    assert code == 0
    assert payload["ok"] is True
    assert payload["canvas_id"] == CANVAS
    assert payload["url"] == PERMALINK
    assert payload["dest"] == USER
    assert payload["user_ids"] == [USER]
    assert USER in payload["access_user_ids"]
    assert payload["openable"] is True
    assert slack.methods().count("canvases.create") == 1
    assert "conversations.canvases.create" not in slack.methods()
    create = slack.payloads("canvases.create")[0]
    assert "channel_id" not in create
    assert create["document_content"]["type"] == "markdown"
    assert "핵심 논의" in create["document_content"]["markdown"]
    access = slack.payloads("canvases.access.set")[0]
    assert access["access_level"] == "write"
    assert access["user_ids"] == [USER]
    opened = slack.payloads("conversations.open")[0]
    assert opened["users"] == USER
    posted = slack.payloads("chat.postMessage")[0]
    assert "정기" in posted["text"] and PERMALINK in posted["text"]


def test_acl_miss_does_not_create_twice(tmp_path):
    slack = FakeSlack(acl=[BOT_USER])
    code, payload = P.publish(
        file_path=_md(tmp_path), title="정기", user_id=USER, token=TOKEN,
        call=slack, download=slack.download,
    )
    assert code == P.EXIT_BLOCKED
    assert payload["ok"] is False
    assert payload["openable"] is False
    assert payload["url"] is None
    assert payload["reason"] == "user_not_on_acl"
    assert slack.methods().count("canvases.create") == 1
    assert slack.methods().count("canvases.access.set") == 1
    assert "conversations.canvases.create" not in slack.methods()


def test_bot_dm_dest_creates_nothing(tmp_path):
    slack = FakeSlack()
    code, payload = P.publish(
        file_path=_md(tmp_path), title="정기", user_id=USER, dest=BOT_DM,
        bot_dm_id=BOT_DM, token=TOKEN, call=slack, download=slack.download,
    )
    assert code == P.EXIT_BLOCKED
    assert payload["reason"] == "bot_dm"
    assert payload["url"] is None
    assert slack.calls == []
    assert slack.methods().count("canvases.create") == 0
    assert "conversations.canvases.create" not in slack.methods()


def test_omit_bot_dm_id_dest_bot_dm_creates_nothing(tmp_path):
    """Doom: dest=bot DM with empty --bot-dm-id must still exit 8, 0 API calls."""
    slack = FakeSlack()
    code, payload = P.publish(
        file_path=_md(tmp_path), title="정기", user_id=USER, dest=BOT_DM,
        token=TOKEN, call=slack, download=slack.download,
    )
    assert code == P.EXIT_BLOCKED
    assert payload["reason"] == "bot_dm"
    assert payload["url"] is None
    assert payload["ok"] is False
    assert slack.calls == []
    assert slack.methods().count("canvases.create") == 0
    assert "conversations.canvases.create" not in slack.methods()


def test_bot_dm_dest_user_asked_channel_creates_nothing(tmp_path):
    slack = FakeSlack()
    code, payload = P.publish(
        file_path=_md(tmp_path), title="정기", user_id=USER, dest=BOT_DM,
        user_asked_channel=True, channel_id="C0MINUTES01",
        token=TOKEN, call=slack, download=slack.download,
    )
    assert code == P.EXIT_BLOCKED
    assert payload["url"] is None
    assert slack.calls == []
    assert slack.methods().count("canvases.create") == 0
    assert "conversations.canvases.create" not in slack.methods()


def test_dest_not_equal_user_id_creates_nothing(tmp_path):
    slack = FakeSlack()
    code, payload = P.publish(
        file_path=_md(tmp_path), title="정기", user_id=USER, dest="U0OTHERUSER1",
        token=TOKEN, call=slack, download=slack.download,
    )
    assert code == P.EXIT_BLOCKED
    assert payload["url"] is None
    assert slack.calls == []


def test_cli_omit_bot_dm_id_dest_bot_dm_exit_8(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("SLACK_BOT_TOKEN", TOKEN)
    slack = FakeSlack()
    monkeypatch.setattr(P, "slack_call", slack)
    code = P.main([
        "--file", str(_md(tmp_path)), "--title", "정기", "--user-id", USER,
        "--dest", BOT_DM,
    ])
    assert code == P.EXIT_BLOCKED
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is False
    assert out["url"] is None
    assert slack.calls == []


def test_skill_documented_argv_refuses_dest_bot_dm(tmp_path, monkeypatch, capsys):
    """SKILL §4 argv (--file --title --user-id --readback-out) still refuses dest=bot DM."""
    skill = Path(__file__).resolve().parent.parent / "SKILL.md"
    share = skill.read_text(encoding="utf-8").split("## 4.")[1].split("## 5.")[0]
    for flag in ("--file", "--title", "--user-id", "--readback-out"):
        assert flag in share, f"SKILL §4 lost documented flag {flag}"
    monkeypatch.setenv("SLACK_BOT_TOKEN", TOKEN)
    slack = FakeSlack()
    monkeypatch.setattr(P, "slack_call", slack)
    monkeypatch.setattr(P, "slack_download", slack.download)
    readback = tmp_path / "readback.txt"
    code = P.main([
        "--file", str(_md(tmp_path)),
        "--title", "정기",
        "--user-id", USER,
        "--readback-out", str(readback),
        "--dest", BOT_DM,
    ])
    assert code == P.EXIT_BLOCKED
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is False
    assert out["url"] is None
    assert slack.calls == []
    assert not readback.exists()


def test_cli_no_token_exit_2_json(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("SLACK_BOT_TOKEN", raising=False)
    monkeypatch.setattr(P, "env_file_path", lambda: tmp_path / "missing.env")
    md = _md(tmp_path)
    code = P.main(["--file", str(md), "--title", "정기", "--user-id", USER])
    assert code == P.EXIT_USAGE
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is False
    assert out["reason"] == "no_token"


def test_token_from_env_not_printed(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("SLACK_BOT_TOKEN", TOKEN)
    slack = FakeSlack()
    monkeypatch.setattr(P, "slack_call", slack)
    monkeypatch.setattr(P, "slack_download", slack.download)
    code = P.main(["--file", str(_md(tmp_path)), "--title", "정기", "--user-id", USER])
    captured = capsys.readouterr()
    assert code == 0
    assert TOKEN not in captured.out
    assert TOKEN not in captured.err


def test_token_from_dot_env_not_from_config_or_claude_json(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("SLACK_BOT_TOKEN", raising=False)
    env_dir = tmp_path / ".claude" / "channels" / "slack"
    env_dir.mkdir(parents=True)
    (env_dir / ".env").write_text(f"SLACK_BOT_TOKEN={TOKEN}\n", encoding="utf-8")
    (tmp_path / "config.yaml").write_text("SLACK_BOT_TOKEN: TEST-BOT-FROM-YAML\n")
    (tmp_path / ".claude.json").write_text('{"SLACK_BOT_TOKEN": "TEST-BOT-FROM-JSON"}')
    (tmp_path / ".claude" / ".claude.json").write_text(
        '{"SLACK_BOT_TOKEN": "TEST-BOT-FROM-CLAUDE-JSON"}'
    )
    monkeypatch.setattr(P, "env_file_path", lambda: env_dir / ".env")
    slack = FakeSlack()
    monkeypatch.setattr(P, "slack_call", slack)
    monkeypatch.setattr(P, "slack_download", slack.download)
    code = P.main(["--file", str(_md(tmp_path)), "--title", "정기", "--user-id", USER])
    assert code == 0
    captured = capsys.readouterr()
    assert TOKEN not in captured.out + captured.err
    assert "TEST-BOT-FROM-YAML" not in captured.out
    assert slack.methods().count("canvases.create") == 1


def test_nested_blockquote_flattened_before_create(tmp_path):
    slack = FakeSlack()
    md = _md(tmp_path, "# t\n>> nested quote\n")
    P.publish(file_path=md, title="t", user_id=USER, token=TOKEN, call=slack)
    markdown = slack.payloads("canvases.create")[0]["document_content"]["markdown"]
    assert ">>" not in markdown
    assert "> nested quote" in markdown


def test_list_nested_blockquote_demoted_before_create(tmp_path):
    """Slack: BlockQuote inside list item → canvas_creation_failed (2026-09-07)."""
    import re
    slack = FakeSlack()
    md = _md(tmp_path, "# t\n- item\n  > nested under list\n  >> from notes\n")
    P.publish(file_path=md, title="t", user_id=USER, token=TOKEN, call=slack)
    markdown = slack.payloads("canvases.create")[0]["document_content"]["markdown"]
    assert re.search(r"^[ \t]+>", markdown, re.M) is None
    assert "> nested under list" not in markdown
    assert "- nested under list" in markdown
    assert "- from notes" in markdown
    assert ">>" not in markdown


def test_prepare_markdown_demotes_indented_gt_keeps_toplevel():
    import re
    out = P.prepare_markdown("- item\n  > foo\n> top\n")
    assert out == "- item\n- foo\n> top\n"
    assert re.search(r"^[ \t]+>", out, re.M) is None


def test_prepare_demotes_h4_and_deeper_to_bold_keeps_h3():
    import re
    out = P.prepare_markdown(
        "### 가상조직\n#### @김가상 매니저\n##### 더 깊음\n###### 끝\n"
    )
    assert "### 가상조직" in out
    assert "**@김가상 매니저**" in out
    assert "**더 깊음**" in out
    assert "**끝**" in out
    assert re.search(r"^#{4,}", out, re.M) is None
    assert P.prepare_markdown(out) == out


def test_prepare_demotes_list_quote_to_bullet_keeps_toplevel():
    import re
    out = P.prepare_markdown(
        "- >> 결정 문장\n- > 한 겹\n- [ ] >> 할 일\n> 최상위 인용\n"
    )
    assert out == "- 결정 문장\n- 한 겹\n- [ ] 할 일\n> 최상위 인용\n"
    assert ">>" not in out
    assert re.search(r"^[ \t]*[-*][ \t]+>", out, re.M) is None


def test_prepare_axis_numbered_item_becomes_h3_keeps_bullets():
    # Slack canvas_creation_failed: "Unsupported list type (bullet) within
    # numbered list" (2026-11-27) — axis `1)` items carry nested `-` bullets.
    # A bold paragraph glued onto the previous bullet as lazy continuation,
    # so the item must become a heading, which always ends the list.
    import re
    out = P.prepare_markdown(
        "## 1. 축\n\n1) 결과 공유\n   - B2B 80%대\n     - 세부\n"
        "2) **요청** 원인\n   - 매핑 오류\n"
    )
    assert "### 1) 결과 공유\n   - B2B 80%대\n     - 세부\n### 2) **요청** 원인" in out
    assert re.search(r"^\d+[.)][ \t]", out, re.M) is None
    assert P.prepare_markdown(out) == out


def test_prepare_indented_continuation_lines_become_nested_bullets():
    # `①…` and `Q)`/`A)` lines indented under a bullet were merged into that
    # bullet's text on the canvas (2026-11-27).
    out = P.prepare_markdown(
        "### 2) 원인\n"
        "   - 가상연:\n   ①SoC 설정\n   ②열적 한계\n"
        "   - 고객사\n     Q) 지연 특성인가?\n     A) 아님\n"
        "   - 다음 항목\n"
    )
    assert out == (
        "### 2) 원인\n"
        "   - 가상연:\n     - ①SoC 설정\n     - ②열적 한계\n"
        "   - 고객사\n     - Q) 지연 특성인가?\n     - A) 아님\n"
        "   - 다음 항목\n"
    )
    assert P.prepare_markdown(out) == out


def test_h4_and_list_quote_not_sent_to_canvas_create(tmp_path):
    import re
    slack = FakeSlack()
    md = _md(
        tmp_path,
        "# t\n### 가상조직\n#### @김가상 매니저\n- >> 결정 문장\n> 최상위 인용\n",
    )
    P.publish(file_path=md, title="t", user_id=USER, token=TOKEN, call=slack)
    markdown = slack.payloads("canvases.create")[0]["document_content"]["markdown"]
    assert "####" not in markdown
    assert "**@김가상 매니저**" in markdown
    assert "### 가상조직" in markdown
    assert "- 결정 문장" in markdown
    assert "> 결정" not in markdown
    assert "> 최상위 인용" in markdown
    assert re.search(r"^#{4,}", markdown, re.M) is None
    assert re.search(r"^[ \t]*[-*][ \t]+>", markdown, re.M) is None


def test_body_over_1mib_fails_closed_no_create(tmp_path):
    slack = FakeSlack()
    huge = _md(tmp_path, "# t\n" + ("a" * (P.MAX_BODY + 10)))
    code, payload = P.publish(
        file_path=huge, title="t", user_id=USER, token=TOKEN, call=slack,
    )
    assert code == P.EXIT_USAGE
    assert payload["reason"] == "body_too_large"
    assert slack.calls == []


def test_channel_id_omitted_unless_user_asked(tmp_path):
    slack = FakeSlack()
    P.publish(
        file_path=_md(tmp_path), title="t", user_id=USER, channel_id="C0MINUTES01",
        user_asked_channel=False, token=TOKEN, call=slack,
    )
    assert "channel_id" not in slack.payloads("canvases.create")[0]


def test_cli_bot_dm_exit_8_no_url(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("SLACK_BOT_TOKEN", TOKEN)
    slack = FakeSlack()
    monkeypatch.setattr(P, "slack_call", slack)
    code = P.main([
        "--file", str(_md(tmp_path)), "--title", "정기", "--user-id", USER,
        "--dest", BOT_DM, "--bot-dm-id", BOT_DM,
    ])
    assert code == P.EXIT_BLOCKED
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is False
    assert out["url"] is None
    assert slack.calls == []


def test_access_set_not_ok_no_url_even_if_acl_has_user(tmp_path):
    """Doom: access.set ok:false while FakeSlack ACL includes USER → still no URL, exit 8."""
    slack = FakeSlack(acl=[USER], access_ok=False)
    code, payload = P.publish(
        file_path=_md(tmp_path), title="정기", user_id=USER, token=TOKEN,
        call=slack, download=slack.download,
    )
    assert code == P.EXIT_BLOCKED
    assert payload["ok"] is False
    assert payload["url"] is None
    assert USER in slack.acl
    assert slack.methods().count("canvases.create") == 1
    assert slack.methods().count("canvases.access.set") == 1
    assert "conversations.canvases.create" not in slack.methods()


# ---------------------------------------------------------------------------
# read-back: stripped HTML text; dropped heading fails semantic verify
# ---------------------------------------------------------------------------

def test_html_to_text_dropped_heading_fails_verify():
    sent = "# 정기 회의록\n\n## 핵심 논의\n- 안건 1\n"
    html_missing = "<h1>정기 회의록</h1><ul><li>안건 1</li></ul>"
    text = P.html_to_text(html_missing)
    missing = RB.missing_lines(sent, text)
    assert any("핵심 논의" in m for m in missing)


def test_html_to_text_keeps_heading_for_verify():
    sent = "# 정기 회의록\n\n## 핵심 논의\n- 안건 1\n"
    html = "<h1>정기 회의록</h1><h2>핵심 논의</h2><ul><li>안건 1</li></ul>"
    assert RB.missing_lines(sent, P.html_to_text(html)) == []


def test_readback_out_is_stripped_text_not_html(tmp_path):
    slack = FakeSlack()
    out = tmp_path / "readback.txt"
    code, payload = P.publish(
        file_path=_md(tmp_path), title="정기", user_id=USER, token=TOKEN,
        readback_out=out, call=slack, download=slack.download,
    )
    assert code == 0
    text = Path(payload["readback_path"]).read_text(encoding="utf-8")
    assert "<h1" not in text
    assert "핵심 논의" in text
    assert payload["readback_missing"] == []


def test_acl_from_dm_mpdm_objects_and_editors():
    file_obj = {
        "dm_mpdm_users_with_file_access": [{"user_id": USER}],
        "editors": [BOT_USER],
    }
    ids = P.access_user_ids_from_file(file_obj)
    assert USER in ids and BOT_USER in ids
