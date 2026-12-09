#!/usr/bin/env python3
"""mm_lint — deterministic checks on a minutes draft before the user sees it.

Every rule is a correction the user kept making by hand (draft→approved diffs,
2026-11 ~ 12). Run after the draft is written, fix every `error`, then show the
draft with the `unresolved` lines bundled as questions.

    python scripts/mm_lint.py --doc <work.md> [--lookback <_prep/lookback.md>] [--config config.yaml]

Exit: 0 no errors (warn/info may remain) · 1 errors present · 2 usage/config.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import pathlib
import re
import sys

try:
    import yaml
except ImportError:  # pragma: no cover - environment guard
    yaml = None

CARRY_MARKER = "## carry 후보"
SPEAKER_LOG_MIN = 3  # org/speaker-labelled lines in one agenda block = a dialogue log
SKIP_SPEAKER_SECTIONS = ("개요", "참석")
_LEAD = r"^\s*(?:[-*]|\d+[.)]|ㄴ)?\s*"
_SUB_LEAD = r"^\s*(?:[-*]\s*)?ㄴ\s*"
_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
_PAREN_LABEL = re.compile(_LEAD + r"\([^()\n]{1,15}\)\s*:")
_TITLE_LABEL = re.compile(
    _LEAD + r"([가-힣]{2,4})\s?(?:책임|매니저|실장|팀장|연구원|전무|상무|부장|이사|대표|박사)\s*:")
# `담당 매니저:` is a role, not a person speaking.
ROLE_WORDS = frozenset({"담당", "운영", "현장", "실무", "주관", "관리", "총괄", "주무", "고객", "협력"})
_TIMESTAMP_HOUR = re.compile(
    r"\d{1,2}/\d{1,2}\s*(?:\([^)\n]{1,4}\))?\s*,?\s*[0-2]?\d시(?![간대작점])")
_CARRY_NONE = re.compile(r"(?:이어받은|미해소)[^\n]{0,15}없음|연계 섹션 없음")
_FRACTION_PCT = re.compile(
    r"(\d+)\s*/\s*(\d+)\s*(?:명|대|건|회|개)\s*\(?\s*(\d+(?:\.\d+)?)\s*%")
_OF_PCT = re.compile(
    r"(\d+)\s*(?:명|대|건|회|개)\s*중\s*(\d+)\s*(?:명|대|건|회|개)[^()\n%]{0,20}?\(?\s*(\d+(?:\.\d+)?)\s*%")
_BOLD_FOLLOWUP = re.compile(r"\*\*후속\*\*")
_AI_TELL = re.compile(r"핵심 발견|주요 시사점|핵심 메시지")
_UNRESOLVED = re.compile(r"[\[(](?:확인 필요|미확인)[\])]")
_FRONTMATTER = re.compile(r"\A---\n.*?\n---(?:\n|\Z)", re.DOTALL)
_WEEKDAYS = "월화수목금토일"
# A date written with its weekday: 7/10(금), 7.10(금), `7/10`(금), 2026-07-10 (금),
# 7월 10일(금), 2026년 7월 10일 금요일, 7/10 금요일. Minutes drafted in 2026 carried
# 2025's weekdays in ~50 places (vault scan 2026-12-05), e.g. "7.10(목)" for a Friday.
_DATE_WEEKDAY = (
    re.compile(r"(?<![\d/.])`?(?:(?P<y>20\d\d)[./])?(?P<m>\d{1,2})[/.](?P<d>\d{1,2})`?"
               r"\s*\(\s*(?P<w>[월화수목금토일])(?:요일)?\s*[),·]"),
    re.compile(r"(?<!\d)(?P<y>20\d\d)-(?P<m>\d{2})-(?P<d>\d{2})`?\s*\(\s*(?P<w>[월화수목금토일])\s*\)"),
    re.compile(r"(?<!\d)(?:(?P<y>20\d\d)년\s*)?(?P<m>\d{1,2})월\s*(?P<d>\d{1,2})일\s*\(?\s*"
               r"(?P<w>[월화수목금토일])(?:요일|\s*\))"),
    re.compile(r"(?<![\d/.])`?(?P<m>\d{1,2})/(?P<d>\d{1,2})`?\s+(?P<w>[월화수목금토일])요일"),
    # weekday first, or a bare weekday letter: 금요일(4/18), (4/18 금 14시)
    re.compile(r"(?P<w>[월화수목금토일])요일\s*\(\s*`?(?P<m>\d{1,2})/(?P<d>\d{1,2})`?\s*\)"),
    re.compile(r"(?<![\d/.])`?(?P<m>\d{1,2})/(?P<d>\d{1,2})`?\s+(?P<w>[월화수목금토일])(?=\s+\d|\s*[),])"),
)
# A weekday quoted inside a [확인 필요 …] marker is the source being flagged;
# the marker may hold a [[link]].
_FLAGGED = re.compile(r"\[확인 필요(?:[^\[\]]|\[\[[^\]]*\]\])*\]")
_WIKILINK = re.compile(r"\[\[[^\]]*\]\]")
_FULL_DATE = re.compile(r"(?<!\d)(20\d\d)-(\d\d)-(\d\d)(?!\d)")
_FM_DATE = re.compile(r"^date:\s*['\"]?(\d{4})-(\d{2})-(\d{2})", re.MULTILINE)
_NAME_DATE = re.compile(r"(?<!\d)(20\d\d)-(\d\d)-(\d\d)|(?<!\d)(\d\d)(\d\d)(\d\d)_")

HINTS = {
    "speaker-label": "행두 화자 라벨 금지 → 내용 라벨(배경/현황/원인/결정:)로 시작, 주체는 줄 끝 (조직)",
    "org-label": "행두 `조직:`은 그 조직의 답변·결정 한 줄일 때만. 의견 나열이면 결과로 재작성",
    "speaker-log": "한 안건에 화자 라벨 줄이 3개 이상 = 발언 로그 → 무엇을 어떻게 하기로 했는지 결과만",
    "time-format": "시각은 `MM/DD, HH:MM`",
    "carry-missing": "carry 후보가 있음 → 항목별 금회 논의/진행 중/완료 판정해 연계에 기재",
    "ratio-mismatch": "비율이 분수와 안 맞음 → 재계산",
    "bold-followup": "`**후속**` 금지 → `후속:`",
    "ai-tell": "AI 냄새 표현 삭제",
    "unresolved": "초안 제시 때 질문 묶음으로 따로 보고",
    "weekday": "요일이 날짜와 다름 → 녹취에서 날짜·요일 중 화자가 말한 쪽을 기준으로 고칠 것. 요일은 직접 계산하지 말고 달력으로 확인",
}
SEVERITY = {"time-format": "warn", "org-label": "warn", "unresolved": "info"}


def _org_label(orgs: tuple[str, ...], lead: str) -> re.Pattern | None:
    if not orgs:
        return None
    return re.compile(lead + "(?:" + "|".join(map(re.escape, orgs)) + r")\s*:")


def _speaker_rule(line: str, orgs: tuple[str, ...]) -> str | None:
    """`(조직):`·`이름 직함:`·`ㄴ 조직:` = dialogue (error); bare `- 조직:` = warn."""
    title = _TITLE_LABEL.match(line)
    if _PAREN_LABEL.match(line) or (title and title.group(1) not in ROLE_WORDS | set(orgs)):
        return "speaker-label"
    sub = _org_label(orgs, _SUB_LEAD)
    if sub and sub.match(line):
        return "speaker-label"
    bare = _org_label(orgs, _LEAD)
    return "org-label" if bare and bare.match(line) else None


def _pct_mismatch(part: int, whole: int, pct: str) -> bool:
    """Accept the percent rounded or truncated to the shown decimals (66% for 2/3)."""
    if whole == 0:
        return False
    decimals = len(pct.split(".")[1]) if "." in pct else 0
    value, shown, step = part / whole * 100, float(pct), 10 ** -decimals
    rounded = abs(value - shown) <= step / 2 + 1e-9
    truncated = 0 <= value - shown < step + 1e-9
    return not (rounded or truncated)


def _ratio_bad(line: str) -> bool:
    for m in _FRACTION_PCT.finditer(line):
        if _pct_mismatch(int(m.group(1)), int(m.group(2)), m.group(3)):
            return True
    for m in _OF_PCT.finditer(line):
        if _pct_mismatch(int(m.group(2)), int(m.group(1)), m.group(3)):
            return True
    return False


def _line_rules(line: str, orgs: tuple[str, ...], carry_expected: bool,
                check_speaker: bool) -> list[str]:
    speaker = _speaker_rule(line, orgs) if check_speaker else None
    hits = [speaker] if speaker else []
    checks = (
        ("time-format", bool(_TIMESTAMP_HOUR.search(line))),
        ("carry-missing", carry_expected and bool(_CARRY_NONE.search(line))),
        ("ratio-mismatch", _ratio_bad(line)),
        ("bold-followup", bool(_BOLD_FOLLOWUP.search(line))),
        ("ai-tell", bool(_AI_TELL.search(line))),
        ("unresolved", bool(_UNRESOLVED.search(line))),
    )
    return hits + [rule for rule, hit in checks if hit]


def _finding(rule: str, no: int, line: str) -> dict:
    return {"rule": rule, "severity": SEVERITY.get(rule, "error"),
            "line": no, "text": line.strip()[:120], "hint": HINTS[rule]}


def _speaker_log(block: list[tuple[int, str]]) -> list[dict]:
    if len(block) < SPEAKER_LOG_MIN:
        return []
    no, line = block[0]
    return [_finding("speaker-log", no, f"{len(block)}줄 — {line}")]


def _resolve(year: str | None, month: int, day: int, anchor: dt.date) -> dt.date | None:
    """A year-less date belongs to the year that puts it nearest the meeting."""
    if year:
        return dt.date(int(year), month, day)
    best = None
    for y in (anchor.year - 1, anchor.year, anchor.year + 1):
        try:
            cand = dt.date(y, month, day)
        except ValueError:
            continue
        if best is None or abs((cand - anchor).days) < abs((best - anchor).days):
            best = cand
    return best


def weekday_mismatches(line: str, anchor: dt.date) -> list[str]:
    """`7.10(목) → 2026-07-10 = 금` for every date whose written weekday is wrong.

    A year-less date takes the year nearest the line's own full date (outside
    wikilinks: a linked note's date is a reference, not the line's), else the
    meeting date. Same rules as the vault gate
    `_vault/scripts/health/test_weekday_consistency.py`; keep the two in step.
    """
    line = _WIKILINK.sub(" ", _FLAGGED.sub(" ", line))
    full = _FULL_DATE.search(line)
    if full:
        anchor = dt.date(*map(int, full.groups()))
    out: list[str] = []
    seen: set[int] = set()
    for pat in _DATE_WEEKDAY:
        for m in pat.finditer(line):
            if m.start() in seen:
                continue
            seen.add(m.start())
            try:
                date = _resolve(m.groupdict().get("y"), int(m.group("m")), int(m.group("d")), anchor)
            except ValueError:
                continue
            if date and _WEEKDAYS[date.weekday()] != m.group("w"):
                out.append(f"{m.group(0).strip()} → {date.isoformat()} = {_WEEKDAYS[date.weekday()]}")
    return out


def meeting_date(text: str, name: str = "") -> dt.date | None:
    """The meeting's own date: frontmatter `date:`, else a date in the file name."""
    m = _FM_DATE.search(text.replace("\r\n", "\n"))
    if m:
        return dt.date(*map(int, m.groups()))
    n = _NAME_DATE.search(name)
    if n and n.group(1):
        return dt.date(int(n.group(1)), int(n.group(2)), int(n.group(3)))
    if n:
        return dt.date(2000 + int(n.group(4)), int(n.group(5)), int(n.group(6)))
    return None


def lint(text: str, org_labels: tuple[str, ...] = (), carry_expected: bool = False,
         anchor: dt.date | None = None) -> list[dict]:
    norm = text.replace("\r\n", "\n").replace("\r", "\n")
    fm = _FRONTMATTER.match(norm)
    offset = fm.group(0).count("\n") if fm else 0
    body = norm[fm.end():] if fm else norm
    orgs = tuple(org_labels)
    found: list[dict] = []
    block: list[tuple[int, str]] = []
    check_speaker = True
    for no, line in enumerate(body.split("\n"), start=offset + 1):
        head = _HEADING.match(line)
        if head:
            found += _speaker_log(block)
            block = []
            check_speaker = not any(k in head.group(2) for k in SKIP_SPEAKER_SECTIONS)
        for rule in _line_rules(line, orgs, carry_expected, check_speaker):
            found.append(_finding(rule, no, line))
            if rule in ("speaker-label", "org-label"):
                block.append((no, line))
    found += _speaker_log(block)
    # Weekdays are checked in the frontmatter too: a wrong one in `description`
    # spreads to every index that quotes it (2026-08-25 "8/24 일요일").
    when = anchor or meeting_date(norm) or dt.date.today()
    for no, line in enumerate(norm.split("\n"), start=1):
        for detail in weekday_mismatches(line, when):
            hit = _finding("weekday", no, line)
            hit["text"] = f"{detail} — {line.strip()[:80]}"
            found.append(hit)
    return found


def has_carry(lookback_text: str) -> bool:
    if CARRY_MARKER not in lookback_text:
        return False
    block = lookback_text.split(CARRY_MARKER, 1)[1].split("\n## ", 1)[0]
    return any(re.match(r"^\s*[-*]\s+\[ \]", ln) for ln in block.split("\n"))


def _read_yaml(path: pathlib.Path) -> dict:
    if yaml is None:
        raise SystemExit("mm_lint: PyYAML required to read YAML config")
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def load_org_labels(config: str | None) -> tuple[str, ...]:
    """`lint.org_labels` in config, else `<project.profile>/lint.yaml` (kept out of boot)."""
    if not config:
        return ()
    cfg_path = pathlib.Path(config)
    cfg = _read_yaml(cfg_path)
    orgs = (cfg.get("lint") or {}).get("org_labels")
    profile = (cfg.get("project") or {}).get("profile")
    if not orgs and profile:
        prof_lint = cfg_path.parent / str(profile) / "lint.yaml"
        orgs = _read_yaml(prof_lint).get("org_labels") if prof_lint.is_file() else None
    return tuple(str(o) for o in (orgs or []))


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="mm_lint", description=__doc__)
    ap.add_argument("--doc", required=True)
    ap.add_argument("--lookback")
    ap.add_argument("--config")
    a = ap.parse_args(argv)
    doc = pathlib.Path(a.doc)
    if not doc.is_file():
        print(json.dumps({"ok": False, "error": f"no doc at {doc}"}, ensure_ascii=False))
        return 2
    carry = bool(a.lookback) and has_carry(pathlib.Path(a.lookback).read_text(encoding="utf-8"))
    text = doc.read_text(encoding="utf-8")
    found = lint(text, load_org_labels(a.config), carry, anchor=meeting_date(text, doc.name))
    count = {s: sum(1 for f in found if f["severity"] == s) for s in ("error", "warn", "info")}
    print(json.dumps({"ok": count["error"] == 0, "errors": count["error"],
                      "warnings": count["warn"], "infos": count["info"],
                      "findings": found}, ensure_ascii=False, indent=2))
    return 1 if count["error"] else 0


if __name__ == "__main__":
    sys.exit(main())
