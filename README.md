# Social Analyst

A personal desktop app (macOS and Windows) + Telegram bot that reads official social media analytics,
then lets an AI act as your social media manager: it writes weekly reports, answers questions, and
proposes changes that are only applied after you press **Approve**.

## Start here

This repo is a starter kit. The Python engine, YouTube collector, AI reports, Telegram bot, and React UI
already work and are tested (`python -m pytest -q`). The rest is built step by step following these documents:

| File | Purpose |
| --- | --- |
| [AGENTS.md](AGENTS.md) | Rules for the AI coding agent in your IDE (Claude Code reads it through CLAUDE.md) |
| [docs/BLUEPRINT.md](docs/BLUEPRINT.md) | Full spec: architecture, data, API, security, build |
| [docs/ROADMAP.md](docs/ROADMAP.md) | Stages M0 to M8 with tasks and done criteria |
| [docs/PROMPTS.md](docs/PROMPTS.md) | Ready-to-use prompts per task |
| [docs/SETUP-API.md](docs/SETUP-API.md) | How to get API keys and connect accounts |

Progress is tracked in the ROADMAP.

## Install

Download the installer from the latest [GitHub Release](https://github.com/ramaputra1/creator-analyst/releases):

| Computer | File |
| --- | --- |
| Mac with Apple Silicon (M1 or newer) | `Social.Analyst_<version>_aarch64.dmg` |
| Windows 10 or 11, 64-bit | `Social.Analyst_<version>_x64-setup.exe` |

Intel Macs: there is no ready-made installer; build it on that Mac (see "Desktop app" below).

The app is not signed with an Apple or Microsoft certificate yet, so the system warns the first time.

**Mac**

1. Open the `.dmg` and drag **Social Analyst** to **Applications**.
2. Open Social Analyst from Applications. macOS says it cannot verify the app: click **Done**.
   (Right-click > Open no longer skips this since macOS 15 Sequoia.)
3. Open **System Settings > Privacy & Security**, scroll down to the message about Social Analyst,
   click **Open Anyway**, and enter your Mac password. After this it opens normally.
4. Terminal alternative: `xattr -dr com.apple.quarantine "/Applications/Social Analyst.app"`

**Windows**

1. Run the `-setup.exe`. SmartScreen shows "Windows protected your PC".
2. Click **More info**, then **Run anyway**, and follow the setup.
3. WebView2 is installed automatically if it is missing (Windows 11 already has it).

**First start**: the app opens a small "Starting…" window while the engine unpacks (10-20 seconds the
first time), then the Welcome page. Closing the window keeps the app running in the tray (menu bar on
Mac) so schedules keep working; quit from the tray icon.

**Updating**: quit Social Analyst from the tray icon, then install the new version over the old one.
Your data (database, settings, logs, backups) is kept in the app data folder:
`~/Library/Application Support/com.rama.socialanalyst` on Mac, `%APPDATA%\com.rama.socialanalyst` on
Windows. Secrets stay in the system keychain.

**Uninstalling**: delete the app (Mac) or use Settings > Apps (Windows). The data folder above and the
keychain entries stay until you delete them.

### Making a release (maintainer)

```bash
python packaging/version.py --bump 0.4.0      # one version in every file
# review, commit, push, merge to main, then on main:
git tag v0.4.0 && git push origin v0.4.0      # starts .github/workflows/release.yml
```

The workflow tests, builds the Mac and Windows installers, and attaches them to a **draft** release.
Check the draft on GitHub, then press Publish.

## Try it now with sample data

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
cd web && npm install && npm run build && cd ..
python -m analyst sample                          # fake data in data/sample.db
python -m analyst --db data/sample.db serve       # prints an "Open Social Analyst: http://127.0.0.1:8000/auth/launch?token=..." link
```
Open the printed link. The engine only listens on 127.0.0.1. Ask AI and the report button need an
AI provider: an API key for Claude, OpenAI, or Gemini, or a local Ollama (see below).

To work on the UI: run `ANALYST_DEV=1 python -m analyst --db data/sample.db serve` (dev mode needs no
launch link), then `cd web && npm run dev` and open http://localhost:5173 (`/api` is forwarded to
port 8000).

Tests: `python -m pytest -q` and `ruff check .`

## Desktop app (macOS)

Needs Rust (https://rustup.rs) and Xcode Command Line Tools. Then:

```bash
cd desktop && npm ci && cd ..
python packaging/build_sidecar.py        # web build + PyInstaller engine -> desktop/src-tauri/binaries/
python packaging/smoke_test.py           # the built engine starts, answers, and shuts down
cd desktop && npm run tauri build        # .app and .dmg in desktop/src-tauri/target/release/bundle/
```

The app is ad-hoc signed, not notarized. An app built on the same Mac opens without a warning; a
downloaded one needs Open Anyway (see "Install"). For development, `ANALYST_BACKEND_CMD="python -m analyst"
npm run tauri dev` runs the engine from source (see AGENTS.md).

## Keys and accounts

On first start the app opens a Welcome wizard: the AI (Claude, your Claude plan, OpenAI, Gemini, or local Ollama) and its key, your
accounts (YouTube, Instagram, Facebook Page, TikTok), Telegram, cloud history, and a first data collection. Every step
is optional. Everything can be changed later in **Settings**. Each account card has a step-by-step guide with
pictures; the same steps are in [docs/SETUP-API.md](docs/SETUP-API.md). Secrets live in the system keychain (macOS Keychain, Windows
Credential Manager), never in files. Schedule, time zone, goals, and the channel profile are stored
in the database.

The terminal works too:

```bash
python -m analyst secret-set anthropic_api_key       # typed, not echoed
python -m analyst youtube-login client_secret.json --write
python -m analyst secret-status                      # which secrets are set, never the values
```

For dev without the keychain, `ANALYST_SECRETS=env` reads `ANALYST_SECRET_<NAME>` variables instead
(see `.env.example`). Settings from an old `config.yaml` are imported once into the database on first start.

**Claude plan, no API key.** With Claude Pro or Max, install Claude Code, sign in once with `claude` in a
terminal, and choose **Claude plan** in Settings > AI. **Use with Claude Code** there connects Claude Code to
the app, so you can ask about your channels in a terminal; its suggestions wait in Proposals for your
approval. See [docs/SETUP-API.md](docs/SETUP-API.md#your-claude-plan-no-api-key).

## Cloud history (optional)

Settings > Cloud history keeps a copy of your history in your own Google Drive (a hidden app folder,
about 1–20 MB per year) after you agree to a notice. A web page then shows your dashboard, reports, and
proposals on any device, and lets you approve or reject proposals; the app on your computer makes the
change. No server and no cost. Maintainer setup: [docs/SETUP-API.md](docs/SETUP-API.md#cloud-history-google-drive-free-optional).

**New computer?** Install the app there, turn on cloud history with the same Google account, and choose
**Move here**. Your data comes along; the old computer pauses by itself. Logins and API keys never go to
Google Drive, so you connect them once on the new computer.

## Whop campaigns

On the **Whop** page: add a campaign (rate per 1,000 views, max payout, counting window),
then link clips. The app computes the estimated payout and sends an alert 3 days and 1 day
before a clip stops being counted. The AI never proposes edits to linked clips.

## Structure

```
analyst/
  __main__.py            `python -m analyst <command>` (PyInstaller entry)
  api/                   local HTTP API: create_app(), routers, SPA
  security.py            launch token, session cookie, Host and Origin checks
  control.py             stdin/stdout protocol with the desktop shell
  paths.py               data, log, backup, and static folders
  settings.py            non-secret settings (settings table)
  secrets.py             keychain access (keyring, memory, env backends)
  accounts.py            connection status per platform (accounts table)
  schedule.py            scheduler from settings, catch-up, pause
  oauth/                 YouTube and TikTok logins in the browser (loopback + PKCE)
  logs.py                logging to stderr + logs/backend.log, tokens masked
  telegram_bot.py        two-way Telegram bot
  jobs.py                jobs: collect, alerts, report + proposals, backup, outcomes
  collectors/            YouTube, Instagram, Facebook Page, TikTok (+ base.py: retries, metric probing)
  imports.py             TikTok Studio CSV import
  metrics.py             every number is computed here
  report.py, chat.py     report and Q&A prompts
  proposals.py           AI proposals: approve, apply, revert, safeguards
  actions/               executors that write to YouTube (only from an approved proposal)
  comments.py            AI reply drafts for viewer comments
  outcomes.py            did a change help? 7- and 14-day checks against similar videos
  ai/                    AI layer: registry (budget, cost), pricing, Claude/Claude plan/OpenAI/Gemini/Ollama providers
  mcp_server.py          Claude Code reads the app over MCP (python -m analyst mcp)
  db.py                  SQLite schema + versioned migrations
  cli.py                 command line (serve, sample, youtube-login, secret-set, collect, report, ...)
web/                     React UI (Vite + Tailwind + Recharts)
```

## YouTube data notes

- Analytics data lags 2–3 days; the week is counted back from the last date that has data.
- Counted watch hours include Shorts. YPP only counts public long-form videos.
- Videos ≤ 3 minutes are treated as Shorts (an estimate based on duration).
- Impressions and thumbnail CTR are only available through the Reporting API. Connecting YouTube
  creates the reach report jobs; Google needs about two days to produce the first files (used in M8).

## Old server mode (not maintained)

The section below is from the server version, before the desktop design. It no longer works since M1:
the engine only accepts requests for 127.0.0.1, password login was removed, and keys live in the
keychain instead of `.env`. Kept for reference only.

### Install on a server (VPS)

You need a small Linux server that runs 24/7 (1 GB RAM is enough), for example Oracle Cloud Always Free
or a US$5 VPS. Install Docker, then:

```bash
git clone <this-repo> social-analyst && cd social-analyst
cp .env.example .env          # fill in every value, see below
cp config.example.yaml config.yaml
docker compose up -d --build
```

The dashboard deliberately listens only on `127.0.0.1:8000`. Pick one way to open it from outside:

- **Tailscale (free, safest, no domain):** install Tailscale on the server and your phone/laptop,
  then open `http://<server-name>:8000` after changing the port in `docker-compose.yml` to `"8000:8000"`
  and closing port 8000 to the public in the firewall. Only your devices can open it.
- **Your own domain + HTTPS:** point a subdomain (e.g. `analyst.yourdomain.com`) at the server IP,
  set `DOMAIN` in `.env`, then `docker compose --profile https up -d`. Caddy handles the HTTPS certificate.

The Telegram bot uses long polling, so it needs no domain or open port.

### Filling in .env

**Dashboard login:** `APP_PASSWORD` (a long password) and `APP_SECRET_KEY`
(`python -c "import secrets; print(secrets.token_hex(32))"`).

**Claude API:** create an account at https://platform.claude.com (Claude Console, separate from a
claude.ai subscription), create an API key, set `ANTHROPIC_API_KEY`. Set a small monthly spend limit
(e.g. US$5). The weekly report + proposals cost about US$0.20–0.40; one question about US$0.02–0.05.

**Telegram:**
1. Chat with @BotFather, send `/newbot`, set `TELEGRAM_BOT_TOKEN`.
2. Run the app and send any message to the bot. The bot replies with your chat id.
3. Set `TELEGRAM_CHAT_ID` to that number, then run `docker compose up -d` again.
The bot only serves that chat id; anyone else who finds the bot cannot see any data.

**YouTube (once, on your laptop):**
1. Open https://console.cloud.google.com and create a new project (free).
2. **APIs & Services > Library**: enable **YouTube Data API v3** and **YouTube Analytics API**.
3. **OAuth consent screen**: type *External*, fill in the app name and email. Change the publishing status to
   **In production**. If left in *Testing*, the refresh token expires every 7 days.
   The "app not verified" warning at login is normal for a personal app.
4. **Credentials > Create credentials > OAuth client ID**, type *Desktop app*, download its JSON as
   `client_secret.json` (already in `.gitignore`, never commit it).
5. On your laptop, sign in with the Google account that owns the channel:
   ```bash
   python -m analyst.cli youtube-login client_secret.json --write
   ```
   `--write` grants permission to change titles, descriptions, tags, thumbnails, playlists, and to post
   comment replies, used only when you press Approve on a proposal. Without `--write`, the app only reads and proposals are done manually.
6. Set `YT_CLIENT_ID`, `YT_CLIENT_SECRET` (from the JSON) and `YT_REFRESH_TOKEN` (from step 5).
