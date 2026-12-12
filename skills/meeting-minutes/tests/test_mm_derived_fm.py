# -*- coding: utf-8 -*-
"""sync-fm fills empty action_items / decisions from the body and names B2C cards in links.

Regression (2026-12-11): minutes since mid-October shipped `action_items: []` and
`decisions: []` while the body held both, so the Action Items Tracker and Meeting Log
bases went blank; `[[강가상]]` links were dead because the only card is `B2C-강가상.md`.
The vault backfill (`_vault/scripts/migrations/backfill_meeting_fm.py`) mirrors these rules
and is tested against the same fixtures.
"""
from __future__ import annotations

import sys
from pathlib import Path

import yaml

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

import mm_frontmatter as FM  # noqa: E402
import mm_prep as P  # noqa: E402

REQUIRED = ("[schema_version, date, type, category, chair, attendees_present, attendees_absent,"
            " attachments, recordings, issues_discussed, decisions, action_items, artifacts,"
            " description, projects, tags]")

BODY = """# 개요
- 참석: 김가상

## 안건 1
- 결정: 추가 독려 중단. 방문 설치는 `12/14` 착수 (가나팀)
- **결정**: B안 — [[마바사]] 분석 후 [[2026-Q1-보고|1분기 보고]] 반영
**결정**: 굵은 줄 결정만 있는 형태
* 결정: 별표 불릿 결정
- 낙찰량 결정: 이 줄은 결정 줄이 아니다
- 본문 중간에 결정: 이 줄도 아니다

```
- 결정: 코드 블록 안은 제외
```

## Action Items

### 가나팀
**@홍길동 책임**
- [ ] 지령 응답률 집계 요청 메일 발송 (`12/9`) → **김철수 책임**과 [[지표 회의]] 수립
- [x] 운영 정책서 정리

### 다라사
- [ ] 플랫폼 안정화 지표 전달
- [O] 6~8월 회의록의 완료 표기도 항목

## 일정
- [ ] Action Items 밖의 체크박스는 제외
"""


def _cfg(tmp_path, vault):
    p = tmp_path / "config.yaml"
    p.write_text(
        f'paths: {{vault: "{vault.as_posix()}", vault_meetings_subpath: meetings}}\n'
        f"vault_frontmatter:\n  required: {REQUIRED}\n",
        encoding="utf-8",
    )
    return p


def _vault(tmp_path):
    root = tmp_path / "vault"
    (root / "org" / "people" / "회사").mkdir(parents=True)
    (root / "org" / "people" / "회사" / "김가상.md").write_text("---\ndescription: x\n---\n", encoding="utf-8")
    (root / "b2c" / "customers").mkdir(parents=True)
    for name in ("강가상", "김가상", "박가상"):
        (root / "b2c" / "customers" / f"B2C-{name}.md").write_text("---\ndescription: x\n---\n", encoding="utf-8")
    return root


def _sync(tmp_path, front, body=BODY, vault=None):
    vault = vault or _vault(tmp_path)
    doc = tmp_path / "work" / "2026-12-09 regular acme-pilot.md"
    doc.parent.mkdir(parents=True, exist_ok=True)
    doc.write_text(front + body, encoding="utf-8")
    assert P.cmd_sync_fm(doc, P.load_config(str(_cfg(tmp_path, vault)))) == 0
    text = doc.read_text(encoding="utf-8")
    parts = text.split("---\n", 2)
    return doc, text, yaml.safe_load(parts[1]), parts[2]


# -- derivation ---------------------------------------------------------------------------

def test_action_items_one_entry_per_checkbox_with_org_prefix():
    assert FM.derive_action_items(BODY) == [
        "가나팀: 지령 응답률 집계 요청 메일 발송 (12/9) → 김철수 책임과 지표 회의 수립",
        "가나팀: 운영 정책서 정리",
        "다라사: 플랫폼 안정화 지표 전달",
        "다라사: 6~8월 회의록의 완료 표기도 항목",
    ]


def test_action_items_without_org_heading_carry_plain_text():
    assert FM.derive_action_items("## Action Items\n- [ ] 단독 항목\n") == ["단독 항목"]


def test_action_items_capped_at_100_chars():
    body = "## Action Items\n### 가나팀\n- [ ] " + "가" * 300 + "\n"
    (item,) = FM.derive_action_items(body)
    assert len(item) == 100 and item.endswith("…") and item.startswith("가나팀: 가")


def test_decisions_text_after_label_capped_at_120():
    decisions = FM.derive_decisions(BODY)
    assert decisions == [
        "추가 독려 중단. 방문 설치는 12/14 착수 (가나팀)",
        "B안 — 마바사 분석 후 1분기 보고 반영",
        "굵은 줄 결정만 있는 형태",
        "별표 불릿 결정",
    ]
    (long_one,) = FM.derive_decisions("- 결정: " + "나" * 400 + "\n")
    assert len(long_one) == 120 and long_one.endswith("…")


def test_plain_text_strips_backticks_bold_and_wikilinks():
    assert FM.plain_text("`a` **b** [[c]] [[d|e]] [[f#g]]") == "a b c e f"


def test_rendered_list_is_valid_yaml_even_with_colons():
    items = ["가나팀: 항목: 콜론 두 개", 'say "hi"']
    assert yaml.safe_load("x: " + FM.render_list(items))["x"] == items


# -- sync-fm wiring -----------------------------------------------------------------------

def test_sync_fm_fills_empty_action_items_and_decisions(tmp_path):
    _doc, _text, fm, body = _sync(tmp_path, "---\ntitle: T\naction_items: []\ndecisions: []\n---\n")
    assert fm["action_items"] == FM.derive_action_items(BODY)
    assert fm["decisions"] == FM.derive_decisions(BODY)
    assert "## Action Items" in body


def test_sync_fm_fills_missing_keys_too(tmp_path):
    _doc, _text, fm, _body = _sync(tmp_path, "---\ntitle: T\n---\n")
    assert len(fm["action_items"]) == 4 and len(fm["decisions"]) == 4


def test_sync_fm_never_overwrites_an_authors_value(tmp_path):
    front = '---\ntitle: T\naction_items: ["직접 쓴 항목"]\ndecisions:\n  - "직접 쓴 결정"\n---\n'
    _doc, _text, fm, _body = _sync(tmp_path, front)
    assert fm["action_items"] == ["직접 쓴 항목"]
    assert fm["decisions"] == ["직접 쓴 결정"]


def test_sync_fm_leaves_int_action_count_alone(tmp_path):
    _doc, _text, fm, _body = _sync(tmp_path, "---\ntitle: T\naction_items: 8\n---\n")
    assert fm["action_items"] == 8


def test_sync_fm_without_sections_keeps_empty_lists(tmp_path):
    _doc, _text, fm, _body = _sync(tmp_path, "---\ntitle: T\n---\n", body="# 본문\n- 내용\n")
    assert fm["action_items"] == [] and fm["decisions"] == []


def test_sync_fm_is_idempotent_with_derived_values(tmp_path):
    doc, first, _fm, _b = _sync(tmp_path, "---\ntitle: T\n---\n")
    P.cmd_sync_fm(doc, P.load_config(str(tmp_path / "config.yaml")))
    assert doc.read_text(encoding="utf-8") == first


# -- B2C card links -----------------------------------------------------------------------

def test_b2c_only_names_excludes_names_with_another_card(tmp_path):
    vault = _vault(tmp_path)
    assert FM.b2c_only_names(vault) == {"강가상", "박가상"}  # 김가상 also has org/people card


def test_rewrite_b2c_links_forms_and_exclusions():
    names = {"강가상"}
    assert FM.rewrite_b2c_links("[[강가상]] [[강가상|강가상 님]] [[강가상#고객]] [[김가상]]", names) == \
        "[[B2C-강가상|강가상]] [[B2C-강가상|강가상]] [[B2C-강가상#고객|강가상]] [[김가상]]"
    assert FM.rewrite_b2c_links("`[[강가상]]` 코드 스팬\n```\n[[강가상]]\n```\n[[B2C-강가상]]", names) == \
        "`[[강가상]]` 코드 스팬\n```\n[[강가상]]\n```\n[[B2C-강가상]]"


def test_sync_fm_rewrites_b2c_links_in_frontmatter_and_body_only_for_b2c_only_names(tmp_path):
    front = ('---\ntitle: T\nmentioned: ["[[강가상]]", "[[김가상]]", "[[박가상|박 고객]]"]\n---\n')
    _doc, text, fm, body = _sync(tmp_path, front, body="# 본문\n- [[강가상]] 님 연결 저조, [[김가상]] 확인\n")
    assert fm["mentioned"] == ["[[B2C-강가상|강가상]]", "[[김가상]]", "[[B2C-박가상|박가상]]"]
    assert "[[B2C-강가상|강가상]] 님 연결 저조, [[김가상]] 확인" in body


def test_action_items_count_any_status_marker_but_not_wikilinks():
    body = ("## Action Items\n### 가나팀\n- [O] 완료 표기 항목\n- [-] 취소 표기 항목\n"
            "- [ ] 열린 항목\n- [[링크만 있는 줄]]\n")
    assert FM.derive_action_items(body) == ["가나팀: 완료 표기 항목", "가나팀: 취소 표기 항목", "가나팀: 열린 항목"]
