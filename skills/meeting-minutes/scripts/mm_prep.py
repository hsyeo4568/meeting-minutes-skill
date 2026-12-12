#!/usr/bin/env python3
"""mm_prep — folder → draft JSON + lookback (linkage + open-action carry candidates).

No STT, no lease. Lookback = previous same-category `## 이전 회의 연계` excerpt plus a
`carry 후보` block of open `- [ ]` actions from that note and from any
`categories.<cat>.lookback_also` categories (daily → latest regular).
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import mm_run as R  # noqa: E402
import mm_state as S  # noqa: E402
import materials_digest as MD  # noqa: E402
import mm_frontmatter as FM  # noqa: E402

try:
    import yaml
except ImportError:  # pragma: no cover
    yaml = None

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
LOOKBACK_CAP = 4000
CARRY_CAP = 4000
LOOKBACK_POLICY = "linkage_plus_open_actions"
CARRY_HEAD = "## carry 후보 — 직전 회의 미완 Action (금회 진행 여부만 판정, Action Items로 복사 금지)"
MISSING_PREV = "직전 회의록 미탐지 — 수동 확인 필요"
CARRY_CUT = "- (carry 후보 {n}건 잘림 — 원문 확인)"
_OPEN_ACTION = re.compile(r"^\s*[-*]\s+\[ \]\s+\S")
_ACTION_SECTION = re.compile(r"(?<![a-z])action|액션", re.I)
DECK_SHEET_EXT = {".pptx", ".ppt", ".pdf", ".xlsx", ".xls"}
FOLDER_TOKENS = (
    ("운영 리포트", "report"),
    ("정기회의", "regular"),
    ("워크샵", "workshop"),
    ("보고협의", "workshop"),
    ("데일리", "daily"),
    ("외부", "external"),
    ("검증", "verification"),
    ("실증 분석", "verification"),  # 05_실증 분석 회의 (weekly analysis-item review; 10/11, 10/30 precedent)
    ("내부", "internal"),
)
_DATE_RE = re.compile(r"(20\d{2}-\d{2}-\d{2})")
# Recording files are often named with a YYMMDD prefix (e.g. "261118_정기회의_녹취록.txt").
_YYMMDD_RE = re.compile(r"^(\d{2})(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])(?!\d)")
_DEST_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})\s+(\S+)\s+(.+)\.md$", re.I)
_HEADING = re.compile(r"^(#{1,6})\s+(.*\S)\s*$")
_LIST_KEYS = {
    "attendees", "attendees_present", "attendees_absent", "tags",
    "attachments", "issues_discussed", "decisions", "action_items", "projects",
}


def emit(payload: dict, human: str) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    print(human, file=sys.stderr)


def load_config(path: str | None) -> dict:
    if not path:
        return {}
    if yaml is None:
        raise S.ConfigError("PyYAML not installed (pip install pyyaml)")
    return yaml.safe_load(pathlib.Path(path).read_text(encoding="utf-8")) or {}


def classify_folder(folder: pathlib.Path) -> str:
    blob = folder.as_posix()
    hits = [cat for token, cat in FOLDER_TOKENS if token in blob]
    uniq = list(dict.fromkeys(hits))
    if len(uniq) != 1:
        raise S.ConfigError(
            f"ambiguous or missing folder category in {folder} (hits={uniq})")
    return uniq[0]


def meeting_date(folder: pathlib.Path) -> str:
    found = _DATE_RE.findall(folder.as_posix())
    if found:
        return found[-1]
    for path in sorted(folder.iterdir()) if folder.is_dir() else []:
        found = _DATE_RE.findall(path.name)
        if found:
            return found[-1]
    for path in sorted(folder.iterdir()) if folder.is_dir() else []:
        short = _YYMMDD_RE.match(path.name)
        if short:
            yy, mm, dd = short.groups()
            return f"20{yy}-{mm}-{dd}"
    raise S.ConfigError(f"no YYYY-MM-DD date in {folder}")


def find_transcript(folder: pathlib.Path) -> str:
    files = [
        p for p in sorted(folder.glob("*.txt"))
        if p.is_file() and p.parent.name not in {"_prep", "_digest"}
    ]
    if not files:
        return ""
    preferred = [p for p in files if re.search(r"녹취|transcript|notes", p.name, re.I)]
    return str((preferred or files)[0].resolve())


def profile_dir(cfg: dict) -> pathlib.Path:
    raw = str(((cfg.get("project") or {}).get("profile")) or "profiles/_template")
    path = pathlib.Path(raw)
    if not path.is_absolute():
        path = SKILL_ROOT / path
    return path


def convention_mode(cfg: dict, category: str) -> str:
    """AXIS | CHRONOLOGICAL — the one body_mode lookup (Hemingway field + file)."""
    row = (cfg.get("categories") or {}).get(category) or {}
    mode = str(row.get("body_mode") or "chronological")
    return "AXIS" if mode == "axis" else "CHRONOLOGICAL"


def conventions_path(cfg: dict, category: str) -> str:
    axis = convention_mode(cfg, category) == "AXIS"
    name = "conventions.md" if axis else "conventions-draft.md"
    return str((profile_dir(cfg) / name).resolve())


def project_slug(cfg: dict) -> str:
    return str(((cfg.get("project") or {}).get("slug")) or "meeting").strip()


def dest_name(date: str, category: str, cfg: dict) -> str:
    return f"{date} {category} {project_slug(cfg)}.md"


def assert_single_dest(dest: pathlib.Path) -> None:
    """One work-folder MD. Sibling .hemingway.md is not dest (SKILL section 1)."""
    if dest.name.endswith(".hemingway.md"):
        raise S.ConfigError(
            "dest_md is the single work-folder MD; .hemingway.md sibling is forbidden")


def vault_meetings_dir(cfg: dict) -> pathlib.Path:
    paths = cfg.get("paths") or {}
    vault = pathlib.Path(str(paths.get("vault") or "")).expanduser()
    sub = str(paths.get("vault_meetings_subpath") or "meetings")
    return vault / sub


def find_previous(meetings: pathlib.Path, category: str, date: str) -> pathlib.Path | None:
    if not meetings.is_dir():
        return None
    best: tuple[str, pathlib.Path] | None = None
    for path in meetings.glob("*.md"):
        m = _DEST_RE.match(path.name)
        if m:
            d, cat = m.group(1), m.group(2)
        else:
            dm = _DATE_RE.match(path.name)
            if not dm or f" {category} " not in f" {path.stem} ":
                continue
            d, cat = dm.group(1), category
        if cat != category or d >= date:
            continue
        if best is None or d > best[0]:
            best = (d, path)
    return None if best is None else best[1]


def excerpt_linkage(text: str) -> str | None:
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    start = None
    level = 2
    for i, line in enumerate(lines):
        m = _HEADING.match(line)
        if m and m.group(2).strip().startswith("이전 회의 연계"):
            start, level = i, len(m.group(1))
            break
    if start is None:
        return None
    buf = [lines[start]]
    for line in lines[start + 1:]:
        m = _HEADING.match(line)
        if m and len(m.group(1)) <= level:
            break
        buf.append(line)
    return "\n".join(buf).strip() + "\n"


def build_lookback(prev: pathlib.Path | None) -> tuple[str, bool]:
    if prev is None or not prev.is_file():
        return MISSING_PREV + "\n", False
    excerpt = excerpt_linkage(prev.read_text(encoding="utf-8"))
    if not excerpt:
        return "## 이전 회의 연계\n- (직전 노트에 연계 섹션 없음)\n", False
    truncated = len(excerpt) > LOOKBACK_CAP
    if truncated:
        excerpt = excerpt[:LOOKBACK_CAP]
    return excerpt, truncated


def open_actions(text: str) -> list[str]:
    """Unchecked `- [ ]` lines inside the Action section, tagged with their owner H3.

    The section heading may be numbered, emoji-led or Korean (`## 5. Action Items`,
    `## 📌 Action`, `## 액션 아이템`); only H3 sets the owner.
    """
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out: list[str] = []
    in_actions, owner = False, ""
    for line in lines:
        m = _HEADING.match(line)
        if m and len(m.group(1)) <= 2:
            in_actions = bool(_ACTION_SECTION.search(m.group(2)))
            owner = ""
            continue
        if not in_actions:
            continue
        if m and len(m.group(1)) == 3:
            owner = m.group(2).strip()
        elif not m and _OPEN_ACTION.match(line):
            item = line.strip()
            out.append(f"{item} — {owner}" if owner else item)
    return out


def lookback_also(cfg: dict, category: str) -> list[str]:
    spec = (cfg.get("categories") or {}).get(category) or {}
    if not isinstance(spec, dict):
        return []
    return [str(c) for c in (spec.get("lookback_also") or []) if str(c) != category]


def _capped_lines(items: list[str], budget: int) -> list[str]:
    """Whole lines that fit the budget, plus a cut marker line when any were dropped."""
    kept: list[str] = []
    used = 0
    for item in items:
        if used + len(item) + 1 > budget:
            return kept + [CARRY_CUT.format(n=len(items) - len(kept))]
        kept.append(item)
        used += len(item) + 1
    return kept


def carry_block(notes: list[pathlib.Path]) -> str:
    """Open actions per source note, each source capped on its own so a long list
    cannot crowd out another source. Candidates to judge, never actions to copy."""
    found = [(n, open_actions(n.read_text(encoding="utf-8"))) for n in notes]
    found = [(n, items) for n, items in found if items]
    if not found:
        return ""
    budget = CARRY_CAP // len(found)
    parts = [f"### {n.stem}\n" + "\n".join(_capped_lines(items, budget)) for n, items in found]
    return CARRY_HEAD + "\n" + "\n\n".join(parts) + "\n"


def maybe_digest_materials(folder: pathlib.Path) -> None:
    files = [
        p for p in folder.iterdir()
        if p.is_file() and p.suffix.lower() in DECK_SHEET_EXT
    ]
    if not files:
        return
    outdir = folder / "_digest"
    outdir.mkdir(parents=True, exist_ok=True)
    for path in files:
        try:
            MD.digest_file(path, outdir)
        except Exception:
            continue


def collect_digest_path(folder: pathlib.Path) -> str:
    outdir = folder / "_digest"
    if not outdir.is_dir():
        return ""
    hits = sorted(p for p in outdir.glob("*.digest.md") if p.is_file())
    if not hits:
        return ""
    return str(outdir.resolve()) if len(hits) > 1 else str(hits[0].resolve())


def hemingway_task(payload: dict) -> str:
    digest = str(payload.get("digest_path") or "").strip()
    parts = [
        "MODE=MINUTES. Parent writes dest_md once; return body only."
        " No sibling .hemingway.md. No engine-then-rewrite.",
        # Hemingway MINUTES BLOCKs on any missing required field — KeyError here, not there.
        f"run_id={payload['run_id']}",
        f"date={payload['date']}",
        f"category={payload['category']}",
        f"convention={payload['convention_mode']}",
        f"slug={payload['slug']}",
        f"lookback_policy={LOOKBACK_POLICY} — lookback = previous ## 이전 회의 연계 +"
        " `carry 후보` (open actions of previous meetings). Judge each carry item"
        " (금회 논의 / 진행 중 / 완료) in the 연계 section; never copy carry items into"
        " ## Action Items. Previous ## 일정 is out.",
        f"lookback={payload['lookback_path']}",
        f"transcript={payload['transcript_path']}",
        f"conventions={payload['conventions_path']}",
        f"dest_md={payload['dest_md']}",
        f"canvas_title={payload['canvas_title']}",
    ]
    if digest:
        parts.append(f"digest_path={digest}")
    if payload.get("category") == "regular":
        parts.append(
            "density=결정록. 안건당 2~4줄. 발언 순 재연 금지. "
            "정기 본문에 리포트 수치 재수록 금지. "
            "conventions 2026-10-01 regular MUST."
        )
    elif payload.get("category") == "report":
        parts.append(
            "density=리포트. 발언 재연 금지. 안건 2~4줄. 수치 나열은 SMP·방전·수익만. "
            "conventions 2026-09-23 report MUST."
        )
    return " ".join(parts)


def cmd_prep(folder: pathlib.Path, cfg: dict) -> int:
    folder = folder.resolve()
    if not folder.is_dir():
        raise S.ConfigError(f"not a folder: {folder}")
    category = classify_folder(folder)
    date = meeting_date(folder)
    name = dest_name(date, category, cfg)
    dest_md = folder / name
    assert_single_dest(dest_md)
    look_dir = folder / "_prep"
    look_dir.mkdir(parents=True, exist_ok=True)
    look_path = look_dir / "lookback.md"
    meetings = vault_meetings_dir(cfg)
    prev = find_previous(meetings, category, date)
    also = [find_previous(meetings, cat, date) for cat in lookback_also(cfg, category)]
    sources = [p for p in [prev, *also] if p is not None]
    excerpt, truncated = build_lookback(prev)
    carry = carry_block(sources)
    look_path.write_text(excerpt + ("\n" + carry if carry else ""), encoding="utf-8", newline="\n")
    maybe_digest_materials(folder)
    title = R.canvas_title(cfg, category, date)
    vault_dest = vault_meetings_dir(cfg) / name
    payload = {
        "ok": True,
        "phase": "prep",
        "category": category,
        "date": date,
        "slug": project_slug(cfg),
        "run_id": f"prep-{date}-{category}",
        "convention_mode": convention_mode(cfg, category),
        "dest_md": str(dest_md),
        "transcript_path": find_transcript(folder),
        "digest_path": collect_digest_path(folder),
        "lookback_path": str(look_path.resolve()),
        "conventions_path": conventions_path(cfg, category),
        "canvas_title": title,
        "vault_dest": str(vault_dest),
        "lookback_policy": LOOKBACK_POLICY,
        "lookback_sources": [p.name for p in sources],
        "lookback_truncated": truncated,
    }
    payload["hemingway_task"] = hemingway_task(payload)
    (look_dir / "prep.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    emit(payload, f"prep {category} {date} → {dest_md.name}")
    return 0


def parse_dest_name(name: str) -> tuple[str, str, str]:
    m = _DEST_RE.match(name)
    if not m:
        raise S.ConfigError(f"dest filename must be 'YYYY-MM-DD category slug.md': {name}")
    return m.group(1), m.group(2), m.group(3)


def _split_fm(text: str) -> tuple[dict[str, str], str, list[str], dict[str, list[str]]]:
    """-> (first-line values, body, key order, continuation lines per key).

    Continuation lines (block lists, folded scalars) ride along verbatim: dropping
    them on rewrite silently deletes a block-style `attendees_present:` list.
    """
    lines = text.replace("\r\n", "\n").split("\n")
    if not lines or lines[0].strip() != "---":
        return {}, text, [], {}
    end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
    if end is None:
        return {}, text, [], {}
    order: list[str] = []
    meta: dict[str, str] = {}
    extra: dict[str, list[str]] = {}
    current = None
    for line in lines[1:end]:
        if ":" in line and not line.startswith((" ", "\t", "-")):
            key, val = line.split(":", 1)
            current = key.strip()
            meta[current] = val.strip()
            if current not in order:
                order.append(current)
        elif current is not None:
            extra.setdefault(current, []).append(line)
    body = "\n".join(lines[end + 1:])
    return meta, body, order, extra


def _is_empty(val: str | None, extra: list[str] | None = None) -> bool:
    if extra and any(line.strip() for line in extra):
        return False
    return val is None or str(val).strip() in ("", "~", "null", "None")


def _people_additions(meta, extra, parsed, body, cfg) -> dict[str, str]:
    """Roster-backed attendee/mention links to write (empty keys, or topping up `mentioned`)."""
    paths = cfg.get("paths") or {}
    vault = paths.get("vault")
    if not vault:
        return {}
    sub = str(paths.get("people_subpath") or FM.PEOPLE_SUBPATH)
    roster = FM.person_names(pathlib.Path(vault), sub)
    if not roster:
        return {}
    people_keys = ("chair", "attendees_present", "attendees_absent", "mentioned", "attendees")
    linked = FM.linked_names([parsed.get(k) for k in people_keys])
    derived = FM.derive_people(body, roster, linked)
    out: dict[str, str] = {}
    for key in ("attendees_present", "attendees_absent"):
        if derived[key] and (_is_empty(meta.get(key), extra.get(key)) or meta.get(key) == "[]"):
            out[key] = FM.render_links(derived[key])
    existing = parsed.get("mentioned")
    if derived["mentioned"] and not extra.get("mentioned"):
        if not existing:
            out["mentioned"] = FM.render_links(derived["mentioned"])
        elif isinstance(existing, list):
            merged = [str(v) for v in existing] + [f"[[{n}]]" for n in derived["mentioned"]]
            out["mentioned"] = "[" + ", ".join(FM.yaml_scalar(v) for v in merged) + "]"
    return out


def _b2c_only_names(cfg: dict) -> set[str]:
    paths = cfg.get("paths") or {}
    vault = paths.get("vault")
    if not vault:
        return set()
    return FM.b2c_only_names(pathlib.Path(vault), str(paths.get("b2c_subpath") or FM.B2C_SUBPATH))


def cmd_sync_fm(doc: pathlib.Path, cfg: dict) -> int:
    """Idempotent: fills only empty keys, so a re-run after approve keeps the source hash."""
    doc = doc.resolve()
    if not doc.is_file():
        raise S.ConfigError(f"not a file: {doc}")
    date, category, _slug = parse_dest_name(doc.name)
    required = list((cfg.get("vault_frontmatter") or {}).get("required") or [])
    text = doc.read_text(encoding="utf-8")
    meta, body, order, extra = _split_fm(text)
    block = []
    for k in order:
        block.append(f"{k}: {meta[k]}")
        block.extend(extra.get(k, []))
    parsed = FM.parse_block(block)
    tokens = {"date": date, "category": category}
    for key in required:
        if key not in order:
            order.append(key)
        if not _is_empty(meta.get(key), extra.get(key)):
            continue
        if key in _LIST_KEYS:
            meta[key] = "[]"
        elif key in tokens:
            meta[key] = tokens[key]
        else:
            meta[key] = ""
    # `type` is the vault taxonomy name, not the category (rules.yaml: `meeting`).
    if meta.get("type") != FM.MEETING_TYPE:
        meta["type"] = FM.MEETING_TYPE
        extra.pop("type", None)
        if "type" not in order:
            order.append("type")
    # A blank or shifted description is read by `^description:\s*(.+)$` consumers
    # as the NEXT frontmatter line (`projects: []`) — never leave it blank.
    desc = str(parsed.get("description") or "").strip()
    if _is_empty(meta.get("description"), extra.get("description")) or FM.is_shifted_description(desc):
        extra.pop("description", None)
        meta["description"] = FM.yaml_scalar(FM.derive_description(parsed, body, date, category))
        if "description" not in order:
            order.append("description")
    for key, value in _people_additions(meta, extra, parsed, body, cfg).items():
        meta[key] = value
        if key not in order:
            order.append(key)
    # Empty action_items / decisions are filled from the body; an author's value is never overwritten.
    for key, derived in (("action_items", FM.derive_action_items(body)),
                         ("decisions", FM.derive_decisions(body))):
        if derived and (_is_empty(meta.get(key), extra.get(key)) or meta.get(key) == "[]"):
            extra.pop(key, None)
            meta[key] = FM.render_list(derived)
            if key not in order:
                order.append(key)
    # A link whose only card is a B2C customer card must name the card (Obsidian ignores aliases).
    b2c = _b2c_only_names(cfg)
    if b2c:
        for key in ("chair", "attendees", "attendees_present", "attendees_absent", "mentioned"):
            if key in meta:
                meta[key] = FM.rewrite_b2c_links(meta[key], b2c)
                if key in extra:
                    extra[key] = [FM.rewrite_b2c_links(line, b2c) for line in extra[key]]
        body = FM.rewrite_b2c_links(body, b2c)
    lines = ["---"]
    for k in order:
        lines.append(f"{k}: {meta[k]}")
        lines.extend(extra.get(k, []))
    lines.append("---")
    doc.write_text("\n".join(lines) + "\n" + body.lstrip("\n"), encoding="utf-8", newline="\n")
    emit({"ok": True, "doc": str(doc), "date": date, "category": category},
         f"sync-fm {doc.name}")
    return 0


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8")
            except (ValueError, OSError):
                pass
    argv = list(sys.argv[1:] if argv is None else argv)
    try:
        if argv and argv[0] == "sync-fm":
            p = argparse.ArgumentParser(prog="mm_prep sync-fm")
            p.add_argument("--doc", required=True)
            p.add_argument("--config", required=True)
            args = p.parse_args(argv[1:])
            return cmd_sync_fm(pathlib.Path(args.doc), load_config(args.config))
        p = argparse.ArgumentParser(prog="mm_prep")
        p.add_argument("--folder", required=True)
        p.add_argument("--config", required=True)
        args = p.parse_args(argv)
        return cmd_prep(pathlib.Path(args.folder), load_config(args.config))
    except S.MmError as exc:
        emit({"ok": False, "error": type(exc).__name__, "detail": str(exc)}, f"ERROR: {exc}")
        return exc.exit_code


if __name__ == "__main__":
    sys.exit(main())
