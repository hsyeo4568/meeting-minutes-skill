# -*- coding: utf-8 -*-
"""SKILL.md router contracts: short, gated refs, share-check stays, no always-on ontology."""
from pathlib import Path

from _profile import profile_text

ROOT = Path(__file__).resolve().parent.parent
SKILL = (ROOT / "SKILL.md").read_text(encoding="utf-8")


def test_skill_stays_a_short_router():
    n = len(SKILL.splitlines())
    assert n <= 120, f"SKILL.md bloated to {n} lines (router budget 120)"


def test_skill_keeps_share_check_exit_8():
    assert "share-check" in SKILL
    assert "slack_bot_dm_id" in SKILL
    assert "Exit 8" in SKILL
    assert "mm_run.py share-check" in SKILL
    assert "user_ids" in SKILL
    assert "{{slack_user_id}}" in SKILL


def test_skill_md_first_gate_stays():
    assert "mm_run.py approve" in SKILL
    assert "gate" in SKILL and "verify" in SKILL
    assert "snapshot_path" in SKILL


def test_ontology_and_phase7_are_opt_in_not_boot():
    boot = SKILL.split("## 1.")[0]
    assert "Do not detect `ontology`" in boot
    assert "Do not run phase 7" in boot
    assert "default OFF" in SKILL
    assert "Ontology 연동" not in SKILL


def test_boot_does_not_always_load_engine_refs_or_vault():
    boot = SKILL.split("## 1.")[0]
    assert "Do not Read writing-principles" in boot
    assert "Do **not** reread the vault" in SKILL or "not reread the vault" in SKILL
    assert "current phase heading" in SKILL


def test_after_approve_follow_section_4():
    assert "do **not** open `pipeline.md`" in SKILL
    assert "Follow §4" in SKILL
    assert "never `user_ids`-only" in SKILL
    share = SKILL.split("## 4.")[1].split("## 5.")[0]
    assert "publish_canvas.py" in share
    assert "python scripts/publish_canvas.py" in share
    assert "read_canvas" not in share
    assert "create_canvas" not in share
    assert "openable" in share
    assert "권한 없음" in share
    assert "access.set" in share
    assert "access_user_ids" in share
    assert "no Recreate" in share
    assert "post-create check = `canvas_id` only" not in share


def test_share_path_is_python_publisher_not_mcp():
    """2026-08-31: share must not hunt Slack MCP / GetDynamicTools / plugin schema."""
    boot = SKILL.split("## 1.")[0]
    share = SKILL.split("## 4.")[1].split("## 5.")[0]
    assert "GetDynamicTools" not in SKILL
    assert "plugin-slack-slack" not in SKILL
    assert "read_canvas" not in SKILL
    assert "create_canvas" not in SKILL
    assert "Do not detect Slack MCP" in boot
    assert "Ban schema rediscovery" in share
    assert "publish_canvas.py" in share
    assert "SLACK_BOT_TOKEN" in share
    assert "never vault-embed" in share
    assert "--readback-out" in share
    assert "MCP read" not in SKILL


def test_tooling_and_skill_do_not_teach_mcp_read_as_verify():
    """Doom: SKILL/tooling must not teach read_canvas / GetDynamicTools / MCP read as verify."""
    tooling = (ROOT / "references" / "engine" / "tooling.md").read_text(encoding="utf-8")
    for text in (SKILL, tooling):
        assert "read_canvas" not in text
        assert "GetDynamicTools" not in text
        assert "MCP read" not in text


ENGINE_SHARE_DOCS = (
    ROOT / "references" / "engine" / "pipeline.md",
    ROOT / "references" / "engine" / "RUNTIME-PROTOCOL.md",
    ROOT / "references" / "engine" / "CONTRACT.md",
)
MCP_CANVAS_TEACH = ("create_canvas", "read_canvas", "GetDynamicTools")


def test_engine_docs_teach_python_publisher_not_mcp_canvas():
    """Lane 1: pipeline / RUNTIME-PROTOCOL / CONTRACT must not revert to MCP canvas.

    HEAD b1f39f9 still taught create_canvas/read_canvas in pipeline + RUNTIME-PROTOCOL
    and lacked publish_canvas.py in all three. SKILL.md / tooling.md-only checks
    stayed green on that wander path.
    """
    for path in ENGINE_SHARE_DOCS:
        text = path.read_text(encoding="utf-8")
        for banned in MCP_CANVAS_TEACH:
            assert banned not in text, f"{path.name} still teaches {banned}"
        assert "publish_canvas.py" in text, f"{path.name} lost publish_canvas.py"


def test_example_config_slack_mcp_is_not_auto():
    example = (ROOT / "config.example.yaml").read_text(encoding="utf-8")
    assert "slack_mcp: auto" not in example


def test_setup_does_not_autodetect_slack_mcp_or_canvas():
    setup = (ROOT / "SETUP.md").read_text(encoding="utf-8")
    assert "시작 시 자동 감지" not in setup
    sec3 = setup.split("## 3.")[1].split("## 4.")[0]
    assert "Slack MCP 탐색 금지" in sec3
    intro = sec3.split("|")[0]
    assert "Slack Canvas" in intro or "Slack MCP" in intro
    assert "감지하지 않음" in intro


def test_md_first_and_failpath_do_not_skip_acl_before_url():
    """§2 / fail-path / pipeline must not teach canvas_id → URL without ACL/openable."""
    skill2 = SKILL.split("## 2.")[1].split("## 3.")[0]
    assert "canvas_id → URL" not in skill2
    assert "§4" in skill2
    assert "before URL" in skill2

    pipeline = (ROOT / "references" / "engine" / "pipeline.md").read_text(encoding="utf-8")
    assert "canvas_id → URL" not in pipeline
    banner = pipeline.split("## 1.")[0]
    assert "Follow §4" in banner
    assert "openable" in banner
    assert "before URL" in banner
    assert "ACL" in banner or "access_user_ids" in banner

    runtime = (ROOT / "references" / "engine" / "RUNTIME-PROTOCOL.md").read_text(
        encoding="utf-8"
    )
    assert "Show Canvas URL only after dest-check 0, one create, and `canvas_id`" not in runtime
    assert "fix dest and dest-check again" not in runtime
    assert "canvas.user_not_on_acl" in runtime
    assert "access.set" in runtime
    assert "openable" in runtime
    rules = runtime.split("## Rules for the agent")[1].split("## Hash domain")[0]
    assert "access_user_ids" in rules
    assert "openable" in rules

    tooling = (ROOT / "references" / "engine" / "tooling.md").read_text(encoding="utf-8")
    assert "post-create `canvas_id` only → **then URL**" not in tooling
    assert "canvas.user_not_on_acl" in tooling
    assert "access.set" in tooling
    assert "Dest-check does not prove the user can open" in tooling
    assert "Dest-check before create exists so this never happens after approve" not in tooling
    assert "publish_canvas.py" in tooling
    assert "MCP `create_canvas`" not in tooling
    fail = [ln for ln in tooling.splitlines() if "권한 없음" in ln]
    assert fail, "tooling.md lost the 권한 없음 fail-path"
    assert any("access.set" in ln and "no Recreate" in ln and "no URL" in ln for ln in fail)


def test_recording_first_forbids_dual_source_compare():
    """Materials vs transcript: write the recording only. No 자료/녹취 pairs."""
    draft = profile_text("conventions-draft.md")
    pipeline = (ROOT / "references" / "engine" / "pipeline.md").read_text(encoding="utf-8")
    structure = profile_text("structure.md")
    publish = profile_text("conventions-publish.md")
    wp = (ROOT / "references" / "engine" / "writing-principles.md").read_text(
        encoding="utf-8"
    )

    assert "Recording-first" in SKILL
    assert "녹취만" in SKILL
    assert "dual-cite" in SKILL

    assert "녹취만" in draft
    assert "자료 vs 녹취" in draft
    assert "비교쌍 금지" in draft
    assert "과압축 금지" in draft
    assert "1줄 헤드라인" in draft
    assert "발언 순 재연" in draft
    assert "리포트" in draft and "재수록" in draft
    assert "writing-principles.md" not in draft

    assert "record both with their sources" not in pipeline
    assert "do not silently pick one" not in pipeline
    assert "Recording-first" in pipeline
    assert "write the recording only" in pipeline
    assert "Numbers are quoted, never recomputed" in pipeline
    assert "publish_canvas.py" in pipeline

    canvas = structure.split("## Canvas 본문 구조")[1].split("## 타입별")[0]
    assert "안건당 1~3줄." not in canvas
    assert "축당 1~3줄" not in structure
    assert "헤드라인" in canvas and "강제 금지" in canvas
    assert "이전 회의 연계" in canvas
    assert "핵심 논의" in canvas

    assert "이전 회의 연계" in publish and "덤프 생략" in publish
    assert "안건당 1줄 헤드라인 금지" in publish
    assert "이를 **요약**해" not in publish

    assert "record both with their sources" not in wp
    assert "Recording-first" in wp
    assert "do not load this file at draft" in wp


def test_skill_names_mm_prep_and_ship_user_go():
    """Parent must not rediscover CLI at share: prep then ship --user-go."""
    assert "mm_prep.py" in SKILL
    assert "mm_run.py ship" in SKILL
    assert "--user-go" in SKILL
    assert "hemingway_task" in SKILL


def test_skill_gmail_file_fallback_is_not_complete():
    share = SKILL.split("## 4.")[1].split("## 5.")[0]
    assert "status=complete" in share
    assert ".eml" in share or "eml" in share
    assert "fallback" in share.lower()
    assert "not inbox" in share
    assert "not `status=complete`" in share or "not status=complete" in share
    assert "완료" in share


def test_skill_names_gmail_publisher_not_mcp_detect():
    """Gmail share is publish_gmail_draft.py. Boot must not hunt gmail_mcp."""
    boot = SKILL.split("## 1.")[0]
    share = SKILL.split("## 4.")[1].split("## 5.")[0]
    assert "publish_gmail_draft.py" in SKILL
    assert "python scripts/publish_gmail_draft.py" in share
    assert "--file" in share
    assert "--readback-out" in share
    assert "GMAIL_OAUTH_TOKEN" in share
    assert "detect `gmail_mcp`" not in boot
    assert "gmail_mcp" not in boot
    assert "Do not detect Gmail MCP" in boot or "Do not detect `gmail_mcp`" in boot


def test_skill_draft_does_not_require_pipeline_md_before_hemingway():
    """2026-09-01: draft path is mm_prep JSON → Hemingway. Do not Read pipeline.md first."""
    pre_share = SKILL.split("## 4.")[0]
    assert "Read `pipeline.md`" not in pre_share
    assert "open `references/engine/pipeline.md`" not in pre_share
    assert "mm_prep.py" in pre_share
