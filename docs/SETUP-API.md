# API keys and accounts guide

Every key is pasted into the app (Settings) and then stored in the macOS Keychain or the Windows
Credential Manager. Never store keys in a file or in the repo. Each platform's console changes often;
if a menu name differs, look for the feature name.

## AI

### Claude (default)

Option 1, no key to create: install the `ant` CLI, run `ant auth login` in a terminal, then sign in
with a Claude Console account (separate from a claude.ai account). Leave the API key field in Settings
empty; the SDK uses that sign-in.

Option 2: create an API key in the Claude Console (platform.claude.com), then paste it into Settings > AI.

If you also use Claude Code for coding and Claude Code warns that its `/login` is expiring or has
ended, run `/login` first before continuing. Otherwise Claude Code can switch to the `ant` sign-in
without asking, which sends your conversation to the Claude Console organization and bills it there.

Default model: `claude-opus-5-5` (US$4 input / US$20 output per 1 million tokens). Budget option:
`claude-haiku-5-5` (US$0.10 / US$0.50).

### OpenAI, Gemini, Ollama

- OpenAI: create an API key in the OpenAI platform dashboard and paste it into Settings > AI.
- Gemini: create an API key in Google AI Studio. Flash models have a free tier; read the free tier's
  data-use terms before using it.
- Ollama (free, local): install it from ollama.com, run `ollama pull <model name>`, then choose
  Ollama in Settings. Needs 16 GB of RAM or more for decent results.

## YouTube (Google Cloud, free)

1. Open console.cloud.google.com and create a new project, for example `social-analyst`.
2. APIs & Services > Library: enable YouTube Data API v3, YouTube Analytics API, and YouTube
   Reporting API.
3. Google Auth Platform (OAuth consent screen): type External, fill in the app name and email.
   Add the scopes `youtube.readonly`, `yt-analytics.readonly`, and `youtube.force-ssl`.
4. Change the publishing status to In production. In Testing status, permission expires every 7 days.
5. Credentials (Clients) > Create OAuth client ID > type Desktop app. Download its JSON file.
6. In the app: Settings > Accounts > YouTube > upload the JSON file > Connect.
7. The browser shows "Google hasn't verified this app". Click Advanced, then Go to social-analyst.
   This is safe because the app is your own.
8. For the Proposals feature, press Allow changes and accept the extra permission.

Once connected, delete the JSON file from your Downloads folder. Its contents are already in the keychain.

## Instagram (Instagram API with Instagram Login)

1. Switch the Instagram account to Professional (Creator or Business) in the Instagram app's settings.
2. Open developers.facebook.com > My Apps > Create App. Choose the use case for the Instagram API with
   Instagram login.
3. In the Instagram API settings, add your Instagram account as a tester if asked,
   then accept the invitation in the Instagram app.
4. In the Generate access tokens section, add your account, sign in, then copy the token. This token
   is valid for 60 days.
5. Paste it into Settings > Accounts > Instagram > Test. The app refreshes the token itself before it
   expires, as long as the app is opened at least once every 60 days.

The app stays in development mode. No app review is needed for your own account.

## Facebook Page

1. Make sure you have a Facebook Page (not a personal profile) managed by your Facebook account.
2. Use the same Meta app. Note the App ID and App Secret (App settings > Basic).
3. Open Graph API Explorer, choose that app, create a User Token with the permissions `pages_show_list`,
   `pages_read_engagement`, `read_insights`, then copy the token.
4. In the app: Settings > Accounts > Facebook. Paste the App ID, App Secret, and that token, press Exchange
   for Page token, then choose your Page.

The Page token from this process has no expiry date, but it is revoked if the Facebook password or the
app's permissions change. If that happens, repeat steps 3 and 4.

## TikTok

Path 1, CSV import (no developer app): open TikTok Studio on the web, go to Analytics, download the data,
then import it in the app (Settings > Accounts > TikTok CSV import). If the download is an Excel
file, open it and save it as CSV first. Check that the guessed columns are right before saving.

Path 2, Display API through the sandbox:

1. Switch the TikTok account to Creator or Business if it is not already.
2. Open developers.tiktok.com, create an app, add the Login Kit (Desktop) and Display API products with
   the scopes `user.info.basic`, `user.info.stats`, `video.list`.
3. Redirect URI: `http://127.0.0.1:*/oauth/tiktok/callback` (wildcard ports are supported for desktop).
4. Create a sandbox and add your TikTok account as a target user (up to 10 of your own accounts).
5. Copy the sandbox client key and client secret into Settings > Accounts > TikTok (Save each), then
   press Connect TikTok.

TikTok access tokens last 2 hours and are refreshed automatically before each use. The refresh token
lasts 180 days and is renewed every day by the app, so you only connect again if the app was closed
for months or you removed its access in TikTok.

## Telegram

1. In Telegram, open @BotFather, send `/newbot`, follow the steps, and copy the bot token.
2. Paste it into Settings > Telegram > Bot token and press Save, then press Show pairing code.
   The app shows a 6-digit code.
3. Send that code to your new bot within 10 minutes. The bot will only serve your chat. Five wrong
   codes use up the code; press Show pairing code again for a new one.

## Whop

No key. Record campaigns on the Whop page (rate per 1,000 views, payout cap, duration,
platforms), then link clips to campaigns.
