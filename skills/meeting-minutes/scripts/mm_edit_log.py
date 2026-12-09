#!/usr/bin/env python3
"""mm_edit_log — keep the first draft, measure how far the approved MD moved from it.

The user hand-edits nearly every draft before approval. Without the first draft
on disk that signal is gone, so improvements to the conventions can't be checked.
`capture_draft` stores draft v0 once per work MD (read-only, keyed by file stem
because one folder can hold two docs); `record_edit` runs at approve and appends
one line per run to `<state>/edit_log.jsonl` plus the unified diff.
"""
from __future__ import annotations

import difflib
import hashlib
import json
import os
import pathlib
import re
import stat
from datetime import datetime, timezone

DRAFT_DIR = "drafts"
EDIT_LOG = "edit_log.jsonl"
EDIT_DIFF = "edit.diff"
_HEADING = re.compile(r"^#{1,6}\s")
_FRONTMATTER = re.compile(r"\A---\n.*?\n---(?:\n|\Z)", re.DOTALL)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _body_lines(text: str) -> list[str]:
    """Frontmatter is pipeline-owned (mm_doc_id, synced keys) — not a user edit."""
    norm = text.replace("\r\n", "\n").replace("\r", "\n")
    return [ln.rstrip() for ln in _FRONTMATTER.sub("", norm, count=1).split("\n")]


def draft_paths(state_root: pathlib.Path, doc: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path]:
    base = state_root / DRAFT_DIR / pathlib.Path(doc).stem
    return base.with_suffix(".md"), base.with_suffix(".json")


def _atomic_write(path: pathlib.Path, text: str, read_only: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp{os.getpid()}")
    try:
        tmp.write_text(text, encoding="utf-8", newline="\n")
        if path.exists():
            os.chmod(path, stat.S_IREAD | stat.S_IWRITE)  # Windows refuses to replace read-only
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()
    if read_only:
        os.chmod(path, stat.S_IREAD)


def _store(doc: pathlib.Path, state_root: pathlib.Path) -> dict:
    target, meta_path = draft_paths(state_root, doc)
    text = pathlib.Path(doc).read_text(encoding="utf-8")
    meta = {"sha256": _sha(text), "chars": len(text), "captured_at": _now(),
            "doc": pathlib.Path(doc).name}
    _atomic_write(target, text, read_only=True)
    _atomic_write(meta_path, json.dumps(meta, ensure_ascii=False, indent=2) + "\n")
    return {"captured": True, "draft_path": str(target), "sha256": meta["sha256"]}


def capture_draft(doc: pathlib.Path, state_root: pathlib.Path) -> dict:
    """Store the work MD as its draft v0 unless one already exists (first draft wins)."""
    target, _meta = draft_paths(state_root, doc)
    if target.exists():
        sha = _sha(target.read_text(encoding="utf-8"))
        return {"captured": False, "reason": "exists", "draft_path": str(target), "sha256": sha}
    return _store(doc, state_root)


def reset_draft(doc: pathlib.Path, state_root: pathlib.Path) -> dict:
    """Replace draft v0 — for a redraft from scratch, not for the user's edits."""
    return _store(doc, state_root)


def measure_edit(draft: str, final: str) -> dict:
    a, b = _body_lines(draft), _body_lines(final)
    matcher = difflib.SequenceMatcher(None, a, b, autojunk=False)
    added = removed = 0
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag in ("replace", "delete"):
            removed += i2 - i1
        if tag in ("replace", "insert"):
            added += j2 - j1
    heads_a = [ln for ln in a if _HEADING.match(ln)]
    heads_b = [ln for ln in b if _HEADING.match(ln)]
    return {
        "similarity": round(matcher.ratio(), 3),
        "lines_added": added,
        "lines_removed": removed,
        "draft_lines": len(a),
        "final_lines": len(b),
        "headings_removed": [h for h in heads_a if h not in heads_b],
        "headings_added": [h for h in heads_b if h not in heads_a],
    }


def record_edit(state_root: pathlib.Path, run_id: str, final: str,
                doc: pathlib.Path) -> dict | None:
    """Append this doc's draft→approved distance for this run. No draft v0 → None."""
    draft_path, _meta = draft_paths(state_root, doc)
    if not draft_path.exists():
        return None
    draft = draft_path.read_text(encoding="utf-8")
    measured = measure_edit(draft, final)
    diff = difflib.unified_diff(_body_lines(draft), _body_lines(final),
                                "draft_v0", "approved", lineterm="", n=1)
    diff_path = state_root / "runs" / run_id / EDIT_DIFF
    _atomic_write(diff_path, "\n".join(diff) + "\n")
    record = {"ts": _now(), "run_id": run_id, "doc": pathlib.Path(doc).name,
              "draft_sha256": _sha(draft), "final_sha256": _sha(final), **measured,
              "diff_path": str(diff_path)}
    with (state_root / EDIT_LOG).open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record
