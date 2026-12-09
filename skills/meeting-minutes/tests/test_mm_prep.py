# -*- coding: utf-8 -*-
"""mm_prep: draft JSON + linkage-only lookback. No STT/fixstamp."""
from __future__ import annotations

import inspect
import json
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

import mm_prep as P  # noqa: E402


PREV_NOTE = """---
date: 2026-08-20
category: report
---

# previous

## 이전 회의 연계
- 이월 안건 알파
- 미결 베타

## Action Items
- [ ] 이전 AI 하면 안 됨

## 일정
- 2026-08-27 점검
"""

MISSING_MSG = "직전 회의록 미탐지 — 수동 확인 필요"

JSON_KEYS = (
    "ok", "phase", "category", "dest_md", "transcript_path", "digest_path",
    "lookback_path", "conventions_path", "canvas_title", "vault_dest",
    "hemingway_task",
)


def run(capsys, *argv):
    code = P.main([str(a) for a in argv])
    out = capsys.readouterr().out
    return code, (json.loads(out) if out.strip() else {})


def _cfg(tmp_path, vault, extra=""):
    p = tmp_path / "config.yaml"
    p.write_text(
        "project: {name: ACME 시범사업, slug: acme-pilot, profile: profiles/example-acme}\n"
        f'paths: {{vault: "{vault.as_posix()}", vault_meetings_subpath: meetings}}\n'
        "categories:\n"
        "  report: {canvas: true, gmail: false, vault: true, body_mode: chronological}\n"
        "  daily: {canvas: true, gmail: true, vault: true, body_mode: chronological}\n"
        "  regular: {canvas: true, gmail: true, vault: true, body_mode: chronological}\n"
        f"{extra}"
        "vault_frontmatter:\n"
        "  required: [date, category, attendees, tags]\n",
        encoding="utf-8",
    )
    return p


def _meeting_folder(tmp_path, cat_dir="02_운영 리포트", date="2026-09-01"):
    folder = tmp_path / "work" / cat_dir / f"meet-{date}"
    folder.mkdir(parents=True)
    (folder / f"{date}_notes.txt").write_text("녹취 본문\n", encoding="utf-8")
    return folder


@pytest.fixture
def vault(tmp_path):
    meetings = tmp_path / "vault" / "meetings"
    meetings.mkdir(parents=True)
    (meetings / "2026-08-20 report acme-pilot.md").write_text(
        PREV_NOTE, encoding="utf-8")
    return tmp_path / "vault"


def _carry(look: str) -> str:
    """The carry-candidate block, or '' when lookback has none."""
    return look.split(P.CARRY_HEAD, 1)[1] if P.CARRY_HEAD in look else ""


def test_lookback_is_linkage_plus_open_actions_as_carry_candidates(capsys, tmp_path, vault):
    """Open actions come back as carry candidates (12/3: 6 carry items were missed),
    never as an `## Action Items` section the drafter could copy."""
    folder = _meeting_folder(tmp_path)
    cfg = _cfg(tmp_path, vault)
    code, out = run(capsys, "--folder", folder, "--config", cfg)
    assert code == 0, out
    look = Path(out["lookback_path"]).read_text(encoding="utf-8")
    assert "## 이전 회의 연계" in look
    assert "이월 안건 알파" in look
    assert "## Action Items" not in look
    assert "이전 AI 하면 안 됨" in _carry(look)
    assert "## 일정" not in look
    assert "2026-08-27 점검" not in look
    assert out["lookback_policy"] == "linkage_plus_open_actions"


DONE_AND_OPEN_REGULAR = """---
date: 2026-08-31
category: regular
---

# 정기

## 1. 안건

## Action Items
### 알파사 @김가상 매니저
- [ ] 정기 후속 엑스
- [x] 이미 완료된 일
### 베타사 @이가상 책임
- [ ] 차량 리스트 전달

## 일정
- 2026-09-08 회의
"""


def test_daily_lookback_also_pulls_latest_regular_open_actions(capsys, tmp_path):
    """12/3 daily carried 5 of 6 items from the 12/2 regular — same-category lookback missed them."""
    meetings = tmp_path / "vault" / "meetings"
    meetings.mkdir(parents=True)
    (meetings / "2026-08-27 daily acme-pilot.md").write_text(
        SUFFIX_PREV_NOTE, encoding="utf-8")
    (meetings / "2026-08-31 regular acme-pilot.md").write_text(
        DONE_AND_OPEN_REGULAR, encoding="utf-8")
    folder = _meeting_folder(tmp_path, cat_dir="데일리", date="2026-09-01")
    cfg = _cfg(tmp_path, tmp_path / "vault")
    cfg.write_text(cfg.read_text(encoding="utf-8").replace(
        "  daily: {canvas: true, gmail: true, vault: true, body_mode: chronological}",
        "  daily: {canvas: true, gmail: true, vault: true, body_mode: chronological,"
        " lookback_also: [regular]}"), encoding="utf-8")
    code, out = run(capsys, "--folder", folder, "--config", cfg)
    assert code == 0, out
    carry = _carry(Path(out["lookback_path"]).read_text(encoding="utf-8"))
    assert "2026-08-31 regular" in carry
    assert "정기 후속 엑스" in carry and "알파사 @김가상 매니저" in carry
    assert "차량 리스트 전달" in carry and "베타사 @이가상 책임" in carry
    assert "이미 완료된 일" not in carry
    assert "2026-09-08 회의" not in carry
    assert "이전 AI 하면 안 됨" in carry


def test_open_actions_matches_numbered_and_korean_action_headings():
    for head in ("## 5. Action Items", "## 📌 Action", "## 액션 아이템"):
        text = f"{head}\n### 알파사 @김가상\n#### 세부\n- [ ] 할 일\n- [x] 끝난 일\n"
        assert P.open_actions(text) == ["- [ ] 할 일 — 알파사 @김가상"], head


def test_carry_block_caps_each_source_on_line_boundaries(tmp_path):
    """A long daily list must not crowd out the latest regular's carry (review 2026-12-04)."""
    daily = tmp_path / "2026-11-26 daily x.md"
    regular = tmp_path / "2026-12-02 regular x.md"
    daily.write_text("## Action Items\n" + "".join(
        f"- [ ] 데일리 항목 {i} " + "가" * 60 + "\n" for i in range(200)), encoding="utf-8")
    regular.write_text("## Action Items\n- [ ] 정기 항목 하나\n", encoding="utf-8")
    block = P.carry_block([daily, regular])
    assert "정기 항목 하나" in block
    assert len(block) <= P.CARRY_CAP + 200
    for line in block.split("\n"):
        assert not line or line.startswith(("##", "- ")), line


def test_hemingway_task_forbids_copying_carry_into_actions(capsys, tmp_path, vault):
    folder = _meeting_folder(tmp_path)
    cfg = _cfg(tmp_path, vault)
    code, out = run(capsys, "--folder", folder, "--config", cfg)
    assert code == 0, out
    task = out["hemingway_task"]
    assert "carry" in task
    assert "never copy" in task


SUFFIX_PREV_NOTE = """---
date: 2026-08-27
category: daily
---

# previous

## 이전 회의 연계 (8/27 데일리 · 이슈 점검)
- 이월 감마
- 미결 델타

## Action Items
- [ ] 이전 AI 하면 안 됨

## 일정
- 2026-08-28 미팅
"""


def test_excerpt_linkage_matches_h2_with_suffix_excludes_siblings():
    excerpt = P.excerpt_linkage(SUFFIX_PREV_NOTE)
    assert excerpt is not None
    assert excerpt.startswith("## 이전 회의 연계 (8/27 데일리 · 이슈 점검)")
    assert "이월 감마" in excerpt
    assert "미결 델타" in excerpt
    assert "## Action Items" not in excerpt
    assert "이전 AI 하면 안 됨" not in excerpt
    assert "## 일정" not in excerpt
    assert "2026-08-28 미팅" not in excerpt


def test_lookback_excerpt_suffix_heading_fixture_excludes_ais(capsys, tmp_path):
    meetings = tmp_path / "vault" / "meetings"
    meetings.mkdir(parents=True)
    (meetings / "2026-08-27 daily acme-pilot.md").write_text(
        SUFFIX_PREV_NOTE, encoding="utf-8")
    folder = _meeting_folder(tmp_path, cat_dir="데일리", date="2026-09-01")
    cfg = _cfg(tmp_path, tmp_path / "vault")
    code, out = run(capsys, "--folder", folder, "--config", cfg)
    assert code == 0, out
    look = Path(out["lookback_path"]).read_text(encoding="utf-8")
    assert "## 이전 회의 연계 (8/27 데일리 · 이슈 점검)" in look
    assert "이월 감마" in look
    assert "## Action Items" not in look
    assert "이전 AI 하면 안 됨" in _carry(look)
    assert "## 일정" not in look
    assert "2026-08-28 미팅" not in look


def test_lookback_missing_previous_is_explicit_flag(capsys, tmp_path):
    vault = tmp_path / "vault"
    (vault / "meetings").mkdir(parents=True)
    folder = _meeting_folder(tmp_path)
    cfg = _cfg(tmp_path, vault)
    code, out = run(capsys, "--folder", folder, "--config", cfg)
    assert code == 0, out
    look = Path(out["lookback_path"]).read_text(encoding="utf-8")
    assert MISSING_MSG in look
    assert "## Action Items" not in look


def test_stdout_json_has_required_keys(capsys, tmp_path, vault):
    folder = _meeting_folder(tmp_path)
    cfg = _cfg(tmp_path, vault)
    code, out = run(capsys, "--folder", folder, "--config", cfg)
    assert code == 0, out
    for key in JSON_KEYS:
        assert key in out, key
    assert out["ok"] is True
    assert out["phase"] == "prep"
    assert out["category"] == "report"
    assert Path(out["dest_md"]).name == "2026-09-01 report acme-pilot.md"
    assert "운영 리포트" in out["canvas_title"]
    assert "report 회의록" not in out["canvas_title"]
    vault_dest = Path(out["vault_dest"])
    assert vault_dest.name == "2026-09-01 report acme-pilot.md"
    assert (vault / "meetings") in vault_dest.parents or vault_dest.parent == vault / "meetings"
    assert "conventions-draft.md" in out["conventions_path"]
    prep = folder / "_prep" / "prep.json"
    assert prep.is_file()
    dumped = json.loads(prep.read_text(encoding="utf-8"))
    assert dumped["lookback_policy"] == "linkage_plus_open_actions"


def test_mm_prep_does_not_import_or_call_fixstamp():
    src = inspect.getsource(P)
    assert "import fixstamp" not in src
    assert "fixstamp." not in src
    assert "stt-transcript-fix" not in src


def test_folder_token_운영_리포트_is_report(capsys, tmp_path, vault):
    folder = _meeting_folder(tmp_path, cat_dir="02_운영 리포트")
    cfg = _cfg(tmp_path, vault)
    code, out = run(capsys, "--folder", folder, "--config", cfg)
    assert code == 0, out
    assert out["category"] == "report"


def test_ambiguous_folder_tokens_exit_2_no_guess(capsys, tmp_path, vault):
    folder = _meeting_folder(tmp_path, cat_dir="데일리_정기회의")
    cfg = _cfg(tmp_path, vault)
    code, out = run(capsys, "--folder", folder, "--config", cfg)
    assert code == 2
    assert out.get("ok") is False
    assert not (folder / "_prep" / "prep.json").exists()


def test_axis_body_mode_points_at_conventions_md(capsys, tmp_path, vault):
    folder = _meeting_folder(tmp_path, cat_dir="워크샵")
    cfg = _cfg(
        tmp_path, vault,
        extra="  workshop: {canvas: true, vault: true, body_mode: axis}\n",
    )
    code, out = run(capsys, "--folder", folder, "--config", cfg)
    assert code == 0, out
    assert out["category"] == "workshop"
    assert out["conventions_path"].endswith("conventions.md")
    assert "conventions-draft.md" not in out["conventions_path"]


def test_sync_fm_fills_required_keys_does_not_invent_attendees(capsys, tmp_path, vault):
    folder = _meeting_folder(tmp_path)
    dest = folder / "2026-09-01 report acme-pilot.md"
    dest.write_text(
        "---\ncategory: report\n---\n\n# body stays\n- 본문\n",
        encoding="utf-8",
    )
    cfg = _cfg(tmp_path, vault)
    code, out = run(capsys, "sync-fm", "--doc", dest, "--config", cfg)
    assert code == 0, out
    text = dest.read_text(encoding="utf-8")
    assert "date: 2026-09-01" in text
    assert "category: report" in text
    assert "# body stays" in text
    assert "- 본문" in text
    assert "김가상" not in text
    assert "invent" not in text.lower()
    # empty required keys, not fabricated names
    assert re_attendees_empty(text)


def re_attendees_empty(text: str) -> bool:
    import re
    m = re.search(r"^attendees:\s*(.*)$", text, re.M)
    if not m:
        return False
    val = m.group(1).strip()
    return val in ("[]", "", "null", "~")


_HEMINGWAY_BASE = {
    "lookback_path": "L.md",
    "transcript_path": "notes.txt",
    "conventions_path": "conventions-draft.md",
    "dest_md": "2026-09-01 report slug.md",
    "canvas_title": "title",
    "digest_path": "deck.digest.md",
    "category": "daily",
    "date": "2026-09-01",
    "slug": "slug",
    "run_id": "prep-2026-09-01-daily",
    "convention_mode": "CHRONOLOGICAL",
}
_DENSITY = (
    "density=결정록. 안건당 2~4줄. 발언 순 재연 금지. "
    "정기 본문에 리포트 수치 재수록 금지. "
    "conventions 2026-10-01 regular MUST."
)
_REPORT_DENSITY = (
    "density=리포트. 발언 재연 금지. 안건 2~4줄. 수치 나열은 SMP·방전·수익만. "
    "conventions 2026-09-23 report MUST."
)


def test_hemingway_task_includes_digest_path_not_pptx():
    task = P.hemingway_task(_HEMINGWAY_BASE)
    assert "digest_path=deck.digest.md" in task
    assert ".pptx" not in task
    assert "No sibling .hemingway.md" in task
    assert "No engine-then-rewrite" in task


def test_hemingway_task_density_only_for_regular():
    regular = P.hemingway_task({**_HEMINGWAY_BASE, "category": "regular"})
    report = P.hemingway_task({**_HEMINGWAY_BASE, "category": "report"})
    missing = P.hemingway_task(_HEMINGWAY_BASE)
    assert _DENSITY in regular
    assert _DENSITY not in report
    assert _DENSITY not in missing


def test_hemingway_task_report_density():
    regular = P.hemingway_task({**_HEMINGWAY_BASE, "category": "regular"})
    report = P.hemingway_task({**_HEMINGWAY_BASE, "category": "report"})
    missing = P.hemingway_task(_HEMINGWAY_BASE)
    assert _REPORT_DENSITY in report
    assert _REPORT_DENSITY not in regular
    assert _REPORT_DENSITY not in missing


def test_hemingway_task_carries_minutes_required_fields():
    """Hemingway MODE=MINUTES BLOCKs on any missing required field (hemingway.md)."""
    task = P.hemingway_task(_HEMINGWAY_BASE)
    for token in ("MODE=MINUTES", "run_id=prep-2026-09-01-daily", "date=2026-09-01",
                  "category=daily", "convention=CHRONOLOGICAL", "slug=slug",
                  "lookback=L.md"):
        assert token in task, token


def test_hemingway_task_missing_required_field_fails_fast():
    payload = {k: v for k, v in _HEMINGWAY_BASE.items() if k != "run_id"}
    with pytest.raises(KeyError):
        P.hemingway_task(payload)


def test_hemingway_task_parent_writes():
    task = P.hemingway_task(_HEMINGWAY_BASE)
    assert "Parent writes dest_md once; return body only." in task
    assert "MODE=MINUTES. Write dest_md once." not in task


@pytest.mark.parametrize("category,mode", [
    ("workshop", "AXIS"), ("external", "AXIS"), ("internal", "AXIS"),
    ("regular", "CHRONOLOGICAL"), ("daily", "CHRONOLOGICAL"),
    ("unknown", "CHRONOLOGICAL"),
])
def test_convention_mode_matches_conventions_file(category, mode):
    axis = {c: {"body_mode": "axis"} for c in ("workshop", "external", "internal")}
    chrono = {c: {"body_mode": "chronological"} for c in ("regular", "daily")}
    cfg = {"categories": {**axis, **chrono}}
    assert P.convention_mode(cfg, category) == mode
    expected_file = "conventions.md" if mode == "AXIS" else "conventions-draft.md"
    assert P.conventions_path(cfg, category).endswith(expected_file)


def test_assert_single_dest_rejects_hemingway_sibling():
    import pytest
    import mm_state as S
    with pytest.raises(S.ConfigError):
        P.assert_single_dest(Path("2026-09-01 report slug.hemingway.md"))
    P.assert_single_dest(Path("2026-09-01 report slug.md"))
