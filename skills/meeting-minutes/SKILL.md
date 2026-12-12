---
name: meeting-minutes
description: "회의록 자동화 엔진 — 녹취(.txt)/노트 → 회의록 작성·공유·정본 저장. Use when \"회의록 작성/정리/만들어줘\", minutes 생성, 데일리/정기/워크샵 산출물. 카테고리 분기(데일리=팀챗 MD / 정기=Canvas+메일 / 워크샵=Canvas) + Vault 정본. config.yaml + profile. NOT 녹취 원문 교정(→stt-transcript-fix), 표 양식 PPT(→meeting-minutes-ppt). 도구 없으면 파일 fallback."
argument-hint: "[source-file | folder]"
---

# meeting-minutes (generic engine)

Config-driven. Proper nouns live in `config.yaml` + `profiles/<active>/`.

```
/meeting-minutes [source-file]
/meeting-minutes [folder]
/meeting-minutes
```

## 0. Boot — config → category (stop; do not dump the rest)

**Stop after this section.** Do not Read writing-principles / pipeline / CONTRACT / RUNTIME-PROTOCOL / tooling / SETUP / the vault / glossary / contacts / ontology until a later phase names them.

1. **config.yaml** at skill root. Absent → `ONBOARDING.md` interview. Keys: `identity paths project.profile categories channels tools locale`.
2. **Category first via prep, not vault reread.** `python scripts/mm_prep.py --folder <folder> --config config.yaml` → JSON. Profile (narrow, only if prep cannot classify): `profiles/<name>/structure.md` — Read only `## 회의 카테고리` through `### 판별 신호` (stop before `## 카테고리별 섹션 순서`).
3. **Tools:** **Do not detect Gmail MCP.** **Do not detect Slack MCP.** Canvas/Gmail = `publish_canvas.py`/`publish_gmail_draft.py` (§4). **Do not detect `ontology` or `qmd` at boot. Do not run phase 7.** Missing tool → file fallback, never fail.

## 1. Draft — Hemingway first

`body_mode` from config (`chronological` | `axis`). Hemingway-first for **all categories** (daily/regular/report/workshop/external/verification/internal). Do **not** load `writing-principles.md` before Task `hemingway`. Do **not** load `conventions.md` at draft start. Chronological Hemingway reads `conventions-draft.md` only (do not Read `conventions.md`). Axis (workshop/external/internal) reads full `conventions.md` (past `## 축·워크샵·외부·발행`). Hemingway writes the only body from that file. Load `writing-principles.md` **only if Hemingway is unavailable**. Do **not** load `domain-glossary.md` or `contacts.md` until cross-check (after a body exists). Not `conventions-publish.md`.
Recording-first: 자료 vs 녹취 → 녹취만 (no dual-cite pairs; `conventions-draft.md`).

Do **not** reread the vault. Lookback = `lookback_path` only: previous `## 이전 회의 연계` + `carry 후보` (open actions; judge each, never copy into `## Action Items`) — not the full previous vault. Missing previous → `직전 회의록 미탐지 — 수동 확인 필요`.

After boot: `mm_prep.py` JSON (`hemingway_task`, `dest_md`, `lookback_path`, `conventions_path`, `canvas_title`, `vault_dest`). do **not** write a full engine minutes then rewrite. First work-folder MD = Hemingway voice, filename `YYYY-MM-DD <category> <slug>.md`. No required sibling `.hemingway.md`. Task `hemingway` payload = `hemingway_task` only = lookback excerpt + paths (transcript if stamp=1, materials, mail, chronological=`conventions-draft.md` / axis=`conventions.md`). Do **not** put a structured transcript-facts / agenda outline in the Task prompt — that is a parent compose pass. Hemingway returns body; parent Write once. If Hemingway unavailable, parent writes that same single file in conventions voice. Fallback is never silent: before Write, say `본문 작성: parent fallback (Hemingway unavailable|BLOCKED: <reason>)`. Do not produce two files. Hemingway is not a share command. One-turn ban = draft only (no canvas/gmail in the draft turn). Hemingway only.
After Write: `python scripts/mm_lint.py --doc <dest_md> --lookback <lookback_path> --config config.yaml` → fix every `error` in that file (exit 1 = not done) → `python scripts/mm_run.py draft --doc <dest_md> --config config.yaml` (keeps draft v0; approve logs the user's edits) → show the draft with lint `unresolved` lines as one question list. **stop.**

## 2. After draft — wait for user; share is ship

User `진행해` → §4. After approve, do **not** open `pipeline.md` or `RUNTIME-PROTOCOL.md`. Follow §4 before URL. Do not rediscover CLI at a current phase heading. **7 knowledge-graph / ontology: default OFF.**

**MD-first (required, all categories):** draft MD in the work folder → user review/edits → approval → `python scripts/mm_run.py approve` (inside ship; immutable snapshot + lease) → dest share-check 0 → `publish_canvas.py` once → Follow §4 before URL → vault copy of `snapshot_path`. Every artifact: `gate → record → verify`; **only `verify` makes it done**; body solely from `snapshot_path`. Blocking exits: 3 = MD changed after approval, 4 = read-back mismatch, 5 = lease held, 7 = close with unverified artifacts. **One-turn ban is draft only** — never mix draft+share in one turn. No Python/PyYAML → prose fallback, never a failed run.

## 3. Paths (all from config)

| Value | Source |
|---|---|
| Work folder | `config.paths.work_folder` |
| Canonical store | `config.paths.vault` + `config.paths.vault_meetings_subpath` |
| Canonical filename | `<YYYY-MM-DD> <category> <슬러그>` (`config.project.slug`) |
| Vault frontmatter | `config.vault_frontmatter.required` |
| Slack IDs / URL | `config.channels.*` |

## 4. Share — `mm_run.py ship --user-go` only

MD-first one-turn ban is **draft only**. Never mix draft+share. Never Canvas/Gmail before approve. **Create canvas once.**
User `진행해` → `python scripts/mm_run.py ship --doc <dest_md> --config config.yaml --user-go`. Present ship JSON. Complete only if `status=complete` and canvas `openable` when canvas planned and gmail `confirmed`/`claim_inbox` when gmail planned. Gmail file/.eml fallback is not inbox, not `status=complete` — do not say 완료. Vault = copy `snapshot_path` (not a restack). Title from labels helper, never `{category} 회의록`.
Ship remaps `snapshot_path` only. Ban LLM heading remap. Do not Read the transcript, materials, glossary, contacts, gold mail, `writing-principles.md`.
- canvas: `python scripts/publish_canvas.py --file <canvas.md> --title <title> --user-id {{slack_user_id}} --readback-out <file>`. Token = env `SLACK_BOT_TOKEN` else `~/.claude/channels/slack/.env`. No token → file fallback, no MCP hunt. File path only; never retype Korean. Ban schema rediscovery.
- gmail: `python scripts/publish_gmail_draft.py --file <gmail.md> --readback-out <file>`. Token = env `GMAIL_OAUTH_TOKEN` else `~/.claude/channels/gmail/.env`. No token → file/.eml fallback, not inbox. File path only; never retype Korean. One create; confirm fail → no second create.
- Separate mail: `gmail: false` + a mail section for that category in the profile `conventions-publish.md` → after ship, write it from `snapshot_path` per that section, show it, gmail publisher once.
**Order after approve:** dest `share-check` (`destination` = `{{slack_user_id}}`, not bot DM, not `user_ids`-only) Exit 8 **before** publish → publisher once: create from disk → `access.set` write + DM → files.info ACL → stdout `canvas_id`/`url`/`dest`/`user_ids`/`access_user_ids`/`openable`. Bot-only / 권한 없음 → stop, no Recreate, no URL, no 완료. URL only if `openable` **then** vault.
**Harness:** dest `python scripts/mm_run.py share-check --plan <plan.json> --config config.yaml` **before create**. After publisher, share-check with `canvas_id` + `access_user_ids` + `openable`. Exit 8 = blocked. Never dest `{{slack_bot_dm_id}}`. dest = `{{slack_user_id}}` (never empty, never `user_ids`-only). No publisher on Exit 8. Strip HTML to that file for mm_run verify — never vault-embed HTML. Ban recrate. Do not say 완료.
Do not load `RUNTIME-PROTOCOL.md` or `tooling.md` at share unless share-check fails.

## 4a. Topic and work sync (enforced when `paths.topics_moc` / `paths.work_dir` is set)

`ship` exit 7 + `topic_sync.pending` or `work_sync.pending` = **not complete, no 완료**. Per topic: `pipeline.md` §6.5; per work note: §6.6. Then re-run `ship --already-approved --lease <lease>`.

## 5. Onboarding (not a runtime read)

No `config.yaml` → `ONBOARDING.md`. `SETUP.md` install-only. `scripts/preflight.py` must show READY. Changing the skill: `dry_run.py` + `bash verify.sh`. Personal data stays in gitignored `config.yaml` + profile.

## References (load only at the named phase)

- `writing-principles.md` — fallback only
- `pipeline.md` — not at share; draft uses `mm_prep.py` JSON
- `CONTRACT.md` — interface, on demand
- `RUNTIME-PROTOCOL.md` / `tooling.md` — only if share-check fails
- `output-templates.md` — not at share
- profile `structure.md` — classify (`## 회의 카테고리`–`### 판별 신호` only); `conventions-draft.md` — chronological Hemingway only; `conventions.md` — axis + parent fallback; `domain-glossary` / `contacts` — cross-check
