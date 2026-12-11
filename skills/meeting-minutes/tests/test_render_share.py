# -*- coding: utf-8 -*-
"""render-share: mechanical canvas/gmail from the snapshot. No LLM, no MCP."""
from __future__ import annotations

import inspect
import json
import pathlib
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

import mm_run as R  # noqa: E402
import mm_state as S  # noqa: E402

RICH = """---
date: 2026-08-27
attendees: [A, B]
---

# Daily 이슈 회의록 (8/27)

- 일시: 2026-08-27
- 참석: A, B

## 이전 회의 연계
- 이월 이슈

## 전일 정기회의(8/12) 연계 맥락
- 전일 이월

## 정기회의(7/29) 연계 맥락
- 정기 이월

## 핵심 논의

## 1. 네트워크 이슈 (담당)
- 원인 분석
>> 이전 발언 인용
- 금일 미언급 항목은 스킵

## 2. 일정 조율
- 다음 주 미팅

## Action Items
### 샘플사
- [ ] 후속 조치

## 일정
- 2026-09-01 점검
"""

FORBIDDEN_SHARE_READS = {
    "contacts.md",
    "domain-glossary.md",
    "writing-principles.md",
    "conventions-publish.md",
}


def run(capsys, *argv):
    code = R.main([str(a) for a in argv])
    out = capsys.readouterr().out
    return code, (json.loads(out) if out.strip() else {})


@pytest.fixture
def doc(tmp_path):
    p = tmp_path / "work" / "260827_데일리이슈.md"
    p.parent.mkdir(parents=True)
    p.write_text(RICH, encoding="utf-8")
    return p


@pytest.fixture
def cfg(tmp_path):
    p = tmp_path / "config.yaml"
    p.write_text(
        "identity: {me: 김가상, org: 가상조직}\n"
        "project: {name: ACME 시범사업}\n"
        "categories:\n"
        "  daily: {detail_md: true, share_md: false, canvas: true, gmail: true, vault: true}\n"
        "channels:\n"
        "  canvas: {editable: false, readback: semantic}\n"
        "  gmail: {editable: true}\n"
        "  vault: {editable: true}\n"
        "runtime: {state_dir: .mm, lease_ttl_min: 30, retention_days: 90}\n",
        encoding="utf-8",
    )
    return p


def approve(capsys, doc, cfg):
    code, out = run(capsys, "approve", "--doc", doc, "--config", cfg, "--category", "daily")
    assert code == 0, out
    return out


def snapshot_of(doc):
    idx = S.read_index(doc.parent / ".mm" / "index.json")
    doc_id = next(iter(idx["docs"]))
    run_id = idx["docs"][doc_id]["current_run"]
    return doc.parent / ".mm" / "runs" / run_id / "source.md"


def test_render_share_after_approve_writes_both_files(capsys, doc, cfg):
    approve(capsys, doc, cfg)
    code, out = run(capsys, "render-share", "--doc", doc, "--config", cfg)
    assert code == 0, out
    canvas = Path(out["canvas_path"])
    gmail = Path(out["gmail_path"])
    assert canvas.is_file() and canvas.name == "canvas.md"
    assert gmail.is_file() and gmail.name == "gmail.md"
    assert Path(out["snapshot_path"]) == snapshot_of(doc)
    assert out["canvas_title"]
    assert out["gmail_subject"]


def test_render_share_flattens_double_gt(capsys, doc, cfg):
    approve(capsys, doc, cfg)
    code, out = run(capsys, "render-share", "--doc", doc, "--config", cfg)
    assert code == 0, out
    canvas = Path(out["canvas_path"]).read_text(encoding="utf-8")
    gmail = Path(out["gmail_path"]).read_text(encoding="utf-8")
    assert ">>" not in canvas
    assert ">>" not in gmail
    assert "> 이전 발언 인용" in canvas


def test_render_share_strips_unmentioned_from_share_not_snapshot(capsys, doc, cfg):
    approve(capsys, doc, cfg)
    code, out = run(capsys, "render-share", "--doc", doc, "--config", cfg)
    assert code == 0, out
    snap = Path(out["snapshot_path"]).read_text(encoding="utf-8")
    canvas = Path(out["canvas_path"]).read_text(encoding="utf-8")
    gmail = Path(out["gmail_path"]).read_text(encoding="utf-8")
    assert "금일 미언급" in snap
    assert "금일 미언급" not in canvas
    assert "금일 미언급" not in gmail
    assert "원인 분석" in canvas and "원인 분석" in gmail


def test_render_share_omits_lookback_keeps_numbered_discussion(capsys, doc, cfg):
    """Snapshot keeps lookback; canvas/gmail omit it. Numbered discussion stays."""
    approve(capsys, doc, cfg)
    code, out = run(capsys, "render-share", "--doc", doc, "--config", cfg)
    assert code == 0, out
    snap = Path(out["snapshot_path"]).read_text(encoding="utf-8")
    canvas = Path(out["canvas_path"]).read_text(encoding="utf-8")
    gmail = Path(out["gmail_path"]).read_text(encoding="utf-8")
    assert "## 이전 회의 연계" in snap
    assert "이월 이슈" in snap
    assert "이전 회의 연계" not in canvas
    assert "이월 이슈" not in canvas
    assert "이전 회의 연계" not in gmail
    assert "이월 이슈" not in gmail
    assert "원인 분석" in canvas
    assert "## 1. 네트워크 이슈 (담당)" in canvas
    assert "원인 분석" in gmail
    assert "# 개요" in canvas
    assert "# 논의 내용" in canvas


def test_render_share_omits_taught_lookback_headings(capsys, doc, cfg):
    """Taught/observed lookback H2s are lookback, not canvas overview dump."""
    approve(capsys, doc, cfg)
    code, out = run(capsys, "render-share", "--doc", doc, "--config", cfg)
    assert code == 0, out
    snap = Path(out["snapshot_path"]).read_text(encoding="utf-8")
    canvas = Path(out["canvas_path"]).read_text(encoding="utf-8")
    assert "## 전일 정기회의(8/12) 연계 맥락" in snap
    assert "전일 이월" in snap
    assert "## 정기회의(7/29) 연계 맥락" in snap
    assert "정기 이월" in snap
    assert "전일 정기회의" not in canvas
    assert "전일 이월" not in canvas
    assert "정기회의(7/29) 연계 맥락" not in canvas
    assert "정기 이월" not in canvas
    assert "원인 분석" in canvas
    assert "## 1. 네트워크 이슈 (담당)" in canvas


def test_render_share_regular_gmail_keeps_lookback_canvas_omits(capsys, tmp_path):
    """Canvas omits lookback for all cats; regular Gmail is snapshot 전문."""
    doc = tmp_path / "work" / "260827_정기.md"
    doc.parent.mkdir(parents=True)
    doc.write_text(RICH, encoding="utf-8")
    conf = tmp_path / "config.yaml"
    conf.write_text(
        "project: {name: ACME 시범사업}\n"
        "categories:\n"
        "  daily: {detail_md: true, share_md: false, canvas: true, gmail: true, vault: true}\n"
        "  regular: {canvas: true, gmail: true, vault: true}\n"
        "channels:\n"
        "  canvas: {editable: false, readback: semantic}\n"
        "  gmail: {editable: true}\n"
        "  vault: {editable: true}\n"
        "runtime: {state_dir: .mm, lease_ttl_min: 30, retention_days: 90}\n",
        encoding="utf-8",
    )
    code, out = run(capsys, "approve", "--doc", doc, "--config", conf,
                    "--category", "regular")
    assert code == 0, out
    code, out = run(capsys, "render-share", "--doc", doc, "--config", conf)
    assert code == 0, out
    canvas = Path(out["canvas_path"]).read_text(encoding="utf-8")
    gmail = Path(out["gmail_path"]).read_text(encoding="utf-8")
    assert "이전 회의 연계" not in canvas
    assert "이월 이슈" not in canvas
    assert "전일 이월" not in canvas
    assert "정기 이월" not in canvas
    assert "이월 이슈" in gmail
    assert "원인 분석" in canvas and "원인 분석" in gmail


def test_render_share_maps_discussion_heading(capsys, doc, cfg):
    approve(capsys, doc, cfg)
    code, out = run(capsys, "render-share", "--doc", doc, "--config", cfg)
    assert code == 0, out
    canvas = Path(out["canvas_path"]).read_text(encoding="utf-8")
    gmail = Path(out["gmail_path"]).read_text(encoding="utf-8")
    assert "# 논의 내용" in canvas
    assert "# 개요" in canvas
    assert "# Action Items" in canvas
    assert "# 일정" in canvas
    assert "## 핵심 논의" not in canvas
    assert "## 1. 네트워크 이슈 (담당)" in canvas
    assert "■ 1. 네트워크 이슈 (담당)" in gmail
    assert "■ Action Items" in gmail
    assert "[샘플사]" in gmail
    assert "### 샘플사" not in gmail


def test_render_share_gmail_honorific_without_contacts(monkeypatch, capsys, doc, cfg, tmp_path):
    assert not (tmp_path / "contacts.md").exists()
    orig = pathlib.Path.read_text

    def guarded(self, *args, **kwargs):
        if self.name in FORBIDDEN_SHARE_READS:
            raise AssertionError(f"render-share must not read {self.name}")
        return orig(self, *args, **kwargs)

    monkeypatch.setattr(pathlib.Path, "read_text", guarded)
    approve(capsys, doc, cfg)
    code, out = run(capsys, "render-share", "--doc", doc, "--config", cfg)
    assert code == 0, out
    gmail = Path(out["gmail_path"]).read_text(encoding="utf-8")
    # Default greeting/closing come from identity tokens; a named recipient
    # line only exists when the private config's gmail_envelope.greeting says so.
    assert "안녕하세요. 가상조직 김가상입니다." in gmail
    assert "감사합니다." in gmail
    assert "김가상 드림." in gmail
    assert "님께" not in gmail
    assert "subject: [ACME 시범사업] Daily 이슈 회의록 (8/27)" in gmail
    assert not gmail.startswith("to:")
    assert "\nto:" not in gmail
    assert "개조식" not in gmail


def test_render_share_no_slack_gmail_network(capsys, doc, cfg):
    src = (
        inspect.getsource(R.cmd_render_share)
        + inspect.getsource(R.render_canvas)
        + inspect.getsource(R.render_gmail)
    )
    for banned in ("create_canvas", "create_draft", "mcp__", "slack_sdk",
                   "googleapiclient", "smtplib"):
        assert banned not in src
    approve(capsys, doc, cfg)
    code, out = run(capsys, "render-share", "--doc", doc, "--config", cfg)
    assert code == 0, out
    assert Path(out["canvas_path"]).is_file()


def test_render_share_hash_mismatch_writes_nothing(capsys, doc, cfg):
    approve(capsys, doc, cfg)
    doc.write_text(RICH.replace("원인 분석", "원인 분석 수정"), encoding="utf-8")
    code, out = run(capsys, "render-share", "--doc", doc, "--config", cfg)
    assert code == 3
    assert list((doc.parent / ".mm").rglob("rendered/*")) == []


def test_render_share_uses_envelope_to_cc_subject(capsys, tmp_path):
    doc = tmp_path / "work" / "260827_데일리이슈.md"
    doc.parent.mkdir(parents=True)
    doc.write_text(RICH, encoding="utf-8")
    conf = tmp_path / "config.yaml"
    conf.write_text(
        "project: {name: ACME 시범사업}\n"
        "categories:\n"
        "  daily:\n"
        "    canvas: true\n"
        "    gmail: true\n"
        "    vault: true\n"
        "    gmail_envelope:\n"
        "      subject: '[ACME 시범사업] Daily 이슈 회의록 (M/D)'\n"
        "      to: ['owner@example.com']\n"
        "      cc: ['a@example.com']\n"
        '      greeting: "담당자님께\\n\\n안녕하세요. 샘플사입니다."\n'
        "      closing: '감사합니다.'\n"
        "runtime: {state_dir: .mm}\n",
        encoding="utf-8",
    )
    approve(capsys, doc, conf)
    code, out = run(capsys, "render-share", "--doc", doc, "--config", conf)
    assert code == 0, out
    gmail = Path(out["gmail_path"]).read_text(encoding="utf-8")
    assert "subject: [ACME 시범사업] Daily 이슈 회의록 (8/27)" in gmail
    assert "to: owner@example.com" in gmail
    assert "cc: a@example.com" in gmail
    assert "담당자님께" in gmail
    assert "안녕하세요. 샘플사입니다." in gmail


def test_canvas_title_report_uses_korean_label_not_english_id():
    """Scar 2026-09-01: never `{category} 회의록` (report → report 회의록 (9/1))."""
    cfg = {
        "project": {"name": "ACME 시범사업"},
        "categories": {"report": {}},
    }
    title = R.canvas_title(cfg, "report", "2026-09-01")
    assert title == "ACME 시범사업 운영 리포트 (9/1)"
    assert "report 회의록" not in title
    assert not title.lower().startswith("report")


def test_canvas_title_missing_label_fail_closed():
    cfg = {"project": {"name": "ACME 시범사업"}, "categories": {}}
    with pytest.raises(S.ConfigError, match="label"):
        R.canvas_title(cfg, "no_such_category", "2026-09-01")


def test_canvas_title_config_label_and_pattern_override_yaml(tmp_path):
    cfg = {
        "project": {"name": "Acme"},
        "categories": {
            "report": {
                "label": "월간 리포트",
                "canvas_title_pattern": "{{label}} / {{project_name}} ({{M/D}})",
            }
        },
    }
    assert R.canvas_title(cfg, "report", "2026-09-01") == "월간 리포트 / Acme (9/1)"


def test_render_canvas_demotes_h4_and_list_quotes():
    import re
    snap = (
        "---\n"
        "date: 2026-10-01\n"
        "---\n\n"
        "# 가상 정기\n\n"
        "## 1. 가상 안건 (결정)\n"
        "- >> 결정 문장\n"
        "> 최상위 인용\n\n"
        "## Action Items\n"
        "### 가상조직\n"
        "#### @김가상 매니저\n"
        "- [ ] 할 일\n"
    )
    cfg = {"project": {"name": "가상"}, "categories": {"regular": {}}}
    body, _title = R.render_canvas(snap, "regular", omit_lookback=True, cfg=cfg)
    assert "####" not in body
    assert "**@김가상 매니저**" in body
    assert "### 가상조직" in body
    assert "- 결정 문장" in body
    assert "> 결정" not in body
    assert "> 최상위 인용" in body
    assert ">>" not in body
    assert re.search(r"^#{4,}", body, re.M) is None
    assert re.search(r"^[ \t]*[-*][ \t]+>", body, re.M) is None


def test_render_canvas_keeps_h1_agenda_groups_in_discussion():
    """An H1 after the discussion starts is an agenda group, not a new title (12/11)."""
    snap = (
        "---\n"
        "date: 2026-12-11\n"
        "---\n\n"
        "# 가상 검증\n\n"
        "## 핵심 논의\n"
        "- 요약 줄\n\n"
        "# 가상 그룹A\n\n"
        "## 1. 안건 가\n"
        "- 가 내용\n\n"
        "# 가상 그룹B\n\n"
        "## 1. 안건 나\n"
        "- 나 내용\n\n"
        "## Action Items\n"
        "- [ ] 할 일\n"
    )
    cfg = {"project": {"name": "가상"}, "categories": {"verification": {}}}
    body, _title = R.render_canvas(snap, "verification", omit_lookback=True, cfg=cfg)
    disc = body.split("# 논의 내용")[1].split("# Action Items")[0]
    order = ["## 가상 그룹A", "### 1. 안건 가", "- 가 내용",
             "## 가상 그룹B", "### 1. 안건 나", "- 나 내용"]
    pos = [disc.find(s) for s in order]
    assert -1 not in pos, (order, disc)
    assert pos == sorted(pos)
    assert "가상 그룹" not in body.split("# 논의 내용")[0]
    assert "할 일" in body.split("# Action Items")[1]


def test_render_canvas_title_not_english_category_id():
    snap = "---\ndate: 2026-09-01\n---\n\n# leftover h1\n- body\n"
    cfg = {"project": {"name": "ACME 시범사업"}, "categories": {"report": {}}}
    _body, title = R.render_canvas(snap, "report", omit_lookback=True, cfg=cfg)
    assert title == "ACME 시범사업 운영 리포트 (9/1)"
    assert "report 회의록" not in title
    assert "leftover h1" not in title
