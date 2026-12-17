# Ready-to-use prompts for the AI in your IDE

Copy one, replace the parts in square brackets, then send it in a new session. One stage per session.
These prompts work in Claude Code, Cursor, Copilot, Windsurf, or any other agent that can read the
repo's files.

## General template

```text
Read AGENTS.md, then the BLUEPRINT sections for stage [M?] in docs/ROADMAP.md.
Work on stage [M?] only, on its own branch. State a short plan, then start.
For each task: write the tests first, then the code, then run `pytest -q` and `ruff check .`
(and `npm run build` if the UI changed). Do not change or disable other tests to make them pass.
Do not commit or push. At the end, hand over: changes per task, how to test by hand, files to
review first, and suggested commit messages.
Done = every test is green, no secrets in the diff, and the tasks are ticked in ROADMAP.md.
```

## Fixing an error

```text
The command `[command]` failed with this error:
[paste the full error]
Find the root cause first and explain it in 3 sentences. Do not change tests unless the test is
proven wrong against the BLUEPRINT. Propose the smallest fix.
```

## Review before committing

```text
Review the uncommitted diff against AGENTS.md and BLUEPRINT section 15 (security).
Check for: secrets or tokens in code/logs/API responses, write paths to a platform that do not go
through proposals.decide(), Whop clips that could be changed, loosened Host/Origin/cookie checks,
engine stdout polluted by logs, disabled tests. List findings as file:line.
```

## M1.2 Versioned migrations

```text
Read AGENTS.md and docs/BLUEPRINT.md section 5. Work on task M1.2.
Change analyst/db.py to use versioned migrations with PRAGMA user_version:
- MIGRATIONS = a list of numbered functions; migration 1 = the current schema + the posts.description/tags columns.
- Migration 2 = the column additions in 5.2 and the new tables in 5.3 exactly as in the BLUEPRINT.
- connect() runs pending migrations inside a transaction.
- An old DB that already has the description/tags columns must still migrate.
Tests: empty DB to the latest version; old sample DB (python -m analyst.cli sample) to the latest
version without losing data; calling connect() twice does not rerun migrations.
```

## M1.4 Secrets in the keychain

```text
Read AGENTS.md and docs/BLUEPRINT.md section 5.5. Work on task M1.4.
Create analyst/secrets.py with get_secret, set_secret, delete_secret, status (hint = last 4
characters). Backends: keyring (default), memory (ANALYST_SECRETS=memory, used by tests), env
(ANALYST_SECRET_<NAME>, for dev). No silent fallback to a file.
Replace every os.environ used for tokens (YT_*, TELEGRAM_*, ANTHROPIC_API_KEY) with secrets.
For Claude: if anthropic_api_key is empty, let the SDK find credentials itself.
Tests use the memory backend. Add keyring to requirements.txt.
```

## M1.6 to M1.8 Engine ready to be run by the shell

```text
Read AGENTS.md and docs/BLUEPRINT.md sections 3.1, 3.2, 13.3, 13.4, and 15. Work on task [M1.6/M1.7/M1.8].
- `python -m analyst serve --port 0 --stdin-watch`: bind a socket on 127.0.0.1 port 0, print one line
  `ANALYST_READY {"port": N, "version": V}` to stdout with a flush, then
  uvicorn.Server(config).run(sockets=[sock]) with log_config=None.
- stdin: `shutdown` exits cleanly; `run <job>` calls jobs.start; `pause`/`resume` pause the
  scheduler; EOF means the shell died, so exit. ANALYST_PARENT_PID watchdog every 5 seconds (psutil).
- /auth/launch?token= compares against ANALYST_LAUNCH_TOKEN (secrets.compare_digest), sets an
  HttpOnly SameSite=Strict cookie, redirects to /. Middleware: Host must be 127.0.0.1:<port> or
  localhost:<port>; Origin must match for non-GET; /api/health and /oauth/*/callback need no cookie.
  ANALYST_DEV=1 loosens the Host check for Vite (localhost:5173).
Tests: the READY line parses; a request without a cookie gets 401; a foreign Host gets 403; a foreign
Origin gets 403; shutdown through stdin stops the process within 5 seconds (run it with subprocess).
```

## M2.2 to M2.5 Tauri shell

```text
Read AGENTS.md and docs/BLUEPRINT.md sections 3 and 13. Work on task [M2.?].
Create a Tauri 2 project in desktop/. Business logic stays in Python; Rust only handles the window,
tray, sidecar, autostart, and single instance.
Check the correct Tauri 2 APIs at https://v2.tauri.app/develop/sidecar and the related plugin docs before
writing code. Do not guess function names; if unsure, ask me.
- The "main" window loads the local splash, then navigate() to http://127.0.0.1:<port>/auth/launch?token=...
  after the ANALYST_READY line.
- Dev mode: in a debug build with ANALYST_BACKEND_CMD set, run that command instead of the sidecar.
- Closing the window = hide; tray menu as in BLUEPRINT 3.2; Quit writes "shutdown" to stdin, waits
  3 seconds, then kills.
Run `cargo clippy -- -D warnings` and `npm run tauri dev` to test.
```

## M2.6 PyInstaller sidecar

```text
Read AGENTS.md and docs/BLUEPRINT.md sections 13.4 and 14.1. Work on task M2.6.
Create packaging/analyst-backend.spec (onefile, console=True, entry analyst/__main__.py, data web/dist
to web_dist, hidden imports keyring.backends.macOS and .Windows, uvicorn modules, googleapiclient data),
packaging/build_sidecar.py (build the web UI, run PyInstaller, copy to desktop/src-tauri/binaries/ with
the target triple suffix from `rustc --print host-tuple`), and packaging/smoke_test.py (run the
binary, wait for READY, GET /api/health, send shutdown, make sure it exits within 10 seconds).
paths.static_dir() must find web_dist inside the bundle (sys._MEIPASS).
```

## M3.3 In-app YouTube login

```text
Read AGENTS.md, docs/BLUEPRINT.md sections 19.1 and 7, and the YouTube section of docs/SETUP-API.md.
Work on task M3.3.
- PUT /api/secrets/google_oauth_client accepts the contents of a Desktop-type client JSON (validate its shape).
- POST /api/connections/youtube/start {write: bool} creates a Flow from the client config with read scopes
  (youtube.readonly, yt-analytics.readonly) and, if write, youtube.force-ssl;
  redirect_uri http://127.0.0.1:<engine port>/oauth/google/callback; access_type=offline,
  prompt=consent, PKCE. Keep state + code verifier in memory for 10 minutes. Open the URL with
  webbrowser.open() and also return the URL.
- GET /oauth/google/callback: validate state, flow.fetch_token(code=...), store the refresh token in
  the keychain, update the accounts table (channel name, can_write), show a short HTML page
  "YouTube connected, return to the app".
- Settings UI: Connect button, poll GET /api/connections every 2 seconds until connected.
Test with a mocked Flow; no network calls.
```

## M4.1 AI provider interface

```text
Read AGENTS.md and docs/BLUEPRINT.md section 8. Work on task M4.1.
Create analyst/ai/base.py (AIUsage, AIResult, AIProvider), analyst/ai/pricing.py (table 8.3 + overrides
from the ai.custom_prices setting), analyst/ai/registry.py (complete(conn, purpose, system, messages,
json_schema=None)). Move analyst/ai.py to analyst/ai/anthropic_provider.py without changing its
behavior, except: fallbacks are only sent for claude-opus-5-5 and claude-sonnet-5-5.
report.py, proposals.py, chat.py call the registry. Create tests/fakes.py with FakeProvider.
Every existing test must stay green.
```

## M5.2 Instagram collector

```text
Read AGENTS.md and docs/BLUEPRINT.md sections 6.1 and 19.2. Work on task M5.2.
Create analyst/collectors/instagram.py following the Collector protocol: daily profile to
account_daily, media with paging to posts, Reels insights to post_snapshots with metric probing
(store the metrics that work in the cache.meta_metrics setting). Token from secrets.instagram_token.
The refresh_tokens job refreshes the token following the rules in 19.2 and stores token_expires_at.
Check the endpoint and metric names in the latest Meta docs before writing code.
Tests use JSON fixtures in tests/fixtures/instagram/ (built from doc examples, IDs anonymized) and
a mocked HTTP transport.
```

## M6.6 Outcome tracker

```text
Read AGENTS.md and docs/BLUEPRINT.md section 9.4. Work on task M6.6.
Create analyst/outcomes.py: record_baseline(conn, proposal_id, today) and check_due(conn, today)
exactly following the formula and thresholds in the BLUEPRINT. Call record_baseline from proposals.decide()
when the status becomes executed. Add an outcomes job in jobs.py, GET /api/outcomes, an Outcomes tab on
the Proposals page, and a summary of the last 10 outcomes in the report prompt.
Test with made-up data: helped, hurt, neutral, and insufficient_data cases.
```

## M7.1 Release through GitHub Actions

```text
Read AGENTS.md and docs/BLUEPRINT.md section 14. Work on task M7.1.
Create .github/workflows/release.yml that runs when a v* tag is pushed: matrix macos-latest and
windows-latest; set up Python 3.12, Node 22, stable Rust; build the sidecar; smoke test; then
tauri-apps/tauri-action with projectPath desktop and releaseDraft true.
Check the correct action version and inputs in the latest tauri-action README before writing.
```
