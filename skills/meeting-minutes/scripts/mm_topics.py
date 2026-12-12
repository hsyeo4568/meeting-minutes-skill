#!/usr/bin/env python3
"""Phase 6.5 topic sync — the deterministic half (candidate finding + gate).

The LLM half (append 1-3 timeline lines per topic) is instructed in SKILL.md §4a.
This module only answers: "which registered topics does this meeting touch that do not
yet cite it?" It reuses the vault's `check_topic_freshness.py` (registry parser + the
last_updated reader) instead of re-implementing the registry format. A topic is pending
when the meeting body hits one of its keywords AND the topic note does not cite the
minutes stem. (Until 2026-12-05 the meeting also had to be newer than the topic's
`last_updated`; a vault compile pass bumps that date, which silently skipped late ships.)

Enabled only when `config.paths.topics_moc` is set (engine stays portable).

Work sync is the same kind of gate for a vault that keeps a work layer (workstreams,
deliverables and their parts as notes with a `match` keyword list): a work note is pending
when the meeting body holds one of its `match` phrases and the note, outside its generated
block, does not cite the minutes stem. Which notes to create, update or close, and how, is
the vault's own rule (`config.paths.work_rule`, a path inside the vault); this module only
lists the candidates. Enabled only when `config.paths.work_dir` is set.
"""
from __future__ import annotations

import importlib.util
import pathlib
import re

import mm_state as S

FRESHNESS_RELPATH = "_vault/scripts/check_topic_freshness.py"
ITEM_RE = re.compile(r"^topic-sync\[(?P<topic>[^\]]+)\]:")
WORK_ITEM_RE = re.compile(r"^work-sync\[(?P<topic>[^\]]+)\]:")
_STEM_DATE = re.compile(r"^(\d{4}-\d{2}-\d{2})")
WORK_TYPES = ("workstream", "deliverable", "deliverable_part")
# A closed note takes no new work from a meeting; a new period gets its own note.
CLOSED_STATUSES = ("ended", "delivered", "superseded", "cancelled", "done", "dropped")
_FM = re.compile(r"\A---\r?\n(.*?)\r?\n---", re.S)
# Generated blocks list related records by stem; a stem there is not a citation.
_GENERATED = re.compile(r"<!-- BEGIN_(?:\w+_)?AUTO -->.*?<!-- END_(?:\w+_)?AUTO -->", re.S)
_LINK = re.compile(r"\[\[([^\]|#]+)")


def enabled(cfg: dict) -> bool:
    return bool((cfg.get("paths") or {}).get("topics_moc"))


def _load_freshness(cfg: dict):
    vault = pathlib.Path(str((cfg.get("paths") or {}).get("vault") or ""))
    script = vault / FRESHNESS_RELPATH
    if not script.is_file():
        raise S.ConfigError(
            f"topics_moc is set but {script} is missing — cannot run the topic freshness gate")
    spec = importlib.util.spec_from_file_location("_mm_check_topic_freshness", script)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def unresolved_topics(cfg: dict, meeting_stem: str, body: str) -> list[dict]:
    """Registered topics this meeting touches that do not cite it yet.

    Each entry: {topic, reason}. Topic note missing / without last_updated is reported
    too — the gate must not pass just because the registry and disk disagree.
    """
    fresh = _load_freshness(cfg)
    if not _STEM_DATE.match(meeting_stem):
        raise S.ConfigError(f"meeting stem has no leading date: {meeting_stem!r}")
    lowered = body.lower()
    out = []
    for topic, keywords in fresh.parse_registry():
        hits = [k for k in keywords if k.lower() in lowered]
        if not hits:
            continue
        note = fresh.TOPICS_DIR / f"{topic}.md"
        if not note.exists():
            out.append({"topic": topic, "reason": "topic note missing on disk (MOC mismatch)"})
            continue
        text = fresh._read(note)
        stamp = fresh.read_last_updated(text)
        if not stamp:
            out.append({"topic": topic, "reason": "topic note has no readable last_updated"})
            continue
        # Citation decides, not the date. A vault compile pass bumps last_updated to the
        # day it edits a topic, so "meeting dated on or before last_updated" no longer
        # means "already considered": minutes shipped after a compile passed this gate
        # with zero lines (review 2026-12-05). A trivial mention is waived as noise.
        if meeting_stem in text:
            continue
        out.append({"topic": topic, "reason": f"keywords {hits[:3]} hit; minutes not cited"})
    return out


def work_enabled(cfg: dict) -> bool:
    return bool((cfg.get("paths") or {}).get("work_dir"))


def _norm(text: str) -> str:
    """Case, underscores and runs of spaces do not decide a keyword match."""
    return re.sub(r"[\s_]+", " ", text).lower()


def _as_list(value) -> list[str]:
    if value is None:
        return []
    return [str(v) for v in value] if isinstance(value, list) else [str(value)]


def unresolved_work(cfg: dict, meeting_stem: str, body: str) -> list[dict]:
    """Open work notes this meeting touches that do not cite it yet.

    Each entry: {topic (the note stem), path (vault-relative), kind (its type), reason}.
    A workstream is listed only when none of its open deliverables matched: a meeting that
    starts new work names the stream, not a note that exists yet. When a deliverable of that
    stream matched, the deliverable carries the meeting; listing the stream as well made
    almost every report meeting waive it as noise.
    """
    import yaml  # noqa: PLC0415 — required dependency, imported where it is used

    paths = cfg.get("paths") or {}
    vault = pathlib.Path(str(paths.get("vault") or ""))
    root = vault / str(paths.get("work_dir"))
    if not root.is_dir():
        raise S.ConfigError(f"work_dir is set but {root} is not a folder — cannot run the work sync gate")
    text_norm = _norm(body)
    seen = []
    for path in sorted(root.rglob("*.md")):
        raw = path.read_text(encoding="utf-8", errors="replace")
        m = _FM.match(raw)
        try:
            fm = (yaml.safe_load(m.group(1)) if m else None) or {}
        except yaml.YAMLError:
            continue
        if not isinstance(fm, dict) or fm.get("type") not in WORK_TYPES:
            continue
        if str(fm.get("status") or "") in CLOSED_STATUSES:
            continue
        hits = [k for k in _as_list(fm.get("match")) if k.strip() and _norm(k) in text_norm]
        if hits:
            seen.append((path, fm, hits, raw))
    covered = {m.group(1).strip() for _, fm, _, _ in seen if fm.get("type") == "deliverable"
               for v in _as_list(fm.get("workstream")) for m in [_LINK.search(v)] if m}
    out = []
    for path, fm, hits, raw in seen:
        if fm.get("type") == "workstream" and path.stem in covered:
            continue
        if meeting_stem in _GENERATED.sub("", raw):
            continue
        out.append({"topic": path.stem, "path": path.relative_to(vault).as_posix(),
                    "kind": str(fm.get("type")),
                    "reason": f"match {hits[:3]} hit; minutes not cited"})
    return out


def work_item_text(entry: dict, stem: str, work_rule: str = "") -> str:
    """Ledger text for one work duty: apply the vault's rule to that note, or waive."""
    rule = work_rule or "the vault's work rule"
    return (f"work-sync[{entry['topic']}]: apply {rule} to {entry['path']} ({entry['kind']}) — "
            f"if [[{stem}]] starts, changes or ends that work, update the notes citing it; "
            f"else waive as noise ({entry['reason']})")


def topic_items(manifest: dict, item_re: re.Pattern = ITEM_RE) -> dict[str, dict]:
    """topic -> ledger item (manual_required entry) for topic-sync duties already minted
    (work-sync duties with `item_re=WORK_ITEM_RE`)."""
    found = {}
    for item in manifest.get("manual_required", []):
        m = item_re.match(item.get("text", ""))
        if m:
            found[m.group("topic")] = item
    return found


def item_text(topic: str, stem: str, reason: str, topics_moc: str = "") -> str:
    """Ledger text for one topic duty; the note sits next to the `topics_moc` registry."""
    folder = pathlib.PurePosixPath(str(topics_moc).replace("\\", "/")).parent.as_posix()
    note = f"{folder}/{topic}.md" if topics_moc and folder != "." else f"{topic}.md"
    return (f"topic-sync[{topic}]: append 1-3 timeline lines citing [[{stem}]] to "
            f"{note}, or waive as noise ({reason})")


def plan_ledger_changes(manifest: dict, pending: list[dict],
                        item_re: re.Pattern = ITEM_RE) -> dict[str, list]:
    """What ship must do to the ledger: mint items, and close those now resolved.

    Waived (done) items stay done — an explicit noise decision is never re-opened.
    Returns {"add": [pending entries], "done": [item ids], "blocked": [topic names]}.
    """
    items = topic_items(manifest, item_re)
    pending_names = {p["topic"] for p in pending}
    add = [p for p in pending if p["topic"] not in items]
    done = [it["id"] for t, it in items.items() if not it["done"] and t not in pending_names]
    blocked = [p["topic"] for p in pending
               if p["topic"] not in items or not items[p["topic"]]["done"]]
    return {"add": add, "done": done, "blocked": blocked}
