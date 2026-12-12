#!/usr/bin/env python3
"""mm_ship — compose approve → canvas → vault copy → gmail draft → close.

Parent calls `mm_run.py ship --user-go`. No coordinator bot. No MCP hunt.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import pathlib
import shutil
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import mm_prep as P  # noqa: E402
import mm_run as R  # noqa: E402
import mm_state as S  # noqa: E402
import mm_topics as T  # noqa: E402
import share_guard  # noqa: E402
import publish_canvas as PC  # noqa: E402
import publish_gmail_draft as PG  # noqa: E402


@contextlib.contextmanager
def _quiet_stdout():
    buf = io.StringIO()
    old = sys.stdout
    sys.stdout = buf
    try:
        yield buf
    finally:
        sys.stdout = old


def publish_canvas_once(*, file, title, user_id, bot_dm_id="", dest="",
                        readback_out=None) -> tuple[int, dict]:
    """One canvases.create. Tests spy this name. Never a second call on failure."""
    token = PC.load_token()
    out = pathlib.Path(readback_out) if readback_out else None
    return PC.publish(
        file_path=pathlib.Path(file),
        title=title,
        user_id=user_id,
        bot_dm_id=bot_dm_id or "",
        dest=dest or user_id,
        readback_out=out,
        token=token,
    )


def publish_gmail_draft_once(*, file, readback_out) -> tuple[int, dict]:
    """One drafts.create. Tests spy this name. Never a second call on failure."""
    token = PG.load_token()
    out = pathlib.Path(readback_out) if readback_out else None
    try:
        return PG.publish(
            file_path=pathlib.Path(file),
            readback_out=out,
            token=token,
        )
    except RuntimeError:
        return PG.EXIT_BLOCKED, PG._base(reason="api_error")


def _ns(a, **extra) -> argparse.Namespace:
    fields = dict(
        doc=a.doc, config=a.config, lease=getattr(a, "lease", None),
        include_optional=False, owner=None, preapproved=False,
        dest="", user_ids="", url=None, confirmed=False,
        user_asked_channel=False, artifact=None, id=None,
        body_file=None, readback_file=None, category=None,
        add=None, done=None, waive=None, reason=None, non_blocking=False,
    )
    fields.update(extra)
    return argparse.Namespace(**fields)


def _call(func, a, **extra) -> dict:
    with _quiet_stdout() as buf:
        func(_ns(a, **extra))
    text = buf.getvalue().strip()
    return json.loads(text) if text else {}


def _category_and_date(doc: pathlib.Path) -> tuple[str, str]:
    prep = doc.parent / "_prep" / "prep.json"
    if prep.is_file():
        data = json.loads(prep.read_text(encoding="utf-8"))
        cat, date = data.get("category"), data.get("date")
        if cat:
            if not date:
                try:
                    date, _, _ = P.parse_dest_name(doc.name)
                except S.ConfigError:
                    date = ""
            return str(cat), str(date or "")
    return P.parse_dest_name(doc.name)[1], P.parse_dest_name(doc.name)[0]


def _vault_dest(doc: pathlib.Path, cfg: dict, category: str, date: str) -> pathlib.Path:
    prep = doc.parent / "_prep" / "prep.json"
    if prep.is_file():
        raw = json.loads(prep.read_text(encoding="utf-8")).get("vault_dest")
        if raw:
            return pathlib.Path(raw)
    return P.vault_meetings_dir(cfg) / P.dest_name(date, category, cfg)


def _channels(cfg: dict) -> tuple[str, str]:
    ch = cfg.get("channels") or {}
    return str(ch.get("slack_user_id") or "").strip(), str(ch.get("slack_bot_dm_id") or "").strip()


def _dest_share_check(cfg: dict, user: str, bot_dm: str) -> None:
    plan = {
        "slack_user_id": user,
        "slack_bot_dm_id": bot_dm,
        "canvas": {
            "attempted": True,
            "destination": user,
            "user_ids": [user],
            "claim_success": False,
        },
    }
    viol = share_guard.check_plan(share_guard.merge_config(plan, cfg))
    if viol:
        raise S.ShareBlocked(", ".join(viol))


def _snapshot(a) -> pathlib.Path:
    ws = R.Workspace(a.doc, R.runtime_opt(R.load_config(a.config), "state_dir", R.DEFAULT_STATE_DIR))
    _doc_id, run_id, _manifest = ws.load_run()
    return ws.run_dir(run_id) / "source.md"


def _manifest(a) -> dict:
    ws = R.Workspace(a.doc, R.runtime_opt(R.load_config(a.config), "state_dir", R.DEFAULT_STATE_DIR))
    _doc_id, _run_id, manifest = ws.load_run()
    return manifest


def _run_id(a) -> str:
    return _manifest(a)["run_id"]


def _ship_canvas(a, cfg: dict, title: str) -> dict:
    user, bot_dm = _channels(cfg)
    if not user:
        raise S.ConfigError("ship canvas needs channels.slack_user_id")
    _dest_share_check(cfg, user, bot_dm)
    gated = _call(R.cmd_gate, a, artifact="canvas")
    if gated.get("action") != "create":
        verified = gated.get("artifact_status") == "readback_verified"
        return {"skipped": "readback", "action": "readback",
                "openable": verified, "ok": verified,
                "canvas_id": gated.get("external_id"), "url": None}
    ws = R.Workspace(a.doc, R.runtime_opt(cfg, "state_dir", R.DEFAULT_STATE_DIR))
    _doc_id, run_id, _m = ws.load_run()
    canvas_md = ws.run_dir(run_id) / "rendered" / "canvas.md"
    readback = ws.run_dir(run_id) / "readback" / "canvas.txt"
    readback.parent.mkdir(parents=True, exist_ok=True)
    _code, payload = publish_canvas_once(
        file=str(canvas_md), title=title, user_id=user, bot_dm_id=bot_dm,
        dest=user, readback_out=str(readback),
    )
    canvas_id = str(payload.get("canvas_id") or "").strip()
    openable = bool(payload.get("openable"))
    if canvas_id:
        rec_url = (payload.get("url") or "") if openable else ""
        _call(R.cmd_record, a, artifact="canvas", id=canvas_id,
              body_file=str(canvas_md), url=rec_url, dest=user, user_ids=user)
    if not openable:
        return {"ok": False, "openable": False, "reason": payload.get("reason"),
                "canvas_id": canvas_id or None, "url": None}
    _call(R.cmd_verify, a, artifact="canvas", readback_file=str(readback))
    return {"ok": True, "openable": True, "canvas_id": canvas_id,
            "url": payload.get("url")}


def _ship_vault(a, cfg: dict, vault_dest: pathlib.Path) -> None:
    gated = _call(R.cmd_gate, a, artifact="vault")
    if gated.get("action") != "create":
        return
    snap = _snapshot(a)
    vault_dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(snap, vault_dest)
    _call(R.cmd_record, a, artifact="vault", id=str(vault_dest.resolve()),
          body_file=str(snap))
    _call(R.cmd_verify, a, artifact="vault", readback_file=str(vault_dest))


def _gmail_file_fallback(a, gmail: pathlib.Path) -> dict:
    """Write .eml, do not claim inbox, do not verify as sent."""
    eml = gmail.with_suffix(".eml")
    shutil.copyfile(gmail, eml)
    eml_path = str(eml.resolve())
    viol = share_guard.check_plan({
        "gmail": {
            "attempted": True, "draft_id": "", "confirmed": False,
            "claim_inbox": False, "eml_path": eml_path,
        },
    })
    if viol:
        raise S.ShareBlocked(", ".join(viol))
    _call(R.cmd_manual, a, add=f"gmail file fallback — send {eml.name} manually (not inbox)")
    return {
        "ok": False, "file_fallback": True, "claim_inbox": False,
        "eml_path": eml_path, "readback_verified": False, "manual_required": True,
        "confirmed": False, "draft_id": None,
    }


def _ship_gmail(a, cfg: dict) -> dict:
    """Publisher once; file fallback only on no_token. Complete only if confirmed."""
    ws = R.Workspace(a.doc, R.runtime_opt(cfg, "state_dir", R.DEFAULT_STATE_DIR))
    _doc_id, run_id, _m = ws.load_run()
    gmail = ws.run_dir(run_id) / "rendered" / "gmail.md"
    if not gmail.is_file():
        return {"ok": False, "missing": True}
    gated = _call(R.cmd_gate, a, artifact="gmail")
    if gated.get("action") != "create":
        verified = gated.get("artifact_status") == "readback_verified"
        draft_id = gated.get("external_id")
        return {
            "ok": verified, "skipped": "readback", "action": "readback",
            "draft_id": draft_id, "confirmed": verified, "claim_inbox": verified,
        }
    readback = ws.run_dir(run_id) / "readback" / "gmail.txt"
    readback.parent.mkdir(parents=True, exist_ok=True)
    _code, payload = publish_gmail_draft_once(
        file=str(gmail), readback_out=str(readback),
    )
    draft_id = str(payload.get("draft_id") or "").strip()
    if payload.get("reason") == "no_token":
        return _gmail_file_fallback(a, gmail)
    confirmed = bool(payload.get("confirmed") and payload.get("ok"))
    if confirmed:
        viol = share_guard.check_plan({
            "gmail": {
                "attempted": True, "draft_id": draft_id, "confirmed": True,
                "claim_inbox": True,
            },
        })
        if viol:
            raise S.ShareBlocked(", ".join(viol))
        _call(R.cmd_record, a, artifact="gmail", id=draft_id,
              body_file=str(gmail), confirmed=True)
        rb = payload.get("readback_path") or str(readback)
        _call(R.cmd_verify, a, artifact="gmail", readback_file=str(rb))
        return {
            "ok": True, "draft_id": draft_id, "confirmed": True,
            "claim_inbox": True, "message_id": payload.get("message_id"),
        }
    if draft_id:
        _call(R.cmd_record, a, artifact="gmail", id=draft_id, body_file=str(gmail))
    return {
        "ok": False, "draft_id": draft_id or None, "confirmed": False,
        "claim_inbox": False, "reason": payload.get("reason"),
        "file_fallback": False,
    }


def _topic_sync_gate(a, cfg: dict, vault_dest: pathlib.Path) -> dict | None:
    """Phase 6.5 as a ledger duty: one blocking item per unresolved topic.

    Returns None when the gate passes (or topics_moc is unset), else the pending
    summary. Items are closed here once the topic cites the minutes; a deliberate
    noise decision is `mm_run.py manual --waive <id> --reason ...` (stays done).
    """
    if not T.enabled(cfg):
        return None
    snap = vault_dest if vault_dest.is_file() else _snapshot(a)
    body = snap.read_text(encoding="utf-8")
    pending = T.unresolved_topics(cfg, vault_dest.stem, body)
    plan = T.plan_ledger_changes(_manifest(a), pending)
    reasons = {p["topic"]: p["reason"] for p in pending}
    for entry in plan["add"]:
        _call(R.cmd_manual, a, add=T.item_text(entry["topic"], vault_dest.stem, entry["reason"],
                                               (cfg.get("paths") or {}).get("topics_moc", "")))
    for item_id in plan["done"]:
        _call(R.cmd_manual, a, done=item_id)
    if not plan["blocked"]:
        return None
    return {"meeting": vault_dest.stem,
            "pending": [{"topic": t, "reason": reasons[t]} for t in plan["blocked"]]}


def _work_sync_gate(a, cfg: dict, vault_dest: pathlib.Path) -> dict | None:
    """Work sync as a ledger duty: one blocking item per open work note the minutes touch.

    Returns None when the gate passes (or work_dir is unset), else the pending summary.
    An item closes once the note cites the minutes outside its generated block; a meeting
    that moves no work is waived as noise (`mm_run.py manual --waive <id> --reason ...`).
    """
    if not T.work_enabled(cfg):
        return None
    snap = vault_dest if vault_dest.is_file() else _snapshot(a)
    body = snap.read_text(encoding="utf-8")
    pending = T.unresolved_work(cfg, vault_dest.stem, body)
    plan = T.plan_ledger_changes(_manifest(a), pending, T.WORK_ITEM_RE)
    by_name = {p["topic"]: p for p in pending}
    rule = str((cfg.get("paths") or {}).get("work_rule") or "")
    for entry in plan["add"]:
        _call(R.cmd_manual, a, add=T.work_item_text(entry, vault_dest.stem, rule))
    for item_id in plan["done"]:
        _call(R.cmd_manual, a, done=item_id)
    if not plan["blocked"]:
        return None
    return {"meeting": vault_dest.stem, "rule": rule,
            "pending": [{k: by_name[t][k] for k in ("topic", "path", "kind", "reason")}
                        for t in plan["blocked"]]}


def _payload(a, cfg: dict, title: str, vault_dest: pathlib.Path, canvas: dict | None,
             status: str, ok: bool, extra: dict | None = None) -> dict:
    artifacts = {}
    run_id = None
    try:
        man = _manifest(a)
        run_id = man.get("run_id")
        artifacts = {k: v.get("status") for k, v in (man.get("artifacts") or {}).items()}
        status = man.get("status") or status
    except S.ConfigError:
        pass
    out = {
        "ok": ok, "run_id": run_id, "status": status,
        "canvas_title": title, "canvas": canvas,
        "vault_dest": str(vault_dest), "artifacts": artifacts,
    }
    if extra:
        out.update(extra)
    return out


def cmd_ship(a) -> int:
    if not getattr(a, "user_go", False):
        raise S.ConfigError("ship requires --user-go")
    cfg = R.load_config(a.config)
    doc = pathlib.Path(a.doc)
    category, date = _category_and_date(doc)
    title = R.canvas_title(cfg, category, date)
    vault_dest = _vault_dest(doc, cfg, category, date)
    canvas_info: dict | None = None
    share_extra: dict | None = None
    try:
        with _quiet_stdout():
            P.cmd_sync_fm(doc, cfg)
        already = bool(getattr(a, "already_approved", False))
        lease = getattr(a, "lease", None)
        if already:
            if not lease:
                raise S.ConfigError("ship --already-approved requires --lease")
        else:
            approved = _call(R.cmd_approve, a, category=category)
            a.lease = approved.get("lease")
        plan = set(_manifest(a)["plan"])
        if "canvas" in plan or "gmail" in plan:
            _call(R.cmd_render_share, a)
        if "canvas" in plan:
            canvas_info = _ship_canvas(a, cfg, title)
            if not canvas_info.get("openable"):
                out = _payload(a, cfg, title, vault_dest, canvas_info, "publishing", False)
                R.emit(out, "ship canvas not openable — no URL, no second create")
                return 8 if canvas_info.get("reason") else 7
        if "vault" in plan:
            _ship_vault(a, cfg, vault_dest)
        if "gmail" in plan:
            gmail_ship = _ship_gmail(a, cfg)
            if gmail_ship.get("missing"):
                out = _payload(a, cfg, title, vault_dest, canvas_info, "publishing", False)
                R.emit(out, "ship gmail required but rendered/gmail.md missing")
                return 7
            if gmail_ship.get("file_fallback"):
                extra = {
                    "eml_path": gmail_ship.get("eml_path"),
                    "claim_inbox": False,
                    "gmail": gmail_ship,
                }
                out = _payload(a, cfg, title, vault_dest, canvas_info,
                               "publishing", False, extra)
                R.emit(out, "ship gmail file fallback — eml_path only, not inbox, not complete")
                return 7
            if not gmail_ship.get("ok"):
                extra = {
                    "claim_inbox": False,
                    "gmail": gmail_ship,
                }
                out = _payload(a, cfg, title, vault_dest, canvas_info,
                               "publishing", False, extra)
                R.emit(out, "ship gmail not confirmed — no second create, not complete")
                return 8
            extra_ok = {
                "claim_inbox": True,
                "gmail": gmail_ship,
            }
            share_extra = extra_ok
        topic_gate = _topic_sync_gate(a, cfg, vault_dest)
        work_gate = _work_sync_gate(a, cfg, vault_dest)
        if topic_gate or work_gate:
            extra = {k: v for k, v in (("topic_sync", topic_gate), ("work_sync", work_gate)) if v}
            out = _payload(a, cfg, title, vault_dest, canvas_info, "publishing", False, extra)
            R.emit(out, "ship topic/work sync pending — append timeline lines, apply the work "
                        "rule, or waive as noise, then re-run ship --already-approved --lease")
            return 7
        _call(R.cmd_close, a)
        out = _payload(a, cfg, title, vault_dest, canvas_info, "complete", True, share_extra)
        R.emit(out, f"ship complete {out.get('run_id')}")
        return 0
    except S.MmError as exc:
        extra = {"error": type(exc).__name__, "detail": str(exc)}
        status = "blocked"
        try:
            status = _manifest(a).get("status") or status
        except S.ConfigError:
            pass
        R.emit(_payload(a, cfg, title, vault_dest, canvas_info, status, False, extra),
               f"ship blocked: {exc}")
        return exc.exit_code
