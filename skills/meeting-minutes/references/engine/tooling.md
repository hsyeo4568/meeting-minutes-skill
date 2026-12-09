# Tooling & Graceful Degradation (engine)

> Premise: **most tools are assumed absent** by default. Do not fail because a tool is missing —
> always fall back to `.md` file output. Pipeline stage names follow the CONTRACT.md canonical spec.

## Tool detection

At startup, each key in `config.tools` (gmail_mcp / qmd / ontology) is `auto|on|off`.
- `auto` → runtime detection (check whether the tool is callable).
- Do **not** detect Slack MCP. Canvas share is `python scripts/publish_canvas.py` (token or file fallback).
- Only generate outputs for available tools. Do not abort the pipeline because a tool is missing.

## Degradation matrix

| Missing tool | Behavior (affected stage) |
|---|---|
| no `SLACK_BOT_TOKEN` | Skip Canvas posting → output Canvas body as `.md` file + "manual paste" instructions (Share routing). Do not hunt Slack MCP. |
| gmail_mcp | Skip Gmail draft creation → output subject + to/cc + body as `.md` (or `.eml`), user sends manually (Share routing) |
| qmd | Skip embed (indexing), note "search indexing skipped" (Canonical save) |
| ontology | Skip knowledge-graph update stage (phase 7, optional add-on) |
| profile=null | Skip domain term/contact cross-validation → proceed with placeholder or user confirmation (Context-link) |
| materials handler (configured but not installed) | Fall to the next entry in that ext's chain; if the chain is exhausted, extract with the built-in structured library (Materials comprehension floor). Never drop the material — say which handler ran in the closing summary |
| no handler for an ext | Read the file directly if it is text-like; otherwise list it as `skipped_unsupported` in the closing summary (surfaced, never silent) |
| `materials.deep_read: off` / user declines | Deterministic extract only; flag in the digest which units carry layout-borne meaning that was not read (e.g. "slide 7 도식 미판독") |

Note: Slack canvas share is the Python publisher (token in env / `~/.claude/channels/slack/.env`). Gmail MCP is soft-required — if present, use it; if absent, fall back to file output. Never treat token/MCP absence as a pipeline failure, and never hunt Slack MCP / schema rediscovery.

## Tool mechanics (when available)

- **Slack Canvas**: `python scripts/publish_canvas.py --file <canvas.md> --title <title> --user-id {{slack_user_id}} --readback-out <readback.txt>`. Stdlib `urllib` → Slack Web API. Not MCP. Not `slack_sdk`. Ban schema rediscovery.
  - Token = env `SLACK_BOT_TOKEN`, else parse `~/.claude/channels/slack/.env` for `SLACK_BOT_TOKEN=`. Never print the token. Never read `config.yaml` or `.claude.json` for the token. Missing token → exit 2 `{ok:false, reason:no_token}`, file fallback.
  - **One standalone `canvases.create`** from the canvas.md bytes on disk (`document_content: {type:markdown, markdown}`). Pass the file path — never retype Korean into JSON or argv. Replace `>>` with `>` before create. Body > 1 MiB → fail closed; do not split into a second create. Do **not** `conversations.canvases.create` (bot-DM tab path). Do not send `channel_id` unless `user_asked_channel`.
  - **Owner = the user, not the bot.** Dest share-check (`destination` = user, not bot DM, not empty, not `user_ids`-only) Exit 8 **before** the publisher. Then `canvases.access.set` `access_level=write` `user_ids=[{{slack_user_id}}]` + `conversations.open` + `chat.postMessage` (DM the link; dest of the canvas is still the user). Then `files.info` live ACL (`dm_mpdm_users_with_file_access` and equivalent user lists). `{{slack_user_id}}` must be on ACL and `openable=true` before any URL is success.
  - **Never use `{{slack_bot_dm_id}}` as the destination.** That conversation is the Slack app's DM; canvases created there are invisible to the user.
  - **`user_ids` is record-only** (share-check / `mm_run record --user-ids {{slack_user_id}}`). Publisher stdout JSON (`canvas_id`, `url`, `dest`, `user_ids`, `access_user_ids`, `openable`) feeds claim_success + `mm_run record/verify`.
  - Do NOT create with `channel_id` unless the user explicitly asks to auto-post: `channel_id` mode auto-posts a bot link message that a regular member cannot delete.
  - Flow: dest share-check 0 → write canvas `.md` → `publish_canvas.py` **once** → live ACL includes `slack_user_id` + `openable` → **then URL** → **then vault**. Dest-check does not prove the user can open. Ban recrate after approve. **Canvas is a DERIVED artifact — never auto-back-sync canvas edits into the vault canonical.**
  - **Read-back:** `files.info` `url_private_download` HTML may be stripped to `--readback-out` text for semantic `mm_run verify` only — never vault-embed that HTML.
- **Gmail**: Create draft only. **Auto-send is prohibited** — user reviews and sends.
  - **Confirm the draft landed.** After create, read the draft back by id (or list drafts and match). No draft id = not created → write subject/to/cc/body as `.eml` in the work folder and say the MCP did not land. Never report "임시보관함에 넣었다" without an id.
  - If `gmail_mcp` is not callable, skip the API and write the `.eml` immediately.
  - **Harness (required at share time):** dump destination + ids to JSON and run `python scripts/mm_run.py share-check --plan share-plan.json --config config.yaml` (same as `python scripts/share_guard.py --plan share-plan.json --config config.yaml`). Exit 8 codes: `canvas.bot_dm`, `canvas.missing_dest`, `canvas.missing_user_share`, `canvas.user_not_on_acl`, `gmail.unconfirmed_inbox_claim`. Empty dest + `user_ids` stuffed is `missing_dest` (not a pass). `mm_run record --artifact canvas --dest … --user-ids {{slack_user_id}}` also refuses `--dest {{slack_bot_dm_id}}` when config has Slack ids.
  - **Reading a prior thread to mirror the last sent mail** (recipients/format): fetch cheap-first. Use `search_threads` snippets to pick the message, then the lightest `messageFormat` (`METADATA_ONLY`/`MINIMAL`) and `messages[-1]` only. Do not open with `FULL_CONTENT` unless you need that one historical body.

## Known failures / fallback

- **Canvas parallel update prohibited** — do not issue parallel section edits; mapping conflicts drop body. The publisher does not update in place.
  - Large edits after approve: stop; do not Recreate. Ban recrate after approve.
- **`canvas_tab_creation_failed`** (1 canvas per conversation limit) → fallback: file `.md` + "manual paste". Do not Recreate. `user_ids` is record-only, not a second create. The publisher uses standalone `canvases.create`, not a conversation tab.
- **Canvas exists but user cannot view (permission / 권한 없음 / bot-only ACL)** → dest-check before create is not enough (it does not prove the user can open). After one create: `access.set` + DM already in the publisher; if still not on ACL, stop, no Recreate, no URL. Exit 8 `canvas.user_not_on_acl`.
- **`canvas_creation_failed: Unsupported block type (BlockQuote) within block quote`** → even a single `>>` nested blockquote in the body causes total creation failure. Canvas markdown allows only single `>` blockquotes → replace all `>>`→`>` before creation. (The error message includes the line number.)
- **Gmail attachment unsupported** → include instructions in the body + ask user to attach the file manually.
- **PPTX markitdown Korean garble** → parse directly with python-pptx (`sys.stdout.reconfigure(encoding='utf-8')`).
- **Python Korean output garble** → use `PYTHONUTF8=1` or `sys.stdout.reconfigure(encoding='utf-8')`.
- **Linter mutates `.md`** (`-`→`*`, `[ ]` escaping) → preserve original format, keep `.md` (`.txt` prohibited).
- **qmd not working / stale** → explore source/Vault directly with Glob/Read (recent meeting index lag is common).
