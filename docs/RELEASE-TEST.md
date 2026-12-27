# Release test checklist (M7.2, M7.4, M9.6, M10.6, and M11.6)

Run this for the first release, and again when the shell, the sidecar, or packaging changes.
Tick each box in the pull request or the release notes.

## M7.2 Windows install (PC or virtual machine)

Windows 10 or 11, 64-bit, ideally a clean user account.

- [ ] Download `Social.Analyst_<version>_x64-setup.exe` from the draft release.
- [ ] SmartScreen shows "Windows protected your PC"; More info > Run anyway works.
- [ ] Setup finishes. On a machine without WebView2, setup installs it.
- [ ] Start Social Analyst from the Start menu: the "Starting…" window appears, then the Welcome page.
- [ ] No black console window appears at any point.
- [ ] Settings > Telegram, AI key, and one account can be saved (secrets go to Windows Credential Manager).
- [ ] Close the window: the app stays in the tray. Tray > Open Social Analyst brings it back.
- [ ] Tray > Collect data now runs; Settings shows the job.
- [ ] Tray > Pause schedule toggles, and the Settings page shows it.
- [ ] Turn on Tray > Start at login, sign out and in: the app starts in the tray.
- [ ] Start the app a second time: the existing window comes to the front (single instance).
- [ ] Tray > Quit Social Analyst: `analyst-backend.exe` is gone from Task Manager.
- [ ] A Windows user name with a space or non-English letters works (data folder in `%APPDATA%`).

## Mac install (downloaded build)

- [ ] Download the `.dmg` from the draft release, drag to Applications, open.
- [ ] macOS blocks it; System Settings > Privacy & Security > Open Anyway works.
- [ ] Same checks as Windows: Welcome, tray (menu bar), close-to-tray, single instance, Quit stops the engine.

## M7.4 Update keeps data

1. [ ] Install the previous release (or build the old tag), open it, add data: load sample data or connect
   an account, save settings, approve or reject a proposal.
2. [ ] Quit from the tray.
3. [ ] Install the new release over it.
4. [ ] Open it: Settings, connections, reports, proposals, and data are all still there.
5. [ ] Settings > Social Analyst shows the new version.
6. [ ] `logs/backend.log` shows no errors at start.

## M9.6 Cloud history (after the setup in SETUP-API.md, "Cloud history")

- [ ] Settings > Cloud history shows the notice before anything else; "Not now" changes nothing.
- [ ] "Yes, use my Google Drive" opens Google; the consent screen asks only for Social Analyst's own
      data in Google Drive. After sign-in the card shows "On" with your email.
- [ ] Within 5 minutes "Last sync" is filled and "Size in your Drive" shows a few hundred KB.
- [ ] Google Drive > Settings > Manage apps lists Social Analyst with hidden app data.
- [ ] Open the web page on a phone, sign in with the same account: Overview, Content, Reports,
      Proposals, and Ask history match the app. (This also confirms that the Desktop and Web clients
      of one project share the app folder.)
- [ ] Approve a pending proposal on the phone (it asks twice). Within 5 minutes the app applies it;
      after Reload the page shows it as executed, "decided in the web page".
- [ ] Edit a pending proposal in the app, then approve the old version on the page: it is not
      applied, and the page shows "edited in the app".
- [ ] Sign out on the page: the app's card still says "On".
- [ ] Turn off: the page loses access after its token ends; the files stay. Turn on again works.
- [ ] Delete cloud history: Manage apps in Google Drive shows no hidden data any more.

## M10.6 Move between computers

Two computers (A and B), the same Google account, cloud history on A first.

- [ ] A: turning on asks for a name under the notice (the field suggests the computer's name). Settings
      shows "This computer runs Social Analyst: <A>", and the sidebar says "Runs on this computer".
- [ ] A computer that agreed to the old notice (v0.4.0) shows the updated notice once; after "Yes" it
      syncs again without a new Google sign-in.
- [ ] B: install, Welcome > Cloud history, name B, sign in. B shows "Social Analyst runs on <A>. This
      computer is paused." on every page; Collect on B says "Paused"; nothing new appears in Drive.
- [ ] B: Move here asks a second time, then the app reloads into Welcome with "Moved from <A>". The
      reports, proposals, numbers, and schedule from A are there; `backups/before-move-*.db` exists.
- [ ] B: the accounts whose logins are not on B say "Login needed"; connect them, paste the AI key and
      the Telegram token, pair Telegram again.
- [ ] A: within 5 minutes (or at its next start) A shows "Social Analyst moved to <B>"; Telegram (still
      paired on A) gets one message; Collect and Approve on A say "Paused".
- [ ] The web page footer says "Runs on <B>"; approving there is applied by B.
- [ ] A: Turn off does not sign B out (B's card still says "On").
- [ ] Move back to A: A's data matches B's, A's Telegram pairing still works, B pauses.

## M11.6 Claude plan through Claude Code

On a computer with Claude Code installed and signed in (`claude` in a terminal), and no Claude API key.

- [ ] Settings > AI shows "Claude plan" with "Claude Code found". Choose it, Save, Test: "Claude plan answered
      with ... (no API cost: it uses your Claude plan)."
- [ ] Choose Claude without a key: "Use my Claude plan instead" appears and switches to Claude plan.
- [ ] Reports > Write a report works; Settings > AI > Cost this month shows the calls at US$0.
- [ ] Ask AI answers a follow-up question that needs the earlier answer.
- [ ] Use with Claude Code > Connect says "Connected". In a terminal, `claude mcp list` shows
      `social-analyst` as connected.
- [ ] In `claude`: "How did my channel do this week?" quotes numbers from the app. "Suggest a better title
      for my weakest video" adds a proposal that shows as pending in Proposals; nothing changed on YouTube.
- [ ] Asking for a change to a Whop clip is refused.
- [ ] Quit Social Analyst: the terminal questions still work (data as of the last collect).
