# -*- coding: utf-8 -*-
"""Phase 6.5 topic sync is a ship gate: no `complete` while a touched topic is unresolved."""
from __future__ import annotations

import importlib.util
import json
import shutil
import sys
from pathlib import Path

import pytest
import yaml

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

import mm_run as R  # noqa: E402
import mm_state as S  # noqa: E402
import mm_topics as T  # noqa: E402

def _real_freshness() -> Path | None:
    """The vault's freshness script, from the private config.yaml (none in the public copy)."""
    cfg = SCRIPTS.parent / "config.yaml"
    if not cfg.is_file():
        return None
    vault = ((yaml.safe_load(cfg.read_text(encoding="utf-8")) or {}).get("paths") or {}).get("vault")
    return Path(str(vault)) / T.FRESHNESS_RELPATH if vault else None


def _layout(script: Path | None) -> tuple[Path, Path]:
    """Topic and meeting folders that script expects, relative to its vault."""
    if script is None or not script.is_file():
        return Path("topics"), Path("meetings")
    spec = importlib.util.spec_from_file_location("_mm_fresh_probe", script)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.TOPICS_DIR.relative_to(mod.VAULT), mod.MEETINGS_DIR.relative_to(mod.VAULT)


def _probe() -> tuple[Path | None, Path, Path]:
    """Never a collection error: an unreadable config or vault script skips this module."""
    try:
        script = _real_freshness()
        return (script, *_layout(script))
    except Exception:  # noqa: BLE001 — any failure here means "vault not usable"
        return None, Path("topics"), Path("meetings")


REAL_FRESHNESS, TOPICS_REL, MEETINGS_REL = _probe()
TOPICS_MOC = (TOPICS_REL / "_MOC.md").as_posix()
pytestmark = pytest.mark.skipif(REAL_FRESHNESS is None or not REAL_FRESHNESS.is_file(),
                                reason="vault freshness script absent")

DOC_NAME = "2026-09-01 verification acme-pilot.md"
STEM = DOC_NAME[:-3]
BODY = """---
date: 2026-09-01
category: verification
tags: []
---

# 개요
- 제목: 정산 점검

## 핵심 논의
- SMP 상승 → 방전량 ▲ (고객사 제안)
"""
TOPIC = """---
last_updated: 2026-08-01
---
# 정산 주제

## 타임라인
- **2026-08-01** [[2026-08-01 daily x]]: 이전 기록
"""


def run(capsys, *argv):
    code = R.main([str(a) for a in argv])
    out = capsys.readouterr().out
    return code, (json.loads(out) if out.strip() else {})


@pytest.fixture
def world(tmp_path):
    vault = tmp_path / "vault"
    (vault / "ontology").mkdir(parents=True)
    scripts = vault / "_vault" / "scripts"
    scripts.mkdir(parents=True)
    shutil.copyfile(REAL_FRESHNESS, scripts / "check_topic_freshness.py")
    topics = vault / TOPICS_REL
    topics.mkdir(parents=True)
    (vault / MEETINGS_REL).mkdir(parents=True)
    (topics / "_MOC.md").write_text(
        "| 주제 노트 | 트리거 키워드 |\n|---|---|\n| [[SMP정산]] | SMP, 정산 |\n"
        "| [[무관주제]] | 존재하지않는키워드 |\n", encoding="utf-8")
    (topics / "SMP정산.md").write_text(TOPIC, encoding="utf-8")
    (topics / "무관주제.md").write_text(TOPIC, encoding="utf-8")
    cfg = tmp_path / "config.yaml"
    cfg.write_text(
        "project: {name: ACME, slug: acme-pilot}\n"
        f'paths: {{vault: "{vault.as_posix()}", vault_meetings_subpath: {MEETINGS_REL.as_posix()},'
        f' topics_moc: "{TOPICS_MOC}"}}\n'
        "categories:\n"
        "  verification: {detail_md: true, share_md: false, canvas: false, gmail: false, vault: true}\n"
        "channels:\n  slack_user_id: U0ACMEUSER01\n  slack_bot_dm_id: D0BOTDMCHAN1\n"
        "  vault: {editable: true, readback: exact}\n"
        "runtime: {state_dir: .mm, lease_ttl_min: 30}\n"
        "vault_frontmatter:\n  required: [date, category, tags]\n", encoding="utf-8")
    doc = tmp_path / "work" / DOC_NAME
    doc.parent.mkdir(parents=True)
    doc.write_text(BODY, encoding="utf-8")
    return {"vault": vault, "cfg": cfg, "doc": doc, "topic": topics / "SMP정산.md"}


def _lease(doc):
    idx = S.read_index(doc.parent / ".mm" / "index.json")
    return idx["docs"][next(iter(idx["docs"]))]["lock"]["lease"]


def _manifest(doc):
    idx = S.read_index(doc.parent / ".mm" / "index.json")
    entry = idx["docs"][next(iter(idx["docs"]))]
    path = doc.parent / ".mm" / "runs" / entry["current_run"] / "manifest.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _ship(capsys, w, *extra):
    return run(capsys, "ship", "--doc", w["doc"], "--config", w["cfg"], "--user-go", *extra)


def test_unresolved_topic_blocks_complete_and_lists_only_touched_topics(capsys, world):
    code, out = _ship(capsys, world)
    assert code == 7, out
    assert out["ok"] is False and out["status"] != "complete"
    pending = out["topic_sync"]["pending"]
    assert [p["topic"] for p in pending] == ["SMP정산"]
    items = _manifest(world["doc"])["manual_required"]
    assert len(items) == 1 and items[0]["blocking"] and not items[0]["done"]
    assert items[0]["text"].startswith("topic-sync[SMP정산]:")


def test_citing_the_minutes_in_the_topic_resolves_the_gate(capsys, world):
    assert _ship(capsys, world)[0] == 7
    lease = _lease(world["doc"])
    note = world["topic"]
    note.write_text(
        note.read_text(encoding="utf-8")
        + f"- **2026-09-01** [[{STEM}]]: (고객사) SMP 상승 → 방전량 ▲ 제안\n", encoding="utf-8")
    code, out = _ship(capsys, world, "--already-approved", "--lease", lease)
    assert code == 0, out
    assert out["status"] == "complete"
    assert _manifest(world["doc"])["manual_required"][0]["done"] is True


def test_waiving_as_noise_resolves_the_gate_and_is_not_reopened(capsys, world):
    assert _ship(capsys, world)[0] == 7
    lease = _lease(world["doc"])
    code, _ = run(capsys, "manual", "--doc", world["doc"], "--config", world["cfg"],
                  "--lease", lease, "--waive", "m1", "--reason", "noise: 단순 언급")
    assert code == 0
    code, out = _ship(capsys, world, "--already-approved", "--lease", lease)
    assert code == 0, out
    assert _manifest(world["doc"])["manual_required"][0]["waived_reason"].startswith("noise")


def test_gate_is_off_without_topics_moc(capsys, world):
    text = world["cfg"].read_text(encoding="utf-8").replace(
        f', topics_moc: "{TOPICS_MOC}"', "")
    world["cfg"].write_text(text, encoding="utf-8")
    code, out = _ship(capsys, world)
    assert code == 0, out


def test_missing_freshness_script_fails_closed(world):
    cfg = {"paths": {"vault": str(world["vault"] / "nope"), "topics_moc": "x"}}
    with pytest.raises(S.ConfigError):
        T.unresolved_topics(cfg, STEM, BODY)


def test_a_topic_edited_after_the_meeting_still_needs_its_citation(capsys, world):
    """A vault compile pass bumps last_updated past the meeting date; the gate must hold."""
    w = world
    w["topic"].write_text(TOPIC.replace("last_updated: 2026-08-01", "last_updated: 2026-12-05"),
                          encoding="utf-8")
    code, out = _ship(capsys, w)
    assert code == 7
    assert any("SMP정산" in t for t in out.get("topic_sync", {}).get("pending", [])) or \
        "SMP정산" in json.dumps(out, ensure_ascii=False)
