# -*- coding: utf-8 -*-
"""Work sync is a ship gate: minutes that touch an open work note must reach it, or be waived.

The vault decides what a meeting does to its work layer (its own rule, `paths.work_rule`);
the engine only lists the open workstreams, deliverables and parts whose `match` phrases
occur in the minutes and blocks `complete` until each cites the minutes or is waived.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

import mm_run as R  # noqa: E402
import mm_state as S  # noqa: E402
import mm_topics as T  # noqa: E402

DOC_NAME = "2026-09-01 verification acme-pilot.md"
STEM = DOC_NAME[:-3]
BODY = """---
date: 2026-09-01
category: verification
tags: []
---

# 개요
- 제목: 9월 보고 착수

## 핵심 논의
- 9월 월간 보고 분석 항목 3개 확정, 초안 `09/15` (고객사)
"""


def _note(kind: str, status: str, match: list[str], body: str = "") -> str:
    lines = ["---", f"type: {kind}", f"status: {status}", "match:"] + [f'  - "{m}"' for m in match]
    return "\n".join(lines + ["---", "# note", "", body])


def run(capsys, *argv):
    code = R.main([str(a) for a in argv])
    out = capsys.readouterr().out
    return code, (json.loads(out) if out.strip() else {})


@pytest.fixture
def world(tmp_path):
    vault = tmp_path / "vault"
    (vault / "ontology").mkdir(parents=True)
    (vault / "meetings").mkdir(parents=True)
    work = vault / "work"
    (work / "streams").mkdir(parents=True)
    (work / "deliverables" / "2026-09 report").mkdir(parents=True)
    (work / "deliverables" / "2026-08 report").mkdir(parents=True)
    (work / "streams" / "monthly report.md").write_text(
        _note("workstream", "active", ["월간 보고"]), encoding="utf-8")
    (work / "deliverables" / "2026-09 report" / "2026-09 report.md").write_text(
        _note("deliverable", "planned", ["9월 월간 보고"],
              "<!-- BEGIN_WORK_AUTO -->\n| [[2026-09-01 verification acme-pilot]] |\n<!-- END_WORK_AUTO -->\n"),
        encoding="utf-8")
    (work / "deliverables" / "2026-08 report" / "2026-08 report.md").write_text(
        _note("deliverable", "delivered", ["월간 보고"]), encoding="utf-8")
    (work / "now.md").write_text("---\ntype: dashboard\n---\n월간 보고\n", encoding="utf-8")
    cfg = tmp_path / "config.yaml"
    cfg.write_text(
        "project: {name: ACME, slug: acme-pilot}\n"
        f'paths: {{vault: "{vault.as_posix()}", vault_meetings_subpath: meetings,'
        ' work_dir: work, work_rule: "rules/work.md"}\n'
        "categories:\n"
        "  verification: {detail_md: true, share_md: false, canvas: false, gmail: false, vault: true}\n"
        "channels:\n  slack_user_id: U0ACMEUSER01\n  slack_bot_dm_id: D0BOTDMCHAN1\n"
        "  vault: {editable: true, readback: exact}\n"
        "runtime: {state_dir: .mm, lease_ttl_min: 30}\n"
        "vault_frontmatter:\n  required: [date, category, tags]\n", encoding="utf-8")
    doc = tmp_path / "drafts" / DOC_NAME
    doc.parent.mkdir(parents=True)
    doc.write_text(BODY, encoding="utf-8")
    return {"vault": vault, "cfg": cfg, "doc": doc,
            "stub": work / "deliverables" / "2026-09 report" / "2026-09 report.md",
            "stream": work / "streams" / "monthly report.md"}


def _ship(capsys, w, *extra):
    return run(capsys, "ship", "--doc", w["doc"], "--config", w["cfg"], "--user-go", *extra)


def _lease(doc):
    idx = S.read_index(doc.parent / ".mm" / "index.json")
    return idx["docs"][next(iter(idx["docs"]))]["lock"]["lease"]


def _items(doc):
    idx = S.read_index(doc.parent / ".mm" / "index.json")
    entry = idx["docs"][next(iter(idx["docs"]))]
    path = doc.parent / ".mm" / "runs" / entry["current_run"] / "manifest.json"
    return json.loads(path.read_text(encoding="utf-8"))["manual_required"]


def test_open_work_notes_the_minutes_touch_block_complete(capsys, world):
    code, out = _ship(capsys, world)
    assert code == 7, out
    pending = out["work_sync"]["pending"]
    # the stub (its generated block's mention is not a citation) and the stream; never the
    # delivered August note, never now.md
    assert sorted(p["topic"] for p in pending) == ["2026-09 report", "monthly report"]
    assert out["work_sync"]["rule"] == "rules/work.md"
    texts = [i["text"] for i in _items(world["doc"])]
    assert all(t.startswith("work-sync[") and "rules/work.md" in t for t in texts)


def test_citing_the_minutes_in_the_note_resolves_it(capsys, world):
    assert _ship(capsys, world)[0] == 7
    lease = _lease(world["doc"])
    for key in ("stub", "stream"):
        note = world[key]
        note.write_text(note.read_text(encoding="utf-8").replace(
            "<!-- BEGIN_WORK_AUTO -->", f"## 진행 기록\n\n- **2026-09-01** [[{STEM}]]: 착수\n\n<!-- BEGIN_WORK_AUTO -->")
            + ("" if key == "stub" else f"\n| [[2026-09 report]] | active | 착수 [[{STEM}]] |\n"),
            encoding="utf-8")
    code, out = _ship(capsys, world, "--already-approved", "--lease", lease)
    assert code == 0, out
    assert out["status"] == "complete"
    assert all(i["done"] for i in _items(world["doc"]))


def test_a_meeting_that_moves_no_work_is_waived(capsys, world):
    assert _ship(capsys, world)[0] == 7
    lease = _lease(world["doc"])
    for item in _items(world["doc"]):
        code, _ = run(capsys, "manual", "--doc", world["doc"], "--config", world["cfg"],
                      "--lease", lease, "--waive", item["id"], "--reason", "noise: 언급만")
        assert code == 0
    code, out = _ship(capsys, world, "--already-approved", "--lease", lease)
    assert code == 0, out


def test_gate_is_off_without_work_dir(capsys, world):
    text = world["cfg"].read_text(encoding="utf-8").replace(' work_dir: work, work_rule: "rules/work.md"', "")
    world["cfg"].write_text(text.replace("meetings,}", "meetings}"), encoding="utf-8")
    code, out = _ship(capsys, world)
    assert code == 0, out


def test_a_stream_whose_deliverable_matched_is_not_listed(world):
    """The deliverable carries the meeting; the stream is listed only for work with no note yet."""
    stub = world["stub"]
    stub.write_text(stub.read_text(encoding="utf-8").replace(
        "match:", 'workstream: "[[monthly report]]"\nmatch:', 1), encoding="utf-8")
    cfg = {"paths": {"vault": str(world["vault"]), "work_dir": "work"}}
    assert [p["topic"] for p in T.unresolved_work(cfg, STEM, BODY)] == ["2026-09 report"]
    # a meeting about the stream that names no open deliverable still lists the stream
    other = BODY.replace("9월 월간 보고", "10월 월간 보고")
    assert [p["topic"] for p in T.unresolved_work(cfg, STEM, other)] == ["monthly report"]


def test_a_missing_work_dir_fails_closed(world):
    cfg = {"paths": {"vault": str(world["vault"]), "work_dir": "nope"}}
    with pytest.raises(S.ConfigError):
        T.unresolved_work(cfg, STEM, BODY)
