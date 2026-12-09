#!/usr/bin/env python3
"""Vault frontmatter derivation for sync-fm — pure functions, no I/O except the people roster.

Why this exists (2026-12-04): sync-fm used to write bare blank keys (`description: `)
and `type: <category>`. Two vault contracts broke:
- A blank `description:` followed by `projects: []` is read by every vault consumer
  that uses `^description:\\s*(.+)$` (the `\\s*` crosses the newline) as the description
  "projects: []" — shipped notes 2026-11-02..2026-12-03 carry exactly that.
- `type: regular|daily` is not a registered type (rules.yaml: `meeting`).
Also `health/test_meeting_people_linkage.py` requires attendee links in frontmatter.
"""
from __future__ import annotations

import json
import pathlib
import re

import yaml

MEETING_TYPE = "meeting"
DESCRIPTION_MAX = 150
PEOPLE_SUBPATH = "org/people"
_HANGUL = "가-힣"
_FENCE = re.compile(r"^\s*(```|~~~)")
_CODE_SPAN = re.compile(r"`[^`\n]*`")
_WIKILINK = re.compile(r"\[\[[^\]\n]*?\]\]")
_LINK_TARGET = re.compile(r"\[\[([^\]|#\n]+)")
_NAME = re.compile(rf"(?<![{_HANGUL}])([{_HANGUL}]{{2,4}})(?![{_HANGUL}])")
_LIST_MARK = re.compile(r"^\s*(?:[-*]\s+|\d+[.)]\s+)")
# A "description" that is really another frontmatter line (the shifted-key symptom).
_KEY_LINE = re.compile(r"^[A-Za-z_][\w-]*:(\s|$)")


def yaml_scalar(text: str) -> str:
    """One-line YAML double-quoted scalar (JSON strings are valid YAML)."""
    return json.dumps(text, ensure_ascii=False)


def is_shifted_description(value: str) -> bool:
    return bool(_KEY_LINE.match(str(value).strip().strip("\"'")))


def _section_lines(body: str, heading: str) -> list[str]:
    lines = body.replace("\r\n", "\n").split("\n")
    out, inside = [], False
    for line in lines:
        if line.startswith("#"):
            if inside:
                break
            inside = line.lstrip("#").strip() == heading
            continue
        if inside and line.strip():
            out.append(line)
    return out


def _clean(text: str) -> str:
    text = _LIST_MARK.sub("", text).replace("`", "").strip()
    return re.sub(r"\s+", " ", text)


def derive_description(meta: dict, body: str, date: str, category: str) -> str:
    """One-line summary: title + first `## 핵심 논의` items. Never empty."""
    title = str(meta.get("title") or "").strip().strip("\"'")
    items = [_clean(line) for line in _section_lines(body, "핵심 논의")][:2]
    items = [i for i in items if i]
    head = title or f"{date} {category} 회의록"
    text = f"{head}: {' / '.join(items)}" if items else head
    if len(text) > DESCRIPTION_MAX:
        text = text[: DESCRIPTION_MAX - 1].rstrip() + "…"
    return text


def person_names(vault: pathlib.Path, subpath: str = PEOPLE_SUBPATH) -> list[str]:
    root = pathlib.Path(vault) / subpath
    if not root.is_dir():
        return []
    stems = {p.stem for p in root.rglob("*.md") if _NAME.fullmatch(p.stem)}
    return sorted(stems)


def _plain(text: str) -> str:
    out, fence = [], False
    for line in text.splitlines():
        if _FENCE.match(line):
            fence = not fence
            continue
        if not fence:
            out.append(_WIKILINK.sub("", _CODE_SPAN.sub("", line)))
    return "\n".join(out)


def _roster_hits(text: str, names: set[str]) -> list[str]:
    seen: list[str] = []
    for m in _NAME.finditer(text):
        if m.group(1) in names and m.group(1) not in seen:
            seen.append(m.group(1))
    return seen


def _line_after(body: str, label: str) -> str:
    for line in body.splitlines():
        m = re.match(rf"^\s*[-*]\s*{label}\s*:\s*(.*)$", line)
        if m:
            return m.group(1)
    return ""


def linked_names(values: list) -> set[str]:
    """Person names already carried as [[links]] by any of the given frontmatter values."""
    names = set()
    for value in values:
        for target in _LINK_TARGET.findall(str(value or "")):
            names.add(target.strip().rsplit("/", 1)[-1])
    return names


def derive_people(body: str, roster: list[str], existing_linked: set[str]) -> dict[str, list[str]]:
    """attendees_present / attendees_absent from the 참석/불참 lines, mentioned = rest.

    Only roster names count — a name with no person note is never invented a link.
    Prose-only mentions go to `mentioned`, never `attendees_*` (presence is not inferable).
    """
    names = set(roster)
    present = _roster_hits(_line_after(body, "참석"), names)
    absent = [n for n in _roster_hits(_line_after(body, "불참"), names) if n not in present]
    covered = existing_linked | set(present) | set(absent)
    mentioned = [n for n in _roster_hits(_plain(body), names) if n not in covered]
    return {"attendees_present": present, "attendees_absent": absent, "mentioned": mentioned}


def render_links(names: list[str]) -> str:
    return "[" + ", ".join(yaml_scalar(f"[[{n}]]") for n in names) + "]"


def parse_block(lines: list[str]) -> dict:
    """Best-effort YAML read of the frontmatter lines; {} when unparseable."""
    try:
        data = yaml.safe_load("\n".join(lines))
    except yaml.YAMLError:
        return {}
    return data if isinstance(data, dict) else {}
