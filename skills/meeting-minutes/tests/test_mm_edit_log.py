# -*- coding: utf-8 -*-
"""Draft-v0 capture and draft→approved edit measurement (mm_edit_log + mm_run wiring).

Why: the user hand-edits nearly every draft before approval, and that signal was
lost — the first AI draft was overwritten in place. These rows pin the record
that makes the edit distance measurable per meeting.
"""
from __future__ import annotations

import json
import os
import stat
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

import mm_edit_log as E  # noqa: E402
import mm_run as R  # noqa: E402

DRAFT = """---
date: 2026-12-03
mm_doc_id:
---

# 개요
- 일시: 12/03

## 1. 14번 충전기 시퀀스 오류 (약 30분)
- 현황: 1건 발생
"""

FINAL = """---
date: 2026-12-03
mm_doc_id: d-20261203-abc
---

# 개요
- 일시: 12/03

## 1. B2B 14번 충전기 Sequence Error 1건 (27분)
- 현황: 1건 발생
"""


@pytest.fixture
def doc(tmp_path):
    p = tmp_path / "work" / "2026-12-03 daily x.md"
    p.parent.mkdir(parents=True)
    p.write_text(DRAFT, encoding="utf-8")
    return p


@pytest.fixture
def cfg(tmp_path):
    p = tmp_path / "config.yaml"
    p.write_text(
        "categories:\n"
        "  daily: {detail_md: true, share_md: false, canvas: false, gmail: false, vault: true}\n"
        "channels:\n"
        "  vault: {editable: true}\n"
        "runtime: {state_dir: .mm, lease_ttl_min: 30, retention_days: 90}\n",
        encoding="utf-8",
    )
    return p


def run(capsys, *argv):
    code = R.main([str(a) for a in argv])
    out = capsys.readouterr().out
    return code, (json.loads(out) if out.strip() else {})


def test_capture_draft_first_call_writes_read_only_copy_and_meta(doc):
    state = doc.parent / ".mm"
    result = E.capture_draft(doc, state)
    copy = Path(result["draft_path"])
    assert result["captured"] is True
    assert copy.read_text(encoding="utf-8") == DRAFT
    assert not os.stat(copy).st_mode & stat.S_IWRITE
    meta = json.loads(copy.with_suffix(".json").read_text(encoding="utf-8"))
    assert meta["sha256"] == result["sha256"]
    assert not list(copy.parent.glob("*.tmp*"))


def test_capture_draft_second_call_keeps_the_first_draft(doc):
    state = doc.parent / ".mm"
    first = E.capture_draft(doc, state)
    doc.write_text(FINAL, encoding="utf-8")
    second = E.capture_draft(doc, state)
    assert second["captured"] is False
    assert second["sha256"] == first["sha256"]
    assert Path(first["draft_path"]).read_text(encoding="utf-8") == DRAFT


def test_reset_draft_replaces_read_only_v0(doc):
    state = doc.parent / ".mm"
    E.capture_draft(doc, state)
    doc.write_text(FINAL, encoding="utf-8")
    result = E.reset_draft(doc, state)
    assert result["captured"] is True
    assert Path(result["draft_path"]).read_text(encoding="utf-8") == FINAL


def test_two_docs_in_one_folder_keep_separate_drafts(doc):
    """11/12 had `daily` and `daily_재정리` side by side — one shared v0 mixed them."""
    state = doc.parent / ".mm"
    other = doc.with_name("2026-12-03 daily x_재정리.md")
    other.write_text(FINAL, encoding="utf-8")
    E.capture_draft(doc, state)
    E.capture_draft(other, state)
    assert E.record_edit(state, "r-1", FINAL, other)["similarity"] == 1.0
    assert E.record_edit(state, "r-2", FINAL, doc)["similarity"] < 1.0


def test_measure_edit_identical_body_scores_one():
    m = E.measure_edit(DRAFT, DRAFT)
    assert m["similarity"] == 1.0
    assert m["lines_added"] == 0 and m["lines_removed"] == 0


def test_measure_edit_ignores_frontmatter_only_changes():
    final = DRAFT.replace("mm_doc_id:", "mm_doc_id: d-1")
    assert E.measure_edit(DRAFT, final)["similarity"] == 1.0


def test_measure_edit_strips_frontmatter_without_trailing_newline():
    assert E.measure_edit("---\na: 1\n---", "---\na: 2\n---")["similarity"] == 1.0


def test_measure_edit_reports_heading_rewrites():
    m = E.measure_edit(DRAFT, FINAL)
    assert m["similarity"] < 1.0
    assert m["headings_removed"] == ["## 1. 14번 충전기 시퀀스 오류 (약 30분)"]
    assert m["headings_added"] == ["## 1. B2B 14번 충전기 Sequence Error 1건 (27분)"]


def test_record_edit_without_draft_returns_none(tmp_path):
    assert E.record_edit(tmp_path / ".mm", "r-1", FINAL, tmp_path / "d.md") is None


def test_cli_draft_then_approve_logs_edit_distance(capsys, doc, cfg):
    code, out = run(capsys, "draft", "--doc", doc, "--config", cfg)
    assert code == 0 and out["captured"] is True
    doc.write_text(FINAL, encoding="utf-8")
    code, out = run(capsys, "approve", "--doc", doc, "--config", cfg, "--category", "daily")
    assert code == 0
    edit = out["edit"]
    assert edit["similarity"] < 1.0
    state = doc.parent / ".mm"
    lines = (state / E.EDIT_LOG).read_text(encoding="utf-8").splitlines()
    assert json.loads(lines[0])["doc"] == doc.name
    assert len(lines) == 1 and json.loads(lines[0])["run_id"] == out["run_id"]
    assert (state / "runs" / out["run_id"] / E.EDIT_DIFF).is_file()


def test_cli_approve_without_draft_reports_no_edit(capsys, doc, cfg):
    code, out = run(capsys, "approve", "--doc", doc, "--config", cfg, "--category", "daily")
    assert code == 0
    assert out["edit"] is None


def test_cli_approve_keeps_lease_when_edit_log_fails(capsys, doc, cfg, monkeypatch):
    """Approve has already taken the lease; an edit-log failure must not hide it."""
    def boom(*_a, **_k):
        raise OSError("disk full")
    monkeypatch.setattr(E, "record_edit", boom)
    code, out = run(capsys, "approve", "--doc", doc, "--config", cfg, "--category", "daily")
    assert code == 0
    assert out["lease"] and out["run_id"]
    assert "disk full" in out["edit"]["error"]


def test_cli_draft_reset_replaces_v0(capsys, doc, cfg):
    run(capsys, "draft", "--doc", doc, "--config", cfg)
    doc.write_text(FINAL, encoding="utf-8")
    code, out = run(capsys, "draft", "--doc", doc, "--config", cfg, "--reset")
    assert code == 0 and out["captured"] is True
    assert Path(out["draft_path"]).read_text(encoding="utf-8") == FINAL
