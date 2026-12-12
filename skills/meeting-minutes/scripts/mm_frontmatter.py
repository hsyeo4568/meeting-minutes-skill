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


# --- Derived action_items / decisions (2026-12-11) -------------------------------------
# Minutes written since mid-October ship `action_items: []` and `decisions: []` while the
# body holds both, so `bases/Action Items Tracker.base` (type: meeting, action_items
# non-empty) and `bases/Meeting Log.base` (counts) went blank. sync-fm fills empty values
# from the body; a value an author wrote is never overwritten.
ACTION_MAX = 100
DECISION_MAX = 120
_H2 = re.compile(r"^##\s+(.*\S)\s*$")
_H3 = re.compile(r"^###\s+(.*\S)\s*$")
# Any one-character status counts: minutes from June-August mark done items `[O]`, and
# Obsidian Tasks uses `[-]`, `[/]` and others. `[[link]]` never matches (two brackets).
_CHECKBOX = re.compile(r"^\s*[-*]\s+\[[^\]\n]\]\s*(.*\S)\s*$")
# `- 결정: …`, `- **결정**: …`, `**결정**: …`, `* 결정: …`, `> 결정: …`; `낙찰량 결정: …` is not a decision line.
_DECISION = re.compile(r"^\s*(?:[-*>]\s+)*\**결정\**\s*:\s*\**\s*(.*\S)\s*$")
_WIKI_PLAIN = re.compile(r"\[\[([^\]|\n]*)(?:\|([^\]\n]*))?\]\]")


def plain_text(text: str) -> str:
    """Backticks, bold and wikilink brackets stripped to plain text, whitespace collapsed."""
    text = _WIKI_PLAIN.sub(lambda m: m.group(2) or m.group(1).split("#")[0], text)
    text = text.replace("`", "").replace("**", "")
    return re.sub(r"\s+", " ", text).strip()


def _cap(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _body_lines(body: str) -> list[str]:
    """Body lines outside code fences."""
    out, fence = [], False
    for line in body.replace("\r\n", "\n").split("\n"):
        if _FENCE.match(line):
            fence = not fence
            continue
        if not fence:
            out.append(line)
    return out


def derive_action_items(body: str) -> list[str]:
    """`"<org>: <text>"` per `- [ ]`/`- [x]` line under `## Action Items`; org = nearest `###`."""
    items: list[str] = []
    inside, org = False, ""
    for line in _body_lines(body):
        h2 = _H2.match(line)
        if h2:
            inside = h2.group(1).strip().lower() == "action items"
            org = ""
            continue
        if not inside:
            continue
        h3 = _H3.match(line)
        if h3:
            org = plain_text(h3.group(1))
            continue
        box = _CHECKBOX.match(line)
        if not box:
            continue
        text = plain_text(box.group(1))
        if text:
            items.append(_cap(f"{org}: {text}" if org else text, ACTION_MAX))
    return items


def derive_decisions(body: str) -> list[str]:
    """Text after `결정:` of each decision line, capped at DECISION_MAX."""
    out = []
    for line in _body_lines(body):
        m = _DECISION.match(line)
        if m:
            text = plain_text(m.group(1))
            if text:
                out.append(_cap(text, DECISION_MAX))
    return out


def render_list(items: list[str]) -> str:
    return "[" + ", ".join(yaml_scalar(i) for i in items) + "]"


# --- B2C customer cards: `[[B2C-<이름>|<이름>]]` ----------------------------------------
# Obsidian does not resolve aliases, so `[[강가상]]` is dead when the only card is
# `b2c/customers/B2C-강가상.md`. A name that has a card elsewhere (org/people) resolves
# on its own and stays as written.
B2C_SUBPATH = "b2c/customers"
B2C_PREFIX = "B2C-"
_SKIP_DIRS = {".git", "node_modules", ".obsidian", ".trash"}
_NOTE_LINK = re.compile(r"\[\[([^\]|#\n]+?)(#[^\]|\n]*)?(?:\|([^\]\n]*))?\]\]")


def b2c_only_names(vault: pathlib.Path, subpath: str = B2C_SUBPATH) -> set[str]:
    """Names whose only card is a B2C customer card (no `<name>.md` anywhere else)."""
    vault = pathlib.Path(vault)
    root = vault / subpath
    if not root.is_dir():
        return set()
    names = {p.stem[len(B2C_PREFIX):] for p in root.glob(f"{B2C_PREFIX}*.md") if len(p.stem) > len(B2C_PREFIX)}
    if not names:
        return set()
    taken: set[str] = set()
    for p in vault.rglob("*.md"):
        if p.stem in names and not _SKIP_DIRS.intersection(p.relative_to(vault).parts):
            taken.add(p.stem)
    return names - taken


def rewrite_b2c_links(text: str, names: set[str]) -> str:
    """`[[이름]]` / `[[이름|…]]` -> `[[B2C-이름|이름]]` for names in `names`; others untouched.

    Code fences and code spans are left alone (a link there is not a link).
    """
    if not names:
        return text

    def repl(m: re.Match) -> str:
        name = m.group(1).strip()
        if name not in names:
            return m.group(0)
        return f"[[{B2C_PREFIX}{name}{m.group(2) or ''}|{name}]]"

    out, fence = [], False
    for line in text.split("\n"):
        if _FENCE.match(line):
            fence = not fence
            out.append(line)
        elif fence:
            out.append(line)
        else:
            parts = re.split(r"(`[^`\n]*`)", line)
            out.append("".join(p if i % 2 else _NOTE_LINK.sub(repl, p) for i, p in enumerate(parts)))
    return "\n".join(out)
