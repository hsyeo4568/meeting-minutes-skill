# -*- coding: utf-8 -*-
"""mm_run ship: --user-go, vault snapshot copy, helper title, no second canvas."""
from __future__ import annotations

import json
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

import mm_run as R  # noqa: E402
import mm_ship as SH  # noqa: E402
import mm_state as S  # noqa: E402

USER = "U0ACMEUSER01"
BOT_DM = "D0BOTDMCHAN1"

SNAP_BODY = """---
date: 2026-09-01
category: report
attendees: []
tags: []
---

# body
- 안건 1
"""


def run(capsys, *argv):
    code = R.main([str(a) for a in argv])
    out = capsys.readouterr().out
    return code, (json.loads(out) if out.strip() else {})


def _cfg_text(tmp_path, *, canvas=False, gmail=False, category="verification"):
    vault = tmp_path / "vault"
    (vault / "meetings").mkdir(parents=True, exist_ok=True)
    return (
        "project: {name: ACME 시범사업, slug: acme-pilot}\n"
        f'paths: {{vault: "{vault.as_posix()}", vault_meetings_subpath: meetings}}\n'
        "categories:\n"
        f"  {category}: {{detail_md: true, share_md: false, canvas: {str(canvas).lower()}, "
        f"gmail: {str(gmail).lower()}, vault: true}}\n"
        "  report: {canvas: true, gmail: false, vault: true}\n"
        "  daily: {canvas: true, gmail: true, vault: true}\n"
        "channels:\n"
        f"  slack_user_id: {USER}\n"
        f"  slack_bot_dm_id: {BOT_DM}\n"
        "  canvas: {editable: false, readback: semantic}\n"
        "  gmail: {editable: true, readback: semantic}\n"
        "  vault: {editable: true, readback: exact}\n"
        "runtime: {state_dir: .mm, lease_ttl_min: 30}\n"
        "vault_frontmatter:\n"
        "  required: [date, category, attendees, tags]\n"
    ), vault


def write_doc(tmp_path, name, body=SNAP_BODY):
    p = tmp_path / "work" / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(body, encoding="utf-8")
    return p


def snapshot_of(doc):
    idx = S.read_index(doc.parent / ".mm" / "index.json")
    doc_id = next(iter(idx["docs"]))
    run_id = idx["docs"][doc_id]["current_run"]
    return doc.parent / ".mm" / "runs" / run_id / "source.md"


def test_ship_without_user_go_exits_2(capsys, tmp_path):
    text, _vault = _cfg_text(tmp_path, canvas=False, gmail=False)
    cfg = tmp_path / "config.yaml"
    cfg.write_text(text, encoding="utf-8")
    doc = write_doc(tmp_path, "2026-09-01 verification acme-pilot.md")
    code, out = run(capsys, "ship", "--doc", doc, "--config", cfg)
    assert code == 2
    assert out.get("ok") is not True


def test_ship_user_go_copies_snapshot_bytes_to_vault_dest(capsys, tmp_path):
    text, vault = _cfg_text(tmp_path, canvas=False, gmail=False)
    cfg = tmp_path / "config.yaml"
    cfg.write_text(text, encoding="utf-8")
    doc = write_doc(tmp_path, "2026-09-01 verification acme-pilot.md")
    code, out = run(capsys, "ship", "--doc", doc, "--config", cfg, "--user-go")
    assert code == 0, out
    dest = Path(out["vault_dest"])
    assert dest == vault / "meetings" / "2026-09-01 verification acme-pilot.md"
    snap = snapshot_of(doc)
    assert dest.read_bytes() == snap.read_bytes()
    assert out["status"] == "complete"
    assert out["ok"] is True


def test_ship_passes_helper_canvas_title_not_english_id(monkeypatch, capsys, tmp_path):
    text, _vault = _cfg_text(tmp_path, canvas=True, gmail=False, category="report")
    cfg = tmp_path / "config.yaml"
    cfg.write_text(text, encoding="utf-8")
    doc = write_doc(tmp_path, "2026-09-01 report acme-pilot.md")
    seen = []

    def fake_publish(**kw):
        seen.append(kw)
        out = Path(kw["readback_out"])
        body = Path(kw["file"]).read_text(encoding="utf-8")
        out.write_text(body, encoding="utf-8")
        return 0, {
            "ok": True,
            "canvas_id": "F0TEST",
            "url": "https://slack.example/canvas",
            "dest": USER,
            "user_ids": [USER],
            "access_user_ids": [USER],
            "openable": True,
        }

    monkeypatch.setattr(SH, "publish_canvas_once", fake_publish)
    code, out = run(capsys, "ship", "--doc", doc, "--config", cfg, "--user-go")
    assert code == 0, out
    assert seen, "publish_canvas_once must run once"
    assert len(seen) == 1
    title = seen[0]["title"]
    assert title == "ACME 시범사업 운영 리포트 (9/1)"
    assert "report 회의록" not in title
    assert out["canvas_title"] == title


def test_ship_hash_mismatch_does_not_publish_again(monkeypatch, capsys, tmp_path):
    text, _vault = _cfg_text(tmp_path, canvas=True, gmail=False, category="report")
    cfg = tmp_path / "config.yaml"
    cfg.write_text(text, encoding="utf-8")
    doc = write_doc(tmp_path, "2026-09-01 report acme-pilot.md")
    code, approved = run(
        capsys, "approve", "--doc", doc, "--config", cfg, "--category", "report")
    assert code == 0, approved
    lease = approved["lease"]
    assert run(capsys, "gate", "--doc", doc, "--lease", lease, "--artifact", "canvas")[0] == 0
    rendered = doc.parent / "rendered_canvas.md"
    rendered.write_bytes(b"# canvas\n- x\n")
    rec = run(
        capsys, "record", "--doc", doc, "--lease", lease, "--artifact", "canvas",
        "--id", "F0EXISTING", "--body-file", rendered, "--dest", USER, "--user-ids", USER)
    assert rec[0] == 0, rec[1]

    calls = []

    def fake_publish(**kw):
        calls.append(kw)
        return 0, {"ok": True, "canvas_id": "F0NEW", "openable": True,
                   "url": "https://x", "dest": USER, "user_ids": [USER],
                   "access_user_ids": [USER]}

    monkeypatch.setattr(SH, "publish_canvas_once", fake_publish)
    doc.write_text(SNAP_BODY.replace("안건 1", "안건 1 수정"), encoding="utf-8")
    code, out = run(
        capsys, "ship", "--doc", doc, "--config", cfg, "--user-go",
        "--already-approved", "--lease", lease)
    assert code == 3
    assert calls == []
    assert out.get("ok") is not True


def _lease_of(doc):
    idx = S.read_index(doc.parent / ".mm" / "index.json")
    doc_id = next(iter(idx["docs"]))
    return idx["docs"][doc_id]["lock"]["lease"]


def _manifest_of(doc):
    idx = S.read_index(doc.parent / ".mm" / "index.json")
    doc_id = next(iter(idx["docs"]))
    run_id = idx["docs"][doc_id]["current_run"]
    return json.loads(
        (doc.parent / ".mm" / "runs" / run_id / "manifest.json").read_text(
            encoding="utf-8"))


def _ok_canvas(**kw):
    out = Path(kw["readback_out"])
    body = Path(kw["file"]).read_text(encoding="utf-8")
    out.write_text(body, encoding="utf-8")
    return 0, {
        "ok": True,
        "canvas_id": "F0TEST",
        "url": "https://slack.example/canvas",
        "dest": USER,
        "user_ids": [USER],
        "access_user_ids": [USER],
        "openable": True,
    }


def _no_token_gmail(**kw):
    return 2, {
        "ok": False,
        "reason": "no_token",
        "draft_id": None,
        "message_id": None,
        "confirmed": False,
        "claim_inbox": False,
        "url": None,
        "readback_path": None,
        "eml_path": None,
    }


def test_ship_daily_gmail_file_fallback_does_not_complete(monkeypatch, capsys, tmp_path):
    text, _vault = _cfg_text(tmp_path, canvas=True, gmail=True, category="daily")
    cfg = tmp_path / "config.yaml"
    cfg.write_text(text, encoding="utf-8")
    doc = write_doc(tmp_path, "2026-09-01 daily acme-pilot.md")
    monkeypatch.setattr(SH, "publish_canvas_once", _ok_canvas)
    monkeypatch.setattr(SH, "publish_gmail_draft_once", _no_token_gmail)
    code, out = run(capsys, "ship", "--doc", doc, "--config", cfg, "--user-go")
    assert code != 0
    assert out.get("ok") is not True
    assert out.get("status") != "complete"
    assert out.get("claim_inbox") is not True
    assert out.get("eml_path")
    assert Path(out["eml_path"]).is_file()
    assert Path(out["eml_path"]).suffix == ".eml"
    man = _manifest_of(doc)
    assert man["status"] != "complete"
    gmail = man["artifacts"]["gmail"]
    assert gmail["status"] != "readback_verified"
    assert any(i.get("blocking") and not i.get("done") for i in man["manual_required"])


def test_ship_openable_false_records_id_retry_does_not_create(
        monkeypatch, capsys, tmp_path):
    text, _vault = _cfg_text(tmp_path, canvas=True, gmail=False, category="report")
    cfg = tmp_path / "config.yaml"
    cfg.write_text(text, encoding="utf-8")
    doc = write_doc(tmp_path, "2026-09-01 report acme-pilot.md")
    calls = []

    def fake_publish(**kw):
        calls.append(kw)
        return 0, {
            "ok": False,
            "canvas_id": "F0CLOSED",
            "openable": False,
            "reason": "user_not_on_acl",
            "url": "https://slack.example/should-not-claim",
            "dest": USER,
            "user_ids": [USER],
            "access_user_ids": [],
        }

    monkeypatch.setattr(SH, "publish_canvas_once", fake_publish)
    code, out = run(capsys, "ship", "--doc", doc, "--config", cfg, "--user-go")
    assert code != 0
    assert out.get("ok") is not True
    canvas = out.get("canvas") or {}
    assert canvas.get("openable") is False
    assert canvas.get("canvas_id") == "F0CLOSED"
    assert canvas.get("url") in (None, "")
    assert len(calls) == 1
    man = _manifest_of(doc)
    assert man["artifacts"]["canvas"]["external_id"] == "F0CLOSED"
    assert man["artifacts"]["canvas"]["status"] != "readback_verified"
    first_n = len(calls)
    lease = _lease_of(doc)
    code2, out2 = run(
        capsys, "ship", "--doc", doc, "--config", cfg, "--user-go",
        "--already-approved", "--lease", lease)
    assert code2 != 0
    assert (out2.get("canvas") or {}).get("openable") is not True
    assert len(calls) - first_n == 0, "retry must not call publish_canvas_once"


DRAFT = "r1650321974436598733"


def _ok_gmail(**kw):
    out = Path(kw["readback_out"])
    body = Path(kw["file"]).read_text(encoding="utf-8")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(body, encoding="utf-8")
    return 0, {
        "ok": True,
        "reason": None,
        "draft_id": DRAFT,
        "message_id": "msg-test-001",
        "confirmed": True,
        "claim_inbox": True,
        "url": None,
        "readback_path": str(out),
        "eml_path": None,
    }


def test_ship_daily_gmail_confirmed_draft_completes(monkeypatch, capsys, tmp_path):
    text, _vault = _cfg_text(tmp_path, canvas=True, gmail=True, category="daily")
    cfg = tmp_path / "config.yaml"
    cfg.write_text(text, encoding="utf-8")
    doc = write_doc(tmp_path, "2026-09-01 daily acme-pilot.md")
    seen = []

    def spy(**kw):
        seen.append(kw)
        return _ok_gmail(**kw)

    monkeypatch.setattr(SH, "publish_canvas_once", _ok_canvas)
    monkeypatch.setattr(SH, "publish_gmail_draft_once", spy)
    code, out = run(capsys, "ship", "--doc", doc, "--config", cfg, "--user-go")
    assert code == 0, out
    assert out.get("ok") is True
    assert out.get("status") == "complete"
    assert out.get("claim_inbox") is True
    gmail = out.get("gmail") or {}
    assert gmail.get("draft_id") == DRAFT
    assert gmail.get("claim_inbox") is True
    assert len(seen) == 1
    man = _manifest_of(doc)
    rec_id = man["artifacts"]["gmail"]["external_id"]
    assert rec_id == DRAFT
    assert not str(rec_id).endswith((".eml", ".md", ".txt"))
    assert man["artifacts"]["gmail"]["status"] == "readback_verified"


def _fail_gmail(*, reason, code):
    def spy(**kw):
        return code, {
            "ok": False,
            "reason": reason,
            "draft_id": None,
            "message_id": None,
            "confirmed": False,
            "claim_inbox": False,
            "url": None,
            "readback_path": None,
            "eml_path": None,
        }
    return spy


def test_ship_gmail_body_too_large_does_not_file_fallback(
        monkeypatch, capsys, tmp_path):
    text, _vault = _cfg_text(tmp_path, canvas=True, gmail=True, category="daily")
    cfg = tmp_path / "config.yaml"
    cfg.write_text(text, encoding="utf-8")
    doc = write_doc(tmp_path, "2026-09-01 daily acme-pilot.md")
    monkeypatch.setattr(SH, "publish_canvas_once", _ok_canvas)
    monkeypatch.setattr(SH, "publish_gmail_draft_once",
                        _fail_gmail(reason="body_too_large", code=2))
    code, out = run(capsys, "ship", "--doc", doc, "--config", cfg, "--user-go")
    assert code != 0
    assert out.get("ok") is not True
    assert out.get("status") != "complete"
    assert out.get("claim_inbox") is not True
    assert not out.get("eml_path")
    gmail = out.get("gmail") or {}
    assert gmail.get("file_fallback") is not True
    assert gmail.get("reason") == "body_too_large"
    assert gmail.get("claim_inbox") is not True
    man = _manifest_of(doc)
    assert man["status"] != "complete"


def test_ship_gmail_api_error_does_not_file_fallback(
        monkeypatch, capsys, tmp_path):
    text, _vault = _cfg_text(tmp_path, canvas=True, gmail=True, category="daily")
    cfg = tmp_path / "config.yaml"
    cfg.write_text(text, encoding="utf-8")
    doc = write_doc(tmp_path, "2026-09-01 daily acme-pilot.md")
    monkeypatch.setattr(SH, "publish_canvas_once", _ok_canvas)
    monkeypatch.setattr(SH, "publish_gmail_draft_once",
                        _fail_gmail(reason="api_error", code=8))
    code, out = run(capsys, "ship", "--doc", doc, "--config", cfg, "--user-go")
    assert code != 0
    assert out.get("ok") is not True
    assert out.get("status") != "complete"
    assert out.get("claim_inbox") is not True
    assert not out.get("eml_path")
    gmail = out.get("gmail") or {}
    assert gmail.get("file_fallback") is not True
    assert gmail.get("reason") == "api_error"
    assert gmail.get("claim_inbox") is not True
    man = _manifest_of(doc)
    assert man["status"] != "complete"


def test_publish_gmail_draft_once_runtimeerror_returns_payload(monkeypatch, tmp_path):
    """once() must not let RuntimeError escape to ship (ship catches MmError only)."""
    def boom(**_kw):
        raise RuntimeError("http 401 unauthorized")

    monkeypatch.setattr(SH.PG, "publish", boom)
    monkeypatch.setattr(SH.PG, "load_token", lambda: "tok")
    md = tmp_path / "gmail.md"
    md.write_text("subject: x\n\nbody\n", encoding="utf-8")
    code, payload = SH.publish_gmail_draft_once(
        file=str(md), readback_out=str(tmp_path / "rb.txt"),
    )
    assert code == 8
    assert payload["reason"] == "api_error"
    assert payload["claim_inbox"] is False
    assert payload["confirmed"] is False
    assert payload["draft_id"] is None
    assert payload["ok"] is False


def test_ship_gmail_confirm_fail_records_id_retry_does_not_create(
        monkeypatch, capsys, tmp_path):
    text, _vault = _cfg_text(tmp_path, canvas=True, gmail=True, category="daily")
    cfg = tmp_path / "config.yaml"
    cfg.write_text(text, encoding="utf-8")
    doc = write_doc(tmp_path, "2026-09-01 daily acme-pilot.md")
    calls = []

    def spy(**kw):
        calls.append(kw)
        return 8, {
            "ok": False,
            "reason": "confirm_failed",
            "draft_id": "D1",
            "message_id": "msg-d1",
            "confirmed": False,
            "claim_inbox": False,
            "url": None,
            "readback_path": None,
            "eml_path": None,
        }

    monkeypatch.setattr(SH, "publish_canvas_once", _ok_canvas)
    monkeypatch.setattr(SH, "publish_gmail_draft_once", spy)
    code, out = run(capsys, "ship", "--doc", doc, "--config", cfg, "--user-go")
    assert code == 8
    assert out.get("ok") is not True
    assert out.get("status") != "complete"
    assert out.get("claim_inbox") is not True
    gmail = out.get("gmail") or {}
    assert gmail.get("draft_id") == "D1"
    assert gmail.get("confirmed") is False
    assert len(calls) == 1
    man = _manifest_of(doc)
    assert man["artifacts"]["gmail"]["external_id"] == "D1"
    assert man["artifacts"]["gmail"]["status"] != "readback_verified"
    first_n = len(calls)
    lease = _lease_of(doc)
    code2, out2 = run(
        capsys, "ship", "--doc", doc, "--config", cfg, "--user-go",
        "--already-approved", "--lease", lease)
    assert code2 == 8
    assert (out2.get("gmail") or {}).get("confirmed") is not True
    assert len(calls) - first_n == 0, "retry must not call publish_gmail_draft_once"
