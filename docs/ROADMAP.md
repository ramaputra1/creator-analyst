# Social Analyst Roadmap

Fourteen stages. Each stage ends with a usable app, and from M3 on the app reads real channel data. Work
through them in order. One stage = one branch = one pull request. The spec is in
[BLUEPRINT.md](BLUEPRINT.md); ready-to-use prompts are in [PROMPTS.md](PROMPTS.md).

The day estimates below are rough estimates for part-time work with AI help.

| Stage | Contents | Done when | Estimate |
| --- | --- | --- | --- |
| M0 | Repo foundation | Tests pass on GitHub, sample dashboard shows | 0.5 day |
| M1 | Desktop-ready engine | API rejects requests without a cookie; UI opens through the launch token | 2–3 days |
| M2 | Tauri shell | Quitting from the tray leaves no engine process behind | 2–3 days |
| M3 | Settings + real YouTube | From a clean install, real channel data shows | 3–4 days |
| M4 | Swappable AI brain | Reports run on 2 providers, cost recorded | 2–3 days |
| M5 | Instagram, Facebook, TikTok | 4 platforms show, Whop clips linked | 4–6 days |
| M6 | Full proposals + outcome tracker | Proposals applied, reverted, and their results measured | 3–4 days |
| M7 | Mac + Windows installers | Installers from a Release run on both OSes | 2 days |
| M8 | Polish | Pick as needed | |
| M9 | Cloud history + web page | A proposal approved on the web page is applied by the app | 4–6 days |
| M10 | Move between computers | The app moves to a second computer with one confirmation and the first one stops | 3–4 days |
| M11 | Claude plan through Claude Code | Reports run without an API key, and Claude Code in a terminal answers from the app's data | 2–3 days |
| M12 | Easier setup and reading | A first-time user connects YouTube with the guide alone | 1–2 days |
| M13 | New and scheduled videos; Ask AI reads the app | Ask AI reviews a private, scheduled video before it goes public | 1–2 days |

## How to work with the AI in your IDE

Roles: the AI writes code, runs tests, manages branches, and opens pull requests. Rama reviews,
commits, pushes, and merges by default. At hand-over the AI asks whether it should commit, push, or
merge this change, and only does it after Rama says yes for that change.

1. The AI reads `AGENTS.md`, the relevant BLUEPRINT section, and this file, then picks the next
   unticked stage. The template is in PROMPTS.md.
2. The AI creates the stage branch from an up-to-date `main` (for example `m1-engine`).
3. The AI works through the stage's tasks in order without stopping for approval. It stops only for
   a decision that is Rama's to make, such as a new dependency.
4. After each task the AI runs `python -m pytest -q` and `ruff check .` (plus `npm run build` if the
   UI changed). Both must be green before the next task.
5. At the end of the stage (or at a checkpoint in a large stage) the AI hands over: what changed per
   task, how to test it by hand, the files to read first, and suggested commit messages. It ticks the
   finished tasks in this file.
6. Rama reviews the diff (no tokens, no changes outside the stage, no disabled tests), tests by hand
   if needed, then commits and pushes.
7. The AI opens the pull request with `gh pr create`. Rama merges it after CI is green.
8. If the AI starts going in circles or loses context, close the session and open a new one with a
   status summary.

## M0. Repo foundation

- [x] M0.1 Create the public GitHub repo `social-analyst`, extract the starter kit, make the first commit.
- [x] M0.2 Make sure `.gitignore` covers `data/`, `*.db`, `.env`, `client_secret*.json`,
  `desktop/src-tauri/target/`, `desktop/src-tauri/binaries/`, `build/`, `dist/`. Run
  `git status` and make sure no secret files are listed.
- [x] M0.3 Create a Python 3.12 venv, `pip install -r requirements.txt pytest`, run `pytest -q`
  (19 tests pass).
- [x] M0.4 `cd web && npm ci && npm run build` succeeds.
- [x] M0.5 `python -m analyst.cli sample` then
  `ANALYST_DEV=1 python -m analyst.cli --db data/sample.db serve --host 127.0.0.1` and open
  http://127.0.0.1:8000.
- [x] M0.6 Pin versions in `requirements.txt`, create `requirements-dev.txt` (pytest, ruff, pyinstaller),
  add a `ruff check` step to `tests.yml`.
- [x] M0.7 (Optional) Delete the Docker files if unused. Add a `LICENSE` file of your choice.

Done when: `tests.yml` is green on GitHub and the sample data dashboard shows.

## M1. Desktop-ready engine

- [x] M1.1 `analyst/paths.py` + `analyst/__main__.py`. Every path (DB, logs, static) goes through `paths.py`.
  `ANALYST_DATA_DIR` sets the data folder.
- [x] M1.2 Versioned migrations with `PRAGMA user_version` + new tables (BLUEPRINT 5.1 to 5.3).
  Test migrating from the old sample DB.
- [x] M1.3 `analyst/settings.py` + a one-time import from `config.yaml`. Replace uses of `load_config()`
  with settings.
- [x] M1.4 `analyst/secrets.py` (keyring + memory + env) and replace every `os.environ` used for tokens.
- [x] M1.5 Logging to `logs/backend.log` and stderr with the token-masking filter. stdout stays
  clean.
- [x] M1.6 `serve --port 0`: bind the socket yourself, print `ANALYST_READY {...}`, run uvicorn
  on that socket.
- [x] M1.7 `analyst/control.py`: `--stdin-watch` (shutdown, run, pause, resume, EOF) and the
  `ANALYST_PARENT_PID` watchdog.
- [x] M1.8 `analyst/security.py`: `/auth/launch`, session cookie, Host and Origin checks, dev mode.
- [x] M1.9 Split `analyst/web.py` into `analyst/api/*` without changing behavior.

Done when: `python -m analyst serve --port 0 --stdin-watch` prints READY, the UI opens through
`/auth/launch?token=...`, requests without a cookie get 401, a foreign Host gets 403, `shutdown` on
stdin stops the process, and every test is green.

## M2. Tauri shell

- [x] M2.1 Install the Tauri prerequisites: stable Rust, Node 22, Xcode Command Line Tools (Mac) or
  Microsoft C++ Build Tools + WebView2 (Windows).
- [x] M2.2 Create a Tauri 2 project in `desktop/` with the splash `desktop/splash/index.html` and the
  BLUEPRINT 13.1 configuration.
- [x] M2.3 `sidecar.rs`: spawn the engine, read READY, `navigate()` to the engine, handle crashes. Dev mode
  with `ANALYST_BACKEND_CMD`.
- [x] M2.4 `tray.rs`: Open, Collect data now, Pause schedule, Start at login, Quit.
- [x] M2.5 Closing the window = hide it; single instance; autostart with `--hidden` (on at
  first run).
- [x] M2.6 `packaging/analyst-backend.spec` + `packaging/build_sidecar.py` + `packaging/smoke_test.py`.
- [ ] M2.7 `npm run tauri build` on Rama's Mac, install, test.

Done when: the app is installed on Rama's Mac and shows the sample data dashboard; closing the window
keeps it in the tray; Quit leaves no `analyst-backend` process behind (check Activity Monitor);
logging back into the Mac starts the app in the tray.

## M3. Settings + real YouTube

- [x] M3.1 Endpoints `/api/settings`, `/api/secrets`, `/api/connections`.
- [x] M3.2 New Settings page (BLUEPRINT 12.1), sections AI, YouTube account, Telegram, Schedule,
  Goals, Profile, App.
- [x] M3.3 `analyst/oauth/google.py`: upload the client JSON, loopback login with PKCE, separate read
  and write permissions.
- [x] M3.4 The YouTube collector reads tokens from the keychain; connection status in `accounts`.
- [x] M3.5 Telegram: token from the keychain, 6-digit pairing code, `/cost`, `/pause`, `/resume`.
- [x] M3.6 Scheduler from settings + catch-up + `backup` job. Optional "collect on open" setting.
- [x] M3.7 Welcome wizard.
- [x] M3.8 Create a YouTube Reporting API job for reach reports (the data is used in M8).

Done when: from a clean install (delete the data folder), Rama connects YouTube and Telegram from
inside the app only, presses Collect data, and sees real channel data. No `.env` file.

## M4. Swappable AI brain

- [x] M4.1 `analyst/ai/base.py` + `registry.py` + `pricing.py`; move `analyst/ai.py` to
  `anthropic_provider.py` without changing behavior.
- [x] M4.2 Record `ai_usage` and enforce the monthly budget.
- [x] M4.3 `openai_provider.py`.
- [x] M4.4 `gemini_provider.py`.
- [x] M4.5 `ollama_provider.py`.
- [x] M4.6 AI settings: choose provider and model, Test, cost this month. Ask page: cost per answer.

Done when: reports, proposals, and chat run with Claude and at least one other provider; cost is
recorded per call; going over budget stops the AI with a clear message.

## M5. Instagram, Facebook, TikTok

- [x] M5.1 `collectors/base.py`: protocol, `CollectResult`, retries, metric probing.
- [x] M5.2 Instagram collector + automatic token refresh.
- [x] M5.3 Facebook: Page token exchange + collector.
- [x] M5.4 TikTok CSV import (preview, column mapping, save).
- [x] M5.5 TikTok Display API (sandbox, PKCE) + daily token refresh.
- [x] M5.6 UI: platform filter, per-platform metric columns, connection cards.

Done when: Overview and Content show all four platforms; Whop clips on Instagram and TikTok are
linked to campaigns and their estimated payouts show.

## M6. Full proposals + outcome tracker

- [x] M6.1 `analyst/actions/` (moved from `collectors/youtube.apply_change`) + `action_log` +
  Revert.
- [x] M6.2 Edit proposals before approving; two-step confirmation in Telegram; 14-day expiry.
- [x] M6.3 Thumbnails: upload an image, keep the old thumbnail, `thumbnails.set`.
- [x] M6.4 Comments: fetch comments, AI reply drafts, approve per comment.
- [x] M6.5 Playlists: proposals to add a video to a playlist.
- [x] M6.6 `analyst/outcomes.py` + `outcomes` job + Outcomes tab + outcome history fed into the prompt.

Done when: one title proposal for a real video is applied, reverted, then applied again; the
outcome tracker gives a verdict on sample data with shifted dates.

## M7. Mac + Windows installers

- [x] M7.1 `release.yml` (BLUEPRINT 14.3).
- [ ] M7.2 Test installing on Windows (PC or virtual machine): SmartScreen, WebView2, tray, autostart. Checklist: `docs/RELEASE-TEST.md`.
- [x] M7.3 Install guide in the README (Gatekeeper Open Anyway, SmartScreen Run anyway).
- [ ] M7.4 Test updates: install the old version, add data, install the new version, data stays. Checklist: `docs/RELEASE-TEST.md`.

Done when: installers from a GitHub Release install and run on Mac and Windows.

## M8. Polish (pick)

- [ ] YouTube reach reports (impressions and thumbnail CTR) from the Reporting API.
- [ ] OS notifications for alerts (`tauri-plugin-notification`, through `ANALYST_CMD`).
- [ ] Data export (CSV zip) and restore from backup.
- [ ] Auto-update (`tauri-plugin-updater`).
- [ ] Whop submission status sync through the bounty API, if it matches Content Rewards.
- [ ] TikTok API for Business if the app is approved.
- [ ] Official Apple and Windows signing if the app is shared with other people.

## M9. Cloud history + web page

See history and approve proposals from any device, at $0 and without a server (BLUEPRINT section 24).
Each user's history goes to their own Google Drive app folder, after they agree to the notice.

- [x] M9.1 Docs: BLUEPRINT section 24, goals, non-goals and constraints, AGENTS.md hard rule 15, this stage.
- [x] M9.2 Google sign-in for Drive in the engine (`analyst/oauth/google_cloud.py`): client put in at build time, PKCE, consent first.
- [x] M9.3 Sync (`analyst/cloud/`): export with a fixed list and a secret check, gzip, upload only changed files, decisions from the web page through `proposals.decide()`, Drive full, Turn off, Delete cloud history. Settings card and Welcome step with the notice.
- [x] M9.4 Web page: cloud mode of the same React UI (`web/src/cloud/`), `pages.yml` to GitHub Pages.
- [x] M9.5 Tests with a fake Drive (no network); setup guide (SETUP-API.md, "Cloud history").
- [x] M9.5a Privacy policy page on GitHub Pages (`web/cloud-public/privacy.html`): Google keeps Publish app disabled without a home page, privacy policy link, and authorized domain.
- [ ] M9.6 Manual test: Rama's Cloud project, turn on in the app, open the page on a phone, approve a proposal, see it applied (`docs/RELEASE-TEST.md`).

Done when: a proposal approved on the web page on a phone is applied by the app on the laptop, and the
page shows the result.

## M10. Move between computers

One computer is the home; the app moves to another with one confirmation, the data follows through the
Drive app folder, and the old computer stops by itself (BLUEPRINT section 25). Logins never go to Drive:
connect them once on each new computer.

- [x] M10.1 Docs: BLUEPRINT section 25, notice version 2 (24.2), AGENTS.md hard rule 15, this stage.
- [x] M10.2 Engine: computer name and id, `home.json`, away pause for jobs, `decide()`/`revert()`, and the Telegram bot; notice version 2.
- [x] M10.3 Data copy (`export.py`) with resumable upload; Move here (`restore.py`): read-only, known tables only, backup first.
- [x] M10.4 UI: name under the notice, Move here, away banner, "Runs on this computer", Welcome after a move; web page footer.
- [x] M10.5 Tests with two databases on one fake Drive, including a planted copy.
- [ ] M10.6 Manual test: move from one computer to another and back (`docs/RELEASE-TEST.md`).

Done when: on a second computer, Move here brings the data over, the first computer pauses within 5
minutes, and moving back works.

## M11. Claude plan through Claude Code

Use Rama's Claude plan without an API key: the app runs Rama's own Claude Code for its AI work, and Claude
Code in a terminal reads the app's data over MCP and can suggest changes that wait for approval in the app
(BLUEPRINT section 26).

- [x] M11.1 Provider `claude_code` ("Claude plan"): `claude -p` with no tools, settings, hooks, or MCP; allowlisted environment; US$0 cost.
- [x] M11.2 UI: Claude plan in Settings > AI and Welcome; "Use my Claude plan instead"; "Use with Claude Code" card with Connect and the command.
- [x] M11.3 MCP server (`python -m analyst mcp`, official `mcp` SDK): read-only tools from `metrics.py`; `suggest_change` through `proposals.suggest()`; hard rule 6 for mcp mode.
- [x] M11.4 Connect (`claude mcp add`), smoke test of the built sidecar in mcp mode.
- [x] M11.5 Docs: BLUEPRINT section 26, AGENTS.md rule 6 and code map, SETUP-API, README, RELEASE-TEST.
- [ ] M11.6 Manual test with the installed app (`docs/RELEASE-TEST.md`).

Done when: with no API key, Test, a report, and Ask AI work through the Claude plan, and `claude` in a
terminal answers from the app's numbers and adds a proposal that waits in Proposals.

## M12. Easier setup and reading

Make the first setup and the daily reading easier for someone doing this for the first time (BLUEPRINT 12
and 12.2).

- [x] M12.1 Ask AI renders Markdown answers (bold, italics, lists, headings), and offers question ideas by topic with tips.
- [x] M12.2 Real "Choose file…" buttons for the YouTube key file and the TikTok CSV import.
- [x] M12.3 Setup guide pages with drawn screens for YouTube (Google Personal mode), Instagram, Facebook Page, TikTok (live and file), and Telegram.
- [x] M12.4 Platform logos and section icons: Overview grouped by platform, Content, Whop, account cards, Welcome.
- [x] M12.5 `POST /api/system/open-link`: links open in the default browser from the desktop window (guides, post links, the cloud web page); fixes the Ask page on browsers whose `scrollIntoView` returns a Promise.
- [x] M12.6 Docs: BLUEPRINT 12.2, 19.1 (Personal mode), API and security rows; SETUP-API; AGENTS.md code map.
- [x] M12.7 Rama reviews the UI in a browser preview (approved 2026-12-27).
- [ ] M12.8 Rama connects YouTube with the guide alone (Google Personal mode).

Done when: a first-time user connects YouTube by following the guide in the app, without other help.

## M13. New and scheduled videos; Ask AI reads the app

Ask AI did not see a video that was just uploaded as private and scheduled: the post list skipped posts without
analytics, the collector did not read privacy or the publish time, and Ask AI only got the weekly summary. Now
the app reads them, and Ask AI gets everything the app knows (BLUEPRINT 8.4, 19.1).

- [x] M13.1 The YouTube collector reads `status` and `statistics`: privacy, scheduled publish time, and live
  view, like, and comment counts (migration 5).
- [x] M13.2 The post list includes posts without analytics (status scheduled, private, unlisted; numbers
  unknown); the weekly summary's top and weakest lists still only use posts with analytics.
- [x] M13.3 Ask AI reads the app: new and scheduled posts with title, description, and tags; every post; the
  posts the question names; pending proposals; past results; the latest report; new comments; data
  freshness; the app manual and the app's state (account status, AI settings and spend, Telegram and cloud
  setup, version), without secrets. It reviews scheduled videos and pasted drafts, and answers questions
  about the app itself.
- [x] M13.4 Ask AI collects new data first when the last collection is older than `ai.chat_refresh_minutes`
  (15); the note it gets has no error details.
- [x] M13.5 UI: status labels and "Views now" on Content, "New and scheduled" on Overview with "Check with Ask
  AI", "Before you publish" question ideas, the refresh setting in Settings > AI. MCP `summary` and `post`
  show status and upcoming posts.
- [x] M13.6 Tests (`tests/test_new_videos.py`) and docs.
- [ ] M13.7 Rama asks Ask AI to check a private, scheduled upload and gets a review of its title, description,
  and tags.

Done when: Ask AI reviews a private, scheduled video before it goes public.
