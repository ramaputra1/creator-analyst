# Release test checklist (M7.2 and M7.4)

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
