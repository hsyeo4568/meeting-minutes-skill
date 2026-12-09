# -*- coding: utf-8 -*-
"""sync-fm output must satisfy the vault's meeting-note contract.

Regressions (2026-12-04): shipped notes carried `description: "projects: []"` and
`type: regular|daily`. Contract sources: rules.yaml (type `meeting`, description required),
health/test_meeting_people_linkage.py (attendees as [[links]] in frontmatter).
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import yaml

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

import mm_prep as P  # noqa: E402

# The shape of the vault consumers (classify_spine_gather.DESC_RE, sync_evolution_index):
# `\s*` after the colon crosses a newline, so a BLANK description reads as the next line.
VAULT_DESC_RE = re.compile(r'^\s*description:\s*"?([^"\n]+)"?\s*$', re.MULTILINE)

REQUIRED = ("[schema_version, date, type, category, chair, attendees_present, attendees_absent,"
            " attachments, recordings, issues_discussed, decisions, action_items, artifacts,"
            " description, projects, tags]")

BODY = """# 개요
- 일시: `11/18`
- 제목: ACME 시범사업 (고객사) 정기회의 (11/18)
- 참석: 고객사 김가상 책임 / 샘플사 이가상, 박가상
- 불참: 협력사 최가상

## 핵심 논의
- 렌터카 관리 블록이 고객 예약과 구분 없이 연동됨 → 방전 가용량 예측에 noise
- SMP 이례적 상승 → 입·낙찰량 ▲

## 본문
- 정가상 연구원이 언급한 건은 후속 확인.
"""


def _cfg(tmp_path, vault):
    p = tmp_path / "config.yaml"
    p.write_text(
        f'paths: {{vault: "{vault.as_posix()}", vault_meetings_subpath: meetings}}\n'
        "vault_frontmatter:\n"
        f"  required: {REQUIRED}\n",
        encoding="utf-8",
    )
    return p


def _roster(tmp_path, names=("김가상", "이가상", "박가상", "최가상", "정가상")):
    d = tmp_path / "vault" / "org" / "people" / "회사"
    d.mkdir(parents=True)
    for n in names:
        (d / f"{n}.md").write_text("---\ndescription: x\n---\n", encoding="utf-8")
    return tmp_path / "vault"


def _sync(tmp_path, front: str, vault, body=BODY):
    doc = tmp_path / "work" / "2026-11-18 regular acme-pilot.md"
    doc.parent.mkdir(parents=True, exist_ok=True)
    doc.write_text(front + body, encoding="utf-8")
    assert P.cmd_sync_fm(doc, P.load_config(str(_cfg(tmp_path, vault)))) == 0
    text = doc.read_text(encoding="utf-8")
    fm = yaml.safe_load(text.split("---\n")[1])
    return doc, text, fm


def test_description_not_shifted_to_next_key(tmp_path):
    """RED before fix: blank `description:` + next line `projects: []` -> consumers read 'projects: []'."""
    vault = _roster(tmp_path)
    _doc, text, fm = _sync(
        tmp_path, "---\ntitle: ACME 시범사업 (고객사) 정기회의 (11/18)\nproject: acme-pilot\n---\n", vault)
    assert fm["description"], "description must never be blank"
    assert not re.match(r"^\w+:\s", fm["description"])
    seen = VAULT_DESC_RE.search(text).group(1)
    assert seen == fm["description"], f"consumer regex read {seen!r}"
    assert "렌터카 관리 블록" in fm["description"]


def test_shifted_description_is_repaired(tmp_path):
    vault = _roster(tmp_path)
    _doc, _text, fm = _sync(
        tmp_path, '---\ntitle: T\ndescription: "projects: []"\nprojects: []\n---\n', vault)
    assert fm["description"] != "projects: []"
    assert fm["description"].startswith("T")


def test_existing_description_is_kept(tmp_path):
    vault = _roster(tmp_path)
    _doc, _text, fm = _sync(tmp_path, '---\ndescription: "직접 쓴 한 줄 요약"\n---\n', vault)
    assert fm["description"] == "직접 쓴 한 줄 요약"


def test_type_is_registered_meeting_not_category(tmp_path):
    vault = _roster(tmp_path)
    for front in ("---\ntitle: T\n---\n", "---\ntype: regular\n---\n", "---\ntype: daily\n---\n"):
        _doc, _text, fm = _sync(tmp_path, front, vault)
        assert fm["type"] == "meeting"
        assert fm["category"] == "regular"


def test_attendees_linked_from_roster_only(tmp_path):
    vault = _roster(tmp_path)
    _doc, _text, fm = _sync(tmp_path, "---\ntitle: T\n---\n", vault)
    assert fm["attendees_present"] == ["[[김가상]]", "[[이가상]]", "[[박가상]]"]
    assert fm["attendees_absent"] == ["[[최가상]]"]
    assert fm["mentioned"] == ["[[정가상]]"]


def test_name_without_person_note_is_not_linked(tmp_path):
    vault = _roster(tmp_path, names=("김가상",))
    _doc, _text, fm = _sync(tmp_path, "---\ntitle: T\n---\n", vault)
    assert fm["attendees_present"] == ["[[김가상]]"]
    assert not fm.get("mentioned")


def test_block_style_list_survives_rewrite(tmp_path):
    vault = _roster(tmp_path)
    front = '---\ntitle: T\nattendees_present:\n  - "[[김가상]]"\n  - "[[이가상]]"\n---\n'
    _doc, text, fm = _sync(tmp_path, front, vault)
    assert fm["attendees_present"] == ["[[김가상]]", "[[이가상]]"]


def test_sync_is_idempotent_so_approved_hash_holds(tmp_path):
    vault = _roster(tmp_path)
    doc, first, _fm = _sync(tmp_path, "---\ntitle: T\n---\n", vault)
    P.cmd_sync_fm(doc, P.load_config(str(tmp_path / "config.yaml")))
    assert doc.read_text(encoding="utf-8") == first
