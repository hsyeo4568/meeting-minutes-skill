# -*- coding: utf-8 -*-
"""The profile config.yaml names. Private profiles stay on the machine; the public copy
ships only the examples, so tests that read a private file skip there."""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config.yaml"


def active_profile() -> Path:
    raw = "profiles/example-acme"
    if CONFIG.is_file():
        project = (yaml.safe_load(CONFIG.read_text(encoding="utf-8")) or {}).get("project") or {}
        raw = str(project.get("profile") or raw)
    return ROOT / raw


PROFILE = active_profile()
SHIPPED = {"_template", "example-acme"}


def require_install() -> None:
    """Skip a test of the installed private set (config.yaml naming a private profile).

    The public copy has no config.yaml; a public install points at a shipped example,
    which does not carry the private rules these tests pin."""
    if not CONFIG.is_file():
        pytest.skip("no config.yaml: private profile not installed")
    if PROFILE.name in SHIPPED:
        pytest.skip(f"{PROFILE.name} is a shipped example, not a private profile")


def profile_text(name: str) -> str:
    """A file of the private profile. Skips where none is installed; on a private
    install a missing file fails."""
    require_install()
    return (PROFILE / name).read_text(encoding="utf-8")
