# AGENTS.md

Guide for AI coding agents (Claude Code, Cursor, Copilot, Windsurf, Codex, and others).

## Project

Social Analyst is Rama's personal desktop app for macOS and Windows: a Tauri 2 shell, a Python FastAPI
engine as a sidecar, and a React UI. The app reads YouTube, Instagram, Facebook Page, and TikTok
analytics, writes reports with AI, and only changes an account after Rama approves each proposal.
Everything in this repo is in English: code, comments, UI text, reports, errors, and docs.

- Spec: `docs/BLUEPRINT.md` (source of truth)
- Work order and status: `docs/ROADMAP.md`
- API keys and accounts: `docs/SETUP-API.md`

## Before writing code

1. Read the relevant BLUEPRINT section and the ROADMAP stage being worked on.
2. Work on that stage only. Do not work on tasks from other milestones.
3. State a short plan (files to change, tests to add), then start. No approval wait, except for the
   decisions listed under Workflow.
4. For third-party SDKs (Anthropic, OpenAI, Gemini, Google APIs, Meta, TikTok, Tauri), check the
   latest official docs. Never guess function or parameter names.
5. Ask before adding a new dependency.

## Workflow

- One ROADMAP stage = one branch (for example `m1-engine`) = one pull request. The agent creates the
  branch from an up-to-date `main` and opens the PR with `gh pr create`.
- By default Rama reviews, commits, pushes, merges, and pushes release tags. At hand-over the agent
  asks whether it should do these for this change; it does them only after Rama says yes, and only
  for that change. One yes is not permission for the next one.
- Work through the stage's tasks in order. Run tests and `ruff check .` after each task.
- Stop and ask only for: a new dependency, a change to a hard rule, or a choice the BLUEPRINT does
  not settle.
- Hand-over at the end of the stage: changes per task, how to test by hand, files to review first,
  suggested commit messages, and the ROADMAP ticked.

## Commands

```bash
# Python engine
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt -r requirements-dev.txt
ruff check .
python -m pytest -q
python -m analyst sample                                 # sample data in data/sample.db
python -m analyst --db data/sample.db mcp               # MCP server for Claude Code (stdin/stdout, BLUEPRINT 26.2)
ANALYST_DEV=1 python -m analyst --db data/sample.db serve                 # http://127.0.0.1:8000, no launch link
python -m analyst --db data/sample.db serve --port 0 --stdin-watch        # as the Tauri shell runs it
# Windows PowerShell: $env:ANALYST_DEV="1"; python -m analyst --db data/sample.db serve
python -m analyst secret-set anthropic_api_key           # secrets go to the keychain, never to files

# UI
cd web && npm ci && npm run dev                          # http://localhost:5173, /api forwarded to :8000
cd web && npm run build

# Desktop (Rust via rustup; `cd desktop && npm ci` once)
python packaging/build_sidecar.py --placeholder          # once: cargo needs a sidecar file, even in dev
cd desktop && ANALYST_BACKEND_CMD="python -m analyst" npm run tauri dev       # engine from source (venv active)
#   quote a path with spaces: ANALYST_BACKEND_CMD='"/path with space/.venv/bin/python" -m analyst'
#   ANALYST_DATA_DIR=... picks the data folder in dev builds (default: the app data folder)
python packaging/build_sidecar.py && python packaging/smoke_test.py && cd desktop && npm run tauri build
python packaging/version.py --bump 0.4.0                 # release: bump, merge, then tag v0.4.0 and push the tag
cd web && npm run build:cloud                            # the cloud web page (BLUEPRINT 24.7) into web/dist-cloud
cd desktop/src-tauri && cargo clippy --all-targets -- -D warnings && cargo test
```

## Hard rules

1. No code path changes a social media account without a `proposals` row approved by Rama.
   Executors are only called from `proposals.decide()` and `proposals.revert()`.
2. Posts with a `campaign_id` (Whop clips) must never be changed. Check it in code, not only in the prompt.
3. Secrets only go through `analyst/secrets.py`. Never write tokens to the database, logs, files, API
   responses, or tests. Never create a `.env` with real tokens.
4. Numbers are computed by `analyst/metrics.py`. The AI only receives the results and is never asked to compute.
5. The engine only binds to `127.0.0.1`. Never loosen the Host, Origin, or cookie checks.
6. Engine stdout is only for `ANALYST_READY` and `ANALYST_CMD` lines. Logs go to stderr and a file.
   In `mcp` mode (BLUEPRINT section 26.2) stdout carries only MCP messages.
7. Every AI call goes through `analyst/ai/registry.py` so cost is recorded and the budget is checked.
8. Tests never call the network. Use fixtures, `FakeProvider`, and the `memory` secrets backend.
9. Never disable, skip, or weaken tests to make them pass.
10. All text is in English: UI, reports, error messages, comments, and database status values
    (`pending`, `executed`, and so on, as listed in the BLUEPRINT).
11. Business logic is in Python. Rust is only for the window, tray, sidecar, autostart, single instance.
12. Do not change the Docker files unless asked; they are the old server mode.
13. Open source repos in BLUEPRINT section 23 are references only. Never copy AGPL or unlicensed
    code; MIT code may be adapted with its source credited in a comment.
14. This repo is public. Never commit personal data, real account IDs, tokens, or OAuth client files.
15. Cloud history (BLUEPRINT sections 24 and 25): nothing goes to Google Drive before the user agreed to
    the current notice (`cloud.consent_at`, `cloud.consent_version`). Only `analyst/cloud/export.py`
    decides what is uploaded: the fixed snapshot and history lists, and the data copy without
    `cloud.*`/`device.*` settings or local paths. No keychain secret is ever uploaded; every file passes
    the secret check. Decisions from the web page are applied only through `proposals.decide()`. A move
    only copies rows of known tables from the data copy, never runs it. Only the home computer runs jobs
    or changes accounts. The web page keeps its Google token in memory only.

## Code style

- Python 3.12, type hints, small functions, `dataclass` or pydantic. Format and lint with `ruff`.
- One DB connection per request or job through `db.connect()`. Use `db.upsert` and `db.upsert_post`.
- Times are stored as UTC ISO 8601. Time-dependent functions take `today` or `now` as a
  parameter so they can be tested.
- React: reuse the components in `web/src/components/ui.tsx` and `charts.tsx`; every fetch goes through
  `web/src/api.ts`; Tailwind; chart rules in BLUEPRINT section 12.
- Rust: small and clear; `cargo clippy -- -D warnings` clean.

## Definition of done

- New or changed tests exist, and `python -m pytest -q` is green.
- `npm run build` is green if the UI changed; `cargo clippy` is clean if Rust changed.
- No secrets in the diff (`git diff | grep -iE "sk-|token|secret"` before hand-over).
- The BLUEPRINT is updated if behavior changed; the task is ticked in the ROADMAP.

## Current code map

| Path | Contents |
| --- | --- |
| `analyst/paths.py` | Data, log, backup, thumbnail, static folders (`ANALYST_DATA_DIR`) |
| `analyst/db.py` | SQLite schema, versioned migrations (`PRAGMA user_version`), `connect()`, `upsert()`, `upsert_post()` |
| `analyst/settings.py` | Non-secret settings in the `settings` table, one-time `config.yaml` import |
| `analyst/accounts.py` | Connection status per platform (`accounts` table) |
| `analyst/schedule.py` | APScheduler from settings, catch-up after sleep, pause; `schedule.ACTIVE` |
| `analyst/oauth/` | `google.py` (YouTube), `tiktok.py` (TikTok, hex PKCE), `google_cloud.py` (Drive app folder, PKCE S256): loopback redirect logins |
| `analyst/secrets.py` | Keychain access: `keyring`, `memory`, `env` backends |
| `analyst/logs.py` | Logging to stderr + `logs/backend.log`, token masking |
| `analyst/control.py` | `ANALYST_READY`/`ANALYST_CMD` lines, stdin commands, parent watchdog |
| `analyst/security.py` | `/auth/launch`, session cookie, Host and Origin checks, dev mode |
| `analyst/collectors/` | `base.py` (HTTP retries, metric probing, `AuthError`), `youtube.py` (also comments and playlists), `instagram.py`, `facebook.py`, `tiktok.py` |
| `analyst/actions/` | Executors that write to a platform: `base.py` (`ApplyResult`, `Executor`, `ActionError`), `youtube.py` (title, description, tags, thumbnail, comment reply, playlist; revert) |
| `analyst/imports.py` | TikTok CSV import: preview, column mapping, save |
| `analyst/metrics.py` | Every number for reports and the UI |
| `analyst/ai/` | `registry.py` (the only way to call an AI: budget, JSON check, `ai_usage`), `pricing.py`, `base.py`, one `*_provider.py` per provider (`claude_code_provider.py`: the user's own Claude Code, `claude -p`, no tools) |
| `analyst/mcp_server.py`, `mcp_link.py` | Claude Code reads the app over MCP (read-only tools, `suggest_change` adds a pending proposal); Connect runs `claude mcp add` |
| `analyst/report.py`, `chat.py` | Report and Q&A prompts; `chat.py` also gives Ask AI what the app knows (`app_context`) and refreshes stale data first |
| `analyst/app_help.py` | Ask AI's manual of the app (`MANUAL`, keep it in step with the UI) and the app's state without secrets (`status`) |
| `analyst/cloud/` | Cloud history (BLUEPRINT 24, 25): `drive.py` (Drive REST in the app folder, resumable upload), `export.py` (snapshot, history, and data copy; fixed list, secret check), `sync.py` (sync, decisions from the web, Drive full, turn off, delete), `home.py` (which computer is the home, away pause), `restore.py` (Move here: read-only copy, known tables only) |
| `analyst/proposals.py` | Proposal prompt, `decide()`, `revert()`, `edit()`, `expire()`, thumbnail upload, safeguards, `action_log` |
| `analyst/comments.py`, `outcomes.py` | Comment reply drafts; outcome tracker (baseline, day-7 and day-14 checks) |
| `analyst/alerts.py` | Alert rules without AI |
| `analyst/jobs.py` | Job functions (collect, alerts, report, backup, refresh_tokens, outcomes) and the no-double-run lock |
| `analyst/notify.py`, `telegram_bot.py` | Telegram |
| `analyst/api/` | `create_app()` + lifespan + SPA (`app.py`), `deps.py`, one router per area (`settings.py`, `connections.py`, `oauth.py`, ...) |
| `analyst/cli.py`, `__main__.py` | `python -m analyst serve`, `collect`, `report`, `sample`, `secret-set`, and more |
| `web/src/` | React UI: `App.tsx` (Welcome on first run), `api.ts`, `pages/*`, `components/*` (`connect.tsx`: account, Telegram, and cloud history widgets; `icons.tsx`: platform logos and section icons), `guides/` (setup guide pages with drawn screens, BLUEPRINT 12.2), `cloud/` (web page mode: Google sign-in, Drive reads, decisions) |
| `desktop/src-tauri/src/` | Tauri shell: `lib.rs` (window, close-to-tray, autostart), `sidecar.rs` (engine process, READY, stop), `tray.rs`, `shell_state.rs` |
| `desktop/splash/` | Local "Starting…" page; shows engine errors with Restart and Open log folder |
| `packaging/` | PyInstaller spec, `build_sidecar.py`, `smoke_test.py`, `version.py` (one version in every file) |
| `.github/workflows/` | `tests.yml` (every push), `release.yml` (`v*` tag: Mac + Windows installers, draft release), `pages.yml` (cloud web page to GitHub Pages) |
| `tests/` | pytest; `conftest.py` forces the `memory` secrets backend and a temp data folder |
