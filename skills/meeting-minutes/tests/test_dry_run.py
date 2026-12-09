# -*- coding: utf-8 -*-
"""Characterization tests for dry_run.py.

These tests capture the *current observable behaviour* of the functions so
that the subsequent structural refactor is guarded. They import the
now-testable functions directly (after the module-level code was wrapped in
main()). Tests exercise logic paths without a real config.yaml on disk —
they patch pathlib.Path.exists() or supply minimal in-memory YAML where
needed.
"""
from __future__ import annotations

import sys
import types
from pathlib import Path
from unittest.mock import patch, MagicMock

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

import importlib
import dry_run as DR  # noqa: E402


# ---------------------------------------------------------------------------
# dig() — shared util (imported via _shared)
# ---------------------------------------------------------------------------

def test_dig_single_key():
    assert DR.dig({"a": 1}, "a") == 1


def test_dig_nested():
    assert DR.dig({"identity": {"me": "Alex"}}, "identity", "me") == "Alex"


def test_dig_missing_key_raises():
    import pytest
    with pytest.raises(KeyError):
        DR.dig({}, "missing")


# ---------------------------------------------------------------------------
# build_tokmap() — token map construction
# ---------------------------------------------------------------------------

_SAMPLE_CFG = {
    "identity": {"me": "Alex", "org": "Acme"},
    "project": {"name": "Demo", "slug": "acme", "profile": "profiles/example-acme"},
    "paths": {
        "vault": "/vault",
        "work_folder": "/work",
        "vault_meetings_subpath": "acme/meetings",
    },
    "channels": {
        "slack_workspace_id": "T000",
        "slack_channel_id": "C000",
        "slack_user_id": "U000",
        "slack_url_base": "https://slack.com",
        "slack_bot_dm_id": "D000",
    },
    "locale": {"language": "ko", "business_style": "korean-gaejosik"},
    "categories": {"daily": {"share_md": True, "canvas": "optional"}},
}


def test_build_tokmap_keys_present():
    tokmap = DR.build_tokmap(_SAMPLE_CFG)
    expected = {
        "me", "org", "project_name", "project_slug",
        "vault_path", "work_folder", "vault_meetings_subpath",
        "slack_workspace_id", "slack_channel_id", "slack_user_id",
        "slack_url_base", "language", "business_style",
    }
    assert expected <= set(tokmap.keys())


def test_build_tokmap_values():
    tokmap = DR.build_tokmap(_SAMPLE_CFG)
    assert tokmap["me"] == "Alex"
    assert tokmap["project_slug"] == "acme"
    assert tokmap["slack_workspace_id"] == "T000"


def test_build_tokmap_maps_bot_dm_id_used_by_share_guard_docs():
    """SKILL.md / RUNTIME-PROTOCOL name {{slack_bot_dm_id}}; dry-run reported it
    UNRESOLVED (2026-12-04) though config.channels has it."""
    assert DR.build_tokmap(_SAMPLE_CFG)["slack_bot_dm_id"] == "D000"


# ---------------------------------------------------------------------------
# check_tokens() — token resolution check
# ---------------------------------------------------------------------------

def test_check_tokens_all_resolved(tmp_path):
    """All tokens concrete -> returns 0 failures."""
    # Create minimal engine md files with a known token
    eng = tmp_path / "references" / "engine"
    eng.mkdir(parents=True)
    (eng / "writing-principles.md").write_text("{{me}}", encoding="utf-8")
    (eng / "output-templates.md").write_text("{{org}}", encoding="utf-8")
    skill = tmp_path / "SKILL.md"
    skill.write_text("", encoding="utf-8")

    tokmap = {"me": "Alex", "org": "Acme"}
    fail = DR.check_tokens(tokmap, tmp_path)
    assert fail == 0


def test_check_tokens_unresolved_returns_1(tmp_path):
    """Token in engine with no config mapping -> returns 1."""
    eng = tmp_path / "references" / "engine"
    eng.mkdir(parents=True)
    (eng / "writing-principles.md").write_text("{{unknown_tok}}", encoding="utf-8")
    (eng / "output-templates.md").write_text("", encoding="utf-8")
    skill = tmp_path / "SKILL.md"
    skill.write_text("", encoding="utf-8")

    tokmap = {"me": "Alex"}
    fail = DR.check_tokens(tokmap, tmp_path)
    assert fail == 1


def test_check_tokens_placeholder_left_returns_1(tmp_path):
    """Token mapped to a '<...>' placeholder -> returns 1."""
    eng = tmp_path / "references" / "engine"
    eng.mkdir(parents=True)
    (eng / "writing-principles.md").write_text("{{me}}", encoding="utf-8")
    (eng / "output-templates.md").write_text("", encoding="utf-8")
    (tmp_path / "SKILL.md").write_text("", encoding="utf-8")

    tokmap = {"me": "<fill-me>"}
    fail = DR.check_tokens(tokmap, tmp_path)
    assert fail == 1


# ---------------------------------------------------------------------------
# check_path_safety() — traversal guard
# ---------------------------------------------------------------------------

def test_check_path_safety_safe_values():
    checks = {"vault_meetings_subpath": "acme/meetings", "project_slug": "acme"}
    assert DR.check_path_safety(checks) == 0


def test_check_path_safety_dotdot_rejected():
    checks = {"vault_meetings_subpath": "acme/../../secret", "project_slug": "acme"}
    assert DR.check_path_safety(checks) == 1


def test_check_path_safety_absolute_rejected():
    checks = {"vault_meetings_subpath": "/etc/passwd", "project_slug": "acme"}
    assert DR.check_path_safety(checks) == 1


def test_check_path_safety_slug_with_slash_rejected():
    checks = {"vault_meetings_subpath": "meetings", "project_slug": "a/b"}
    assert DR.check_path_safety(checks) == 1


def test_check_path_safety_normalized_traversal_rejected():
    """Traversal that passes naive leading-char check but contains '..'."""
    checks = {"vault_meetings_subpath": "sub/../../../secret", "project_slug": "acme"}
    assert DR.check_path_safety(checks) == 1


# ---------------------------------------------------------------------------
# check_profile() — profile file existence
# ---------------------------------------------------------------------------

def test_check_profile_all_present(tmp_path):
    prof = tmp_path / "profiles" / "example-acme"
    prof.mkdir(parents=True)
    for name in ["domain-glossary.md", "contacts.md", "conventions.md"]:
        (prof / name).write_text("", encoding="utf-8")

    cfg = dict(_SAMPLE_CFG)
    assert DR.check_profile(cfg, tmp_path) == 0


def test_check_profile_missing_file_returns_1(tmp_path):
    prof = tmp_path / "profiles" / "example-acme"
    prof.mkdir(parents=True)
    # Only create 2 of 3 required files
    (prof / "domain-glossary.md").write_text("", encoding="utf-8")
    (prof / "contacts.md").write_text("", encoding="utf-8")

    cfg = dict(_SAMPLE_CFG)
    assert DR.check_profile(cfg, tmp_path) == 1


# ---------------------------------------------------------------------------
# check_degradation() — degradation dry-run output (no fail possible)
# ---------------------------------------------------------------------------

def test_check_degradation_returns_0():
    """Degradation check is informational — always 0."""
    assert DR.check_degradation(_SAMPLE_CFG) == 0


# ---------------------------------------------------------------------------
# codex review 2026-07-12 #11 regressions — validator must honor engine contract
# ---------------------------------------------------------------------------

def test_check_profile_null_is_valid_degraded_mode(tmp_path, capsys):
    """profile: null is a supported mode (tooling.md) — no TypeError, no failure."""
    cfg = {"project": {"name": "Demo", "slug": "demo", "profile": None}}
    assert DR.check_profile(cfg, tmp_path) == 0
    assert "generic mode" in capsys.readouterr().out


def test_check_profile_missing_key_is_valid(tmp_path):
    cfg = {"project": {"name": "Demo", "slug": "demo"}}  # no 'profile' key at all
    assert DR.check_profile(cfg, tmp_path) == 0


def test_check_degradation_no_daily_category(capsys):
    """Category names are config-defined — 'weekly'-only config must not KeyError."""
    cfg = {"categories": {"weekly": {"share_md": True, "gmail": True}}}
    assert DR.check_degradation(cfg) == 0
    out = capsys.readouterr().out
    assert "category=weekly" in out
    assert "gmail -> .md fallback" in out


def test_check_degradation_empty_categories(capsys):
    assert DR.check_degradation({}) == 0
    assert "skipped" in capsys.readouterr().out


# ---------------------------------------------------------------------------
# check_degradation() shares the runtime plan source (design §10.3)
# A second copy of the matrix walk drifts from what `mm_run approve` freezes,
# so the dry-run would bless a plan the runner never executes.
# ---------------------------------------------------------------------------

def test_degradation_plan_excludes_tuning_knobs(capsys):
    """`context_lookback` is a tuning knob, not a deliverable."""
    cfg = {"categories": {"daily": {"detail_md": True, "vault": True,
                                    "canvas": True, "context_lookback": 3}}}
    DR.check_degradation(cfg)
    assert "context_lookback" not in capsys.readouterr().out


def test_degradation_plan_matches_plan_artifacts(capsys):
    """Every printed entry equals plan_artifacts() for that category."""
    import mm_state as S

    cfg = {"categories": {
        "daily": {"detail_md": True, "share_md": False, "canvas": True,
                  "gmail": True, "vault": True, "context_lookback": 3},
        "workshop": {"detail_md": True, "share_md": False, "canvas": True,
                     "gmail": "optional", "vault": True},
    }}
    DR.check_degradation(cfg)
    out = capsys.readouterr().out
    for line, category in zip(
            [ln for ln in out.splitlines() if ln.strip().startswith("outputs:")],
            ["daily", "workshop"]):
        printed = [chunk.split(" ->")[0].strip()
                   for chunk in line.split("outputs:", 1)[1].split(",")]
        assert printed == S.plan_artifacts(cfg, category)


def test_degradation_annotates_every_entry_as_file_fallback(capsys):
    """Tools off never drops an artifact — each one degrades to a file."""
    cfg = {"categories": {"daily": {"canvas": True, "gmail": True, "vault": True}}}
    DR.check_degradation(cfg)
    entries = [ln for ln in capsys.readouterr().out.splitlines()
               if ln.strip().startswith("outputs:")][0]
    assert entries.count("->") == 3


def test_build_tokmap_missing_section_reports_not_crashes():
    """H11 (operational-adversarial 2026-07-12): user deletes the channels
    block (no-slack org) — validator must report UNRESOLVED tokens, not
    crash with a KeyError traceback."""
    cfg = {
        "identity": {"me": "Alex", "org": "Acme"},
        "project": {"name": "Demo", "slug": "acme", "profile": None},
        "paths": {"vault": "/v", "work_folder": "/w",
                  "vault_meetings_subpath": "m"},
        # channels + locale deliberately absent
    }
    tokmap = DR.build_tokmap(cfg)          # must not raise
    assert tokmap["slack_channel_id"] is None
    assert tokmap["language"] is None
    assert tokmap["me"] == "Alex"


# ---------------------------------------------------------------------------
# check_materials() — phase 1.5 handler chains
# ---------------------------------------------------------------------------

def test_check_materials_absent_block_skipped(capsys):
    """No materials key = phase 1.5 off, not a failure."""
    assert DR.check_materials({}, Path("/skills/meeting-minutes")) == 0
    assert "skipped" in capsys.readouterr().out


def test_check_materials_empty_chain_fails():
    """An ext declared with no handler is a config error — the chain that
    resolves to nothing would silently drop that material at runtime."""
    cfg = {"materials": {"handlers": {"pptx": []}}}
    assert DR.check_materials(cfg, Path("/skills/meeting-minutes")) == 1


def test_check_materials_non_list_chain_fails():
    cfg = {"materials": {"handlers": {"pptx": "python-pptx"}}}
    assert DR.check_materials(cfg, Path("/skills/meeting-minutes")) == 1


def test_check_materials_reports_first_available_handler(tmp_path, capsys):
    """Sibling skill dirs decide availability: the runtime picks the first
    installed entry, so the dry-run must name that same one."""
    (tmp_path / "deck-distiller").mkdir()
    (tmp_path / "deck-distiller" / "SKILL.md").write_text("x", encoding="utf-8")
    cfg = {"materials": {"handlers": {"pptx": ["not-installed", "deck-distiller"]}}}
    assert DR.check_materials(cfg, tmp_path / "meeting-minutes") == 0
    out = capsys.readouterr().out
    assert "pptx" in out and "deck-distiller" in out


def test_check_materials_exhausted_chain_reports_floor(tmp_path, capsys):
    """Nothing installed is still valid — phase 1.5 falls to built-in extraction."""
    cfg = {"materials": {"handlers": {"docx": ["nope-a", "nope-b"]}}}
    assert DR.check_materials(cfg, tmp_path / "meeting-minutes") == 0
    assert "floor" in capsys.readouterr().out


def test_check_materials_invalid_deep_read_fails():
    cfg = {"materials": {"deep_read": "sometimes", "handlers": {"pdf": ["fitz"]}}}
    assert DR.check_materials(cfg, Path("/skills/meeting-minutes")) == 1


def test_check_categories_rejects_unknown_body_mode():
    """A typo'd body_mode is silent at runtime — the model just reads a word it
    does not recognize and falls back to whatever it feels like. Gate it here."""
    cfg = {"categories": {"daily": {"vault": True, "body_mode": "axes"}}}
    assert DR.check_categories(cfg) == 1


def test_check_categories_accepts_known_modes_and_absence():
    cfg = {"categories": {
        "daily": {"vault": True, "body_mode": "chronological"},
        "workshop": {"vault": True, "body_mode": "axis"},
        "legacy": {"vault": True},          # absent = chronological default
    }}
    assert DR.check_categories(cfg) == 0
