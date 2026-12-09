# -*- coding: utf-8 -*-
"""mm_lint — deterministic draft checks for edits the user kept making by hand.

Each rule maps to a recorded correction (2026-11 ~ 12 draft→approved diffs):
speaker labels (11/27, 11/30, 12/3), timestamp HH:MM (11/26, 12/3), a carry
section claiming "none" while carry candidates existed (12/3), and a percent
that disagrees with its own fraction (12/3: 20/37 = 54.1% vs 54.5%).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

import mm_lint as L  # noqa: E402

ORGS = ("알파사", "베타사", "감마사", "델타사", "엡실론사")


def rules(text: str, carry: bool = False) -> list[str]:
    return [f["rule"] for f in L.lint(text, org_labels=ORGS, carry_expected=carry)]


def test_lint_clean_draft_has_no_findings():
    text = "## 1. B2B 14번 충전기 Sequence Error 1건 (27분)\n- 현황: 1건 발생 (감마사)\n"
    assert rules(text) == []


def test_lint_flags_parenthesized_line_leading_label():
    assert rules("- (알파사): 안내 문자 발송\n") == ["speaker-label"]


def test_lint_warns_single_bare_org_label():
    """Approved finals keep one party answer like `- 감마사: …` — warn, not error."""
    found = L.lint("- 감마사: 재시도 후에도 같은 오류\n", org_labels=ORGS)
    assert [(f["rule"], f["severity"]) for f in found] == [("org-label", "warn")]


def test_lint_flags_three_org_labels_in_one_agenda_as_speaker_log():
    text = ("## 1. 안건\n- 베타사: A\n- 알파사: B\n- 감마사: C\n"
            "## 2. 다음\n- 베타사: D\n")
    assert sorted(rules(text)) == ["org-label"] * 4 + ["speaker-log"]


def test_lint_flags_giyeok_sub_line_dialogue():
    """11/26 workshop: `ㄴ 베타사:` / `ㄴ 박가상 전무:` sub-lines the user rejected."""
    assert rules("  ㄴ 베타사: 3개는 너무 복잡함\n") == ["speaker-label"]
    assert rules("  ㄴ 박가상 전무: 단순하게 가야 함\n") == ["speaker-label"]


def test_lint_flags_person_title_speaker_label():
    assert rules("- 박가상 전무: 기여도 확인 어려움\n") == ["speaker-label"]


def test_lint_skips_attendee_lines_in_overview():
    text = "# 개요\n- 알파사: 박가상 전무, 김가상 매니저\n- 감마사: 정가상 실장\n"
    assert rules(text) == []


def test_lint_keeps_content_labels_and_trailing_owner():
    assert rules("- 결정: 차주 회의에서 논의 (베타사)\n- 배경: 11/26 결정\n") == []


def test_lint_flags_timestamp_in_hours_not_hour_bins():
    assert rules("- 발생: `12/01, 15시` FW 배포\n") == ["time-format"]
    assert rules("- 시간대: 20시 대기비율 ▼, 07~09시 방전 ▲\n") == []


def test_lint_flags_carry_none_when_candidates_exist():
    text = "## 이전 회의 연계\n- 이어받은 미해소 안건 없음\n"
    assert rules(text, carry=True) == ["carry-missing"]
    assert rules(text, carry=False) == []


def test_lint_flags_percent_that_disagrees_with_fraction():
    assert rules("- 현황: 37명 중 20명 전환 완료 (54.5%)\n") == ["ratio-mismatch"]
    assert rules("## 3. E-PIT 앱 전환 20/37명 (54.1%)\n") == []


def test_lint_flags_bold_followup_and_ai_tells():
    assert rules("- **후속**: 공유\n") == ["bold-followup"]
    assert rules("## 핵심 발견 1\n") == ["ai-tell"]


def test_lint_reports_unresolved_checks_as_info():
    found = L.lint("- 담당: 김가상 [확인 필요]\n", org_labels=ORGS)
    assert [(f["rule"], f["severity"]) for f in found] == [("unresolved", "info")]


def test_lint_skips_frontmatter():
    text = "---\nattendees: [알파사: 김가상]\n---\n- 현황: 정상\n"
    assert rules(text) == []


def test_lint_role_words_and_org_titles_are_not_person_names():
    """`담당 매니저:` / `베타사 책임:` are roles, not a speaker log (review 2026-12-04)."""
    assert rules("- 담당 매니저: 김가상\n") == []
    assert rules("- 베타사 책임: 확인\n") == []


def test_lint_accepts_truncated_or_rounded_whole_percent():
    assert rules("- 전환 2/3명 (66%)\n") == []
    assert rules("- 전환 2/3명 (67%)\n") == []
    assert rules("- 전환 2/3명 (60%)\n") == ["ratio-mismatch"]


def test_lint_handles_crlf_and_frontmatter_without_trailing_newline():
    assert rules("---\r\nattendees: [알파사: x]\r\n---\r\n- 현황: 정상\r\n") == []
    assert rules("---\na: (알파사): b\n---") == []


def test_has_carry_ignores_checkboxes_after_the_carry_block():
    look = L.CARRY_MARKER + " …\n- (없음)\n\n## 다른 섹션\n- [ ] 남의 체크박스\n"
    assert L.has_carry(look) is False


def test_cli_exit_one_on_error_and_reads_carry_from_lookback(tmp_path, capsys):
    doc = tmp_path / "d.md"
    doc.write_text("## 이전 회의 연계\n- 이어받은 미해소 안건 없음\n", encoding="utf-8")
    look = tmp_path / "lookback.md"
    look.write_text("## 이전 회의 연계\n- x\n\n" + L.CARRY_MARKER + " …\n- [ ] y\n",
                    encoding="utf-8")
    cfg = tmp_path / "config.yaml"
    cfg.write_text("lint: {org_labels: [알파사]}\n", encoding="utf-8")
    code = L.main(["--doc", str(doc), "--lookback", str(look), "--config", str(cfg)])
    out = json.loads(capsys.readouterr().out)
    assert code == 1
    assert out["errors"] == 1 and out["findings"][0]["rule"] == "carry-missing"


def test_org_labels_come_from_profile_lint_yaml_when_config_has_none(tmp_path):
    """Org names stay out of boot-loaded config.yaml: profile/<p>/lint.yaml holds them."""
    prof = tmp_path / "profiles" / "p"
    prof.mkdir(parents=True)
    (prof / "lint.yaml").write_text("org_labels: [알파사, 엡실론사]\n", encoding="utf-8")
    cfg = tmp_path / "config.yaml"
    cfg.write_text('project: {profile: "profiles/p"}\n', encoding="utf-8")
    assert L.load_org_labels(str(cfg)) == ("알파사", "엡실론사")


def test_carry_marker_matches_mm_prep_heading():
    import mm_prep as P
    assert P.CARRY_HEAD.startswith(L.CARRY_MARKER)


def test_cli_exit_zero_when_only_info(tmp_path, capsys):
    doc = tmp_path / "d.md"
    doc.write_text("- 담당 [확인 필요]\n", encoding="utf-8")
    assert L.main(["--doc", str(doc)]) == 0
    assert json.loads(capsys.readouterr().out)["errors"] == 0


# --- weekday: a date written with the wrong weekday ---------------------------
# Minutes drafted in 2026 carried 2025's weekdays in ~50 places (vault scan
# 2026-12-05): "7.10(목)" for a Friday meeting, "8/24 일요일" for a Monday.

import datetime as _dt  # noqa: E402

MEETING = _dt.date(2026, 7, 10)  # a Friday


def _weekday_hits(text, anchor=MEETING):
    return [f for f in L.lint(text, org_labels=ORGS, anchor=anchor) if f["rule"] == "weekday"]


def test_weekday_that_disagrees_with_the_date_is_an_error():
    hits = _weekday_hits("> 7.10(목) 09:29~10:24 · 화상\n- 차기: 7/16(목) 오전\n")
    assert [h["line"] for h in hits] == [1]
    assert hits[0]["severity"] == "error"
    assert "2026-07-10 = 금" in hits[0]["text"]


def test_every_written_form_is_checked():
    text = ("- 2026-07-10 (목) 회의\n- 7월 10일(목) 회의\n- 7월 10일 목요일 회의\n"
            "- 7/10 목요일 회의\n- `7/10`(목) 회의\n- `2026-07-10` (목) 회의\n"
            "- 2026년 7월 10일 (목) 회의\n- 7/10(금) 회의\n")
    assert [h["line"] for h in _weekday_hits(text)] == [1, 2, 3, 4, 5, 6, 7]


def test_a_year_less_date_takes_the_year_nearest_the_meeting():
    # 2027-01-15 is a Friday; 2026-01-15 was a Thursday.
    assert _weekday_hits("- 차기 회의 1/15(금)\n", anchor=_dt.date(2026, 12, 20)) == []
    assert _weekday_hits("- 지난 회의 12/30(수)\n", anchor=_dt.date(2027, 1, 5)) == []


def test_frontmatter_description_weekdays_are_checked_too():
    text = '---\ndate: 2026-08-25\ndescription: "차단기 Trip(8/24 일요일)"\n---\n\n# 회의\n'
    hits = [f for f in L.lint(text, org_labels=ORGS) if f["rule"] == "weekday"]
    assert len(hits) == 1 and hits[0]["line"] == 3 and "2026-08-24 = 월" in hits[0]["text"]


def test_fractions_versions_and_flagged_quotes_are_not_judged():
    text = ("- 3/4 (25%) 진행\n- 13/40(가) 항목\n- 비율 2/3(약 66%)\n- FW v3.1.5(월 배포)\n"
            "- 일정: `7/13` (월) [확인 필요: `7/13`(화) 표기]\n")
    assert _weekday_hits(text) == []


def test_weekday_first_and_bare_weekday_letters_are_caught():
    # 2026-04-15 minutes: "금요일(4/18)" and "(4/18 금 14시)" meant Friday 4/17.
    text = "- 금요일(4/18) 오후\n- 실증 회의 (4/18 금 14시)\n- 금요일(4/17)\n- 5/1 월 매출\n"
    assert [h["line"] for h in _weekday_hits(text, anchor=_dt.date(2026, 4, 15))] == [1, 2]


def test_a_line_date_anchors_and_a_linked_date_does_not():
    # Same rules as the vault gate (review 2026-12-05 found them disagreeing).
    assert _weekday_hits("- 2026-01-15 회의, 1/15(목) 확정\n", anchor=_dt.date(2026, 12, 20)) == []
    assert _weekday_hits("- [[2026-03-09 Daily 3_9 (월)]] 참고, 12/7(월)\n",
                         anchor=_dt.date(2026, 12, 2)) == []
    assert _weekday_hits("- 일정: `10/12` (월) [확인 필요: [[2026-10-11 x]] `10/12`(화) 표기]\n",
                         anchor=_dt.date(2026, 10, 11)) == []


def test_meeting_date_comes_from_frontmatter_then_file_name():
    assert L.meeting_date("---\ndate: 2026-08-25\n---\n") == _dt.date(2026, 8, 25)
    assert L.meeting_date("# no fm", "2026-07-10 workshop ACME.md") == _dt.date(2026, 7, 10)
    assert L.meeting_date("# no fm", "260710_acme 정기 회의.md") == _dt.date(2026, 7, 10)
    assert L.meeting_date("# no fm", "draft.md") is None


def test_cli_dates_the_draft_from_its_file_name(tmp_path, capsys):
    doc = tmp_path / "2026-07-10 workshop ACME.md"
    doc.write_text("> 7.10(목) 09:29~10:24\n", encoding="utf-8")
    assert L.main(["--doc", str(doc)]) == 1
    out = json.loads(capsys.readouterr().out)
    assert [f["rule"] for f in out["findings"]] == ["weekday"]
