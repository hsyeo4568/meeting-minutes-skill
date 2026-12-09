# -*- coding: utf-8 -*-
"""File-load budget (bytes SKILL.md allows at boot vs dump-all). Not LLM tokens."""
from __future__ import annotations

import atexit
import sys
from pathlib import Path

from _profile import PROFILE, profile_text, require_install

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "SKILL.md"
CONFIG = ROOT / "config.yaml"
STRUCTURE = PROFILE / "structure.md"

BOOT_FILES = (SKILL, CONFIG, STRUCTURE)
FORBIDDEN_BOOT_NAMES = (
    "writing-principles.md",
    "pipeline.md",
    "domain-glossary.md",
    "contacts.md",
    "conventions.md",
    "conventions-draft.md",
    "RUNTIME-PROTOCOL.md",
    "tooling.md",
    "FEEDBACK.md",
)
BOOT_CAP = 30_000
RATIO_MIN = 4.0
LINE_CAP = 120


def _dump_files() -> tuple[Path, ...]:
    engine = sorted((ROOT / "references" / "engine").glob("*.md"))
    profile = sorted(PROFILE.glob("*.md"))
    seen: set[Path] = set()
    out: list[Path] = []
    for path in (*engine, *profile, SKILL, CONFIG):
        key = path.resolve()
        if key in seen:
            continue
        seen.add(key)
        out.append(path)
    return tuple(out)


def _budget() -> tuple[int, int, float]:
    boot_n = sum(p.stat().st_size for p in BOOT_FILES if p.is_file())
    dump_n = sum(p.stat().st_size for p in _dump_files() if p.is_file())
    ratio = dump_n / boot_n if boot_n else 0.0
    return boot_n, dump_n, ratio


def _emit_budget() -> None:
    boot_n, dump_n, ratio = _budget()
    sys.__stdout__.write(f"LOAD_BUDGET boot={boot_n} dump={dump_n} ratio={ratio:.3f}\n")
    sys.__stdout__.flush()


# After pytest -q restores stdout, so the parent loop can parse one line.
atexit.register(_emit_budget)


def test_boot_set_stays_under_cap_and_excludes_deferred():
    require_install()
    for path in BOOT_FILES:
        assert path.is_file(), f"missing boot file: {path}"
    boot_names = {p.name for p in BOOT_FILES}
    for name in FORBIDDEN_BOOT_NAMES:
        assert name not in boot_names, f"boot set includes deferred {name}"
    assert not any("ontology" in p.as_posix().lower() for p in BOOT_FILES)

    boot_n, dump_n, ratio = _budget()
    line = f"LOAD_BUDGET boot={boot_n} dump={dump_n} ratio={ratio:.3f}"
    assert boot_n <= BOOT_CAP, f"{line} exceeds boot cap {BOOT_CAP}"
    assert ratio >= RATIO_MIN, f"{line} dump/boot below {RATIO_MIN}"


def test_skill_stays_a_short_router():
    n = len(SKILL.read_text(encoding="utf-8").splitlines())
    assert n <= LINE_CAP, f"SKILL.md bloated to {n} lines (router budget {LINE_CAP})"


def test_boot_structure_is_category_headings_only():
    boot = SKILL.read_text(encoding="utf-8").split("## 1.")[0]
    assert "Do not Read writing-principles" in boot
    assert "## 회의 카테고리" in boot
    assert "### 판별 신호" in boot
    assert "## 카테고리별 섹션 순서" in boot


def test_draft_defers_glossary_and_contacts_until_cross_check():
    skill = SKILL.read_text(encoding="utf-8")
    draft = skill.split("## 1.")[1].split("## 2.")[0]
    assert "writing-principles.md" in draft
    assert "conventions.md" in draft
    assert "cross-check" in draft
    assert "after a body exists" in draft
    assert "+ `domain-glossary.md` + `contacts.md` at draft/cross-check" not in skill


def test_daily_lookback_is_action_and_link_not_full_vault():
    """Daily immediately-previous context is two headings, not the whole vault note."""
    skill = SKILL.read_text(encoding="utf-8")
    draft = skill.split("## 1.")[1].split("## 2.")[0]
    assert "## 이전 회의 연계" in draft
    assert "## Action Items" in draft
    assert "full previous vault" in draft
    assert "Do **not** reread the vault" in skill


def test_draft_phase_runs_lint_then_keeps_draft_v0():
    """2026-12-04: lint before the user sees the draft; draft v0 kept so approve logs edits."""
    skill = SKILL.read_text(encoding="utf-8")
    draft = skill.split("## 1.")[1].split("## 2.")[0]
    lint_i = draft.index("scripts/mm_lint.py --doc <dest_md> --lookback <lookback_path>")
    keep_i = draft.index("scripts/mm_run.py draft --doc <dest_md>")
    assert lint_i < keep_i < draft.index("**stop.**")
    assert "fix every `error`" in draft
    assert "carry 후보" in draft and "never copy into `## Action Items`" in draft


def test_common_must_2026_12_04_locks_recorded_corrections():
    """Rules distilled from 15 draft→approved diffs (2026-10-28 ~ 12-03)."""
    text = profile_text("conventions-draft.md")
    common = text.split("## 2026-12-04 공통 MUST")[1].split("\n## ")[0]
    for rule in ("**결과만:**", "**뼈대 먼저:**", "**일정 순:**", "**carry 판정:**",
                 "**`[확인 필요]` 최소화:**", "**사실:**"):
        assert rule in common, rule
    assert "`MM/DD, HH:MM`" in text
    assert "`(결정)` 태그 금지" in text
    assert "역할 라벨(`운영:` / `" not in text
    full = profile_text("conventions.md")
    assert " 설명:` → `" not in full
    assert "`ㄴ` 종속·대응 입장" not in full


def test_pipeline_phase3_daily_lookback_is_link_and_action_not_full():
    """Phase 3 must not still say read the immediately preceding meeting in full."""
    pipeline = (ROOT / "references" / "engine" / "pipeline.md").read_text(encoding="utf-8")
    phase3 = pipeline.split("## 3.")[1].split("## 4.")[0]
    assert "## 이전 회의 연계" in phase3
    assert "## Action Items" in phase3
    assert "immediately preceding meeting in full" not in phase3
    assert "carry invariant" in phase3


def test_first_draft_is_single_hemingway_md_not_dual_file():
    """2026-08-28: first work-folder MD is Hemingway voice; dual engine+.hemingway.md cannot return."""
    skill = SKILL.read_text(encoding="utf-8")
    draft = skill.split("## 1.")[1].split("## 2.")[0]
    assert "do **not** write a full engine minutes then rewrite" in draft
    assert "Hemingway voice" in draft
    assert "`YYYY-MM-DD <category> <slug>.md`" in draft
    assert "No required sibling `.hemingway.md`" in draft
    assert "Write once" in draft
    assert "Do not produce two files" in draft
    assert "Hemingway is not a share command" in draft
    assert "no canvas/gmail in the draft turn" in draft
    assert "형제 파일" not in skill
    assert "항상 별도 파일" not in skill

    conventions = profile_text("conventions.md")
    order = conventions.split("## 초안·정본 저장 순서")[1].split("## 연계 맥락 작성")[0]
    assert "2026-08-28" in order
    assert "작업폴더 MD 1개" in order
    assert "신규 런은 만들지 않음" in order
    assert "형제 파일" not in order
    assert "항상 별도 파일" not in order
    assert "엔진 초안 위에 덮어쓰기" not in order

    pipeline = (ROOT / "references" / "engine" / "pipeline.md").read_text(encoding="utf-8")
    phase3 = pipeline.split("## 3.")[1].split("## 4.")[0]
    assert "sibling `.hemingway.md`" in phase3
    assert "Write once" in phase3
    assert "same single file" in phase3
    assert "Do **not** load `writing-principles.md` before Task `hemingway`" in draft
    assert "Hemingway writes the only body" in draft
    assert "**only if Hemingway is unavailable**" in draft
    assert "Load `references/engine/writing-principles.md` **only when drafting**" not in skill
    assert (
        "Apply writing-principles.md (bullet style, arrows, segments, assignees, real data)."
        not in phase3
    )
    assert "Apply writing-principles.md **only if Hemingway is unavailable**" in phase3
    assert "not after Task `hemingway`" in phase3


_ALL_CATEGORIES = (
    "daily",
    "regular",
    "report",
    "workshop",
    "external",
    "verification",
    "internal",
)


def test_hemingway_first_all_categories_no_parent_outline():
    """Hemingway-first is every category; parent must not pre-compose or load conventions."""
    skill = SKILL.read_text(encoding="utf-8")
    draft = skill.split("## 1.")[1].split("## 2.")[0]
    assert "**all categories**" in draft
    for cat in _ALL_CATEGORIES:
        assert cat in draft, f"Hemingway-first missing category {cat}"
    assert "Do **not** load `conventions.md`" in draft
    assert "reads `conventions-draft.md` only" in draft
    assert "workshop/external/internal" in draft
    assert "Load profile `conventions.md`" not in draft
    assert "Hemingway reads it through" not in skill
    assert "stop before `## 축·워크샵·외부·발행`" not in skill
    assert "lookback excerpts + materials digest + transcript facts" not in skill
    assert "lookback excerpt" in draft
    assert "paths" in draft
    assert "stamp=1" in draft
    assert "transcript-facts / agenda outline" in draft
    assert "parent compose pass" in draft
    assert "Hemingway only" in skill

    pipeline = (ROOT / "references" / "engine" / "pipeline.md").read_text(
        encoding="utf-8"
    )
    phase3 = pipeline.split("## 3.")[1].split("## 4.")[0]
    assert "**all categories**" in phase3
    assert "does not outline" in phase3

    conventions = profile_text("conventions.md")
    order = conventions.split("## 초안·정본 저장 순서")[1].split("## 연계 맥락 작성")[0]
    assert "전 카테고리" in order
    for cat in _ALL_CATEGORIES:
        assert cat in order, f"conventions Hemingway bullet missing {cat}"
    assert "안건·transcript-facts 아웃라인" in order
    assert "lookback excerpt + paths" in order


HEM_STOP = "## 축·워크샵·외부·발행"
# 2026-12-02: 9_000 -> 11_000 to admit the user-correction MUST section (~1.4 KB).
HEM_SLICE_CAP = 11_000
DRAFT_CONV = PROFILE / "conventions-draft.md"
FULL_CONV = PROFILE / "conventions.md"


def test_hemingway_chronological_reads_draft_file_not_fat_conventions():
    """Chronological Hemingway Reads conventions-draft.md; whole file is the slice."""
    skill = SKILL.read_text(encoding="utf-8")
    draft = skill.split("## 1.")[1].split("## 2.")[0]
    assert "reads `conventions-draft.md` only" in draft
    assert "do not Read `conventions.md`" in draft
    assert "workshop/external/internal" in draft
    assert "full `conventions.md`" in draft
    assert HEM_STOP in draft
    assert "chronological=`conventions-draft.md`" in draft
    assert "axis=`conventions.md`" in draft
    assert "Hemingway reads it through" not in skill

    draft_text = profile_text(DRAFT_CONV.name)
    draft_n = len(draft_text.encode("utf-8"))
    assert draft_n <= HEM_SLICE_CAP, (
        f"conventions-draft.md {draft_n} B exceeds {HEM_SLICE_CAP} (Read loads the whole file)"
    )

    conventions = profile_text(FULL_CONV.name)
    prefix, sep, rest = conventions.partition(HEM_STOP)
    assert sep == HEM_STOP, "conventions.md lost the axis heading"
    assert draft_text == prefix, (
        "conventions-draft.md drifted from the conventions.md prefix before "
        f"{HEM_STOP!r}"
    )
    for heading in (
        "## 참여 조직",
        "## 문체",
        "## 연계 맥락",
        "## Action Items",
        "## 호칭·직급",
    ):
        assert heading in draft_text, f"draft missing {heading}"
    assert "## 사용자 교정 (2026-09-07 Daily) — MUST" in draft_text
    assert "**귀속 MUST (2026-12-03 개정):** 행두 `(" in draft_text
    assert "**맥락 MUST (2026-12-03):**" in draft_text
    assert "## 정기회의(regular) 사용자 교정 (2026-12-02) — MUST" in draft_text
    assert "**뜻풀이 금지:**" in draft_text
    assert "**추측 삭제:**" in draft_text
    # 2026-12-03: 핵심 논의 = numbered one-line index for every category; the
    # regular arrow rule and the report bold-conclusion rule it replaced must stay gone.
    assert "**핵심 논의 MUST (2026-12-03, 전 카테고리):**" in draft_text
    assert "한 줄=이슈/결정+화살표" not in draft_text
    assert "굵은 결론 1줄" not in draft_text
    daily_i =draft_text.index("## 사용자 교정 (2026-09-07 Daily) — MUST")
    regular_i = draft_text.index("## 정기회의(regular) 교정 (2026-09-09) — MUST")
    daily_block = draft_text[daily_i:regular_i]
    assert "regular" not in daily_block
    assert "조직 라벨 금지" in daily_block
    assert "**맥락 MUST (2026-12-03):**" in daily_block
    assert "## 정기회의(regular) 교정 (2026-09-09) — MUST" in draft_text
    assert "## 리포트(report) 교정 (2026-09-23) — MUST" in draft_text
    style_i = draft_text.index("## 정기회의(regular) 문체 (2026-10-01) — MUST")
    report_i = draft_text.index("## 리포트(report) 교정 (2026-09-23) — MUST")
    assert regular_i < style_i < report_i
    regular_style = draft_text[style_i:report_i]
    assert "chronological regular only" in regular_style
    assert "안건 2~4줄" in regular_style
    assert "####" in regular_style
    assert "김가상" in regular_style
    assert "chronological regular only" in draft_text
    assert "### 본문 다듬기" not in draft_text
    assert "2026-08-07" not in draft_text
    assert "## 초안·정본 저장 순서" not in draft_text
    assert "workshop" in rest.lower() or "축" in rest
    assert "2026-08-07" in rest
    assert "## 초안·정본 저장 순서" in rest
    assert "Canvas" in rest and "Gmail" in rest


def test_hemingway_fallback_is_announced():
    """2026-11-04: CC outside the roster cwd fell back silently; fallback must be stated."""
    skill = SKILL.read_text(encoding="utf-8")
    assert "Fallback is never silent" in skill
    assert "본문 작성: parent fallback (Hemingway unavailable|BLOCKED: <reason>)" in skill
