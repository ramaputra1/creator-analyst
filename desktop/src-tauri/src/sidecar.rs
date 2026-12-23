//! Runs the Python engine and talks to it over stdin/stdout (BLUEPRINT sections 3.1, 3.2, 13.2, 13.3).
//!
//! stdout carries `ANALYST_READY {...}` and `ANALYST_CMD {...}` lines; stdin takes `shutdown`,
//! `run <job>`, `pause`, `resume`. In a debug build, `ANALYST_BACKEND_CMD` (for example
//! `python -m analyst`) runs the engine from source instead of the bundled sidecar.

use std::path::PathBuf;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use serde::Deserialize;
use tauri::{AppHandle, Manager, Url};
use tauri_plugin_shell::process::{CommandChild, CommandEvent};
use tauri_plugin_shell::ShellExt;

use crate::{tray, MAIN};

const READY_TIMEOUT: Duration = Duration::from_secs(30);
const SHUTDOWN_GRACE: Duration = Duration::from_secs(3);

#[derive(Debug, Deserialize, PartialEq)]
pub struct Ready {
    pub port: u16,
    pub version: String,
    #[serde(default)]
    pub paused: bool,
}

/// One engine process. A restart creates a new Run, so events from an old process are ignored.
struct Run {
    child: Option<CommandChild>,
    exited: Arc<AtomicBool>,
}

#[derive(Default)]
pub struct Engine {
    run: Mutex<Option<Run>>,
    quitting: AtomicBool,
    splash_url: Mutex<Option<Url>>,
}

/// `ANALYST_READY {"port": 1, ...}` -> Ready. Any other line -> None.
pub fn parse_ready(line: &str) -> Option<Ready> {
    serde_json::from_str(line.trim().strip_prefix("ANALYST_READY ")?).ok()
}

/// 32 random bytes as hex, for the launch token.
pub fn random_hex(bytes: usize) -> Result<String, String> {
    let mut buf = vec![0u8; bytes];
    getrandom::fill(&mut buf).map_err(|e| format!("no OS randomness: {e}"))?;
    Ok(buf.iter().map(|b| format!("{b:02x}")).collect())
}

/// Split `ANALYST_BACKEND_CMD` into program + arguments. Whitespace separates words; single or
/// double quotes keep a path with spaces together (`"/path/with space/python" -m analyst`).
pub fn split_command(cmd: &str) -> Option<(String, Vec<String>)> {
    let mut words = Vec::new();
    let mut word = String::new();
    let mut quote: Option<char> = None;
    let mut started = false;
    for c in cmd.chars() {
        match (quote, c) {
            (Some(q), c) if c == q => quote = None,
            (Some(_), c) => word.push(c),
            (None, '"' | '\'') => {
                quote = Some(c);
                started = true;
            }
            (None, c) if c.is_whitespace() => {
                if started {
                    words.push(std::mem::take(&mut word));
                    started = false;
                }
            }
            (None, c) => {
                word.push(c);
                started = true;
            }
        }
    }
    if started {
        words.push(word);
    }
    let mut words = words.into_iter();
    let program = words.next()?;
    Some((program, words.collect()))
}

pub fn data_dir(app: &AppHandle) -> Result<PathBuf, String> {
    // A dev run may point the engine at another folder (for example the repo's ./data with sample data).
    if cfg!(debug_assertions) {
        if let Ok(dir) = std::env::var("ANALYST_DATA_DIR") {
            return Ok(PathBuf::from(dir));
        }
    }
    app.path()
        .app_data_dir()
        .map_err(|e| format!("no app data folder: {e}"))
}

/// Remember the splash URL so the window can go back to it to show an error.
pub fn remember_splash(app: &AppHandle) {
    if let Some(window) = app.get_webview_window(MAIN) {
        if let Ok(url) = window.url() {
            let engine = app.state::<Engine>();
            *engine.splash_url.lock().unwrap() = Some(url);
        }
    }
}

fn navigate(app: &AppHandle, url: Url) {
    if let Some(window) = app.get_webview_window(MAIN) {
        if let Err(e) = window.navigate(url) {
            log::error!("navigate failed: {e}");
        }
    }
}

fn splash(app: &AppHandle, error: Option<&str>) {
    let engine = app.state::<Engine>();
    let Some(mut url) = engine.splash_url.lock().unwrap().clone() else {
        return;
    };
    url.set_query(None);
    if let Some(message) = error {
        url.query_pairs_mut().append_pair("error", message);
    }
    navigate(app, url);
}

fn show_error(app: &AppHandle, message: &str) {
    log::error!("{message}");
    splash(app, Some(message));
    crate::show_main(app);
}

fn command(app: &AppHandle) -> Result<tauri_plugin_shell::process::Command, String> {
    #[cfg(debug_assertions)]
    if let Ok(cmd) = std::env::var("ANALYST_BACKEND_CMD") {
        let (program, args) = split_command(&cmd).ok_or("ANALYST_BACKEND_CMD is empty")?;
        let repo = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join("..")
            .join("..");
        log::info!("dev mode: running the engine with `{cmd}`");
        return Ok(app.shell().command(program).args(args).current_dir(repo));
    }
    app.shell()
        .sidecar("analyst-backend")
        .map_err(|e| format!("sidecar not found: {e}"))
}

/// `<data>/runtime`, emptied of folders that an engine left behind when it was killed (PyInstaller
/// names them `_MEI...`; a clean exit removes its own). Only one engine runs at a time.
pub fn runtime_dir(data: &std::path::Path) -> Result<String, String> {
    let runtime = data.join("runtime");
    if let Ok(entries) = std::fs::read_dir(&runtime) {
        for entry in entries.flatten() {
            if entry.file_name().to_string_lossy().starts_with("_MEI") {
                let _ = std::fs::remove_dir_all(entry.path());
            }
        }
    }
    std::fs::create_dir_all(&runtime).map_err(|e| format!("cannot create {}: {e}", runtime.display()))?;
    Ok(runtime.to_string_lossy().to_string())
}

/// Start the engine; when it prints READY, open its page in the main window.
pub fn start(app: &AppHandle) {
    if let Err(message) = try_start(app) {
        show_error(app, &message);
    }
}

fn try_start(app: &AppHandle) -> Result<(), String> {
    let token = random_hex(32)?;
    let data = data_dir(app)?;
    std::fs::create_dir_all(&data).map_err(|e| format!("cannot create {}: {e}", data.display()))?;
    let runtime = runtime_dir(&data)?;

    let (mut rx, child) = command(app)?
        .args(["serve", "--port", "0", "--stdin-watch"])
        .env("ANALYST_DATA_DIR", data.to_string_lossy().to_string())
        .env("ANALYST_LAUNCH_TOKEN", &token)
        .env("ANALYST_PARENT_PID", std::process::id().to_string())
        .env("PYTHONUNBUFFERED", "1")
        .env("PYTHONUTF8", "1")
        // The one-file engine unpacks Python into the temp folder. macOS deletes temp files that were
        // not touched for 3 days (Windows Storage Sense can too), which breaks an engine that runs for
        // days, for example HTTPS fails once certifi's cacert.pem is gone. Unpack under the data folder.
        .env("TMPDIR", &runtime)
        .env("TMP", &runtime)
        .env("TEMP", &runtime)
        .spawn()
        .map_err(|e| format!("The engine could not be started: {e}"))?;
    log::info!("engine started, pid {}", child.pid());

    let ready = Arc::new(AtomicBool::new(false));
    let exited = Arc::new(AtomicBool::new(false));
    let engine = app.state::<Engine>();
    engine.quitting.store(false, Ordering::SeqCst);
    *engine.run.lock().unwrap() = Some(Run {
        child: Some(child),
        exited: exited.clone(),
    });

    // Events from this process.
    let handle = app.clone();
    let (ready_flag, exited_flag) = (ready.clone(), exited.clone());
    tauri::async_runtime::spawn(async move {
        while let Some(event) = rx.recv().await {
            match event {
                CommandEvent::Stdout(bytes) => {
                    let line = String::from_utf8_lossy(&bytes);
                    if let Some(info) = parse_ready(&line) {
                        log::info!("engine {} ready on port {}", info.version, info.port);
                        ready_flag.store(true, Ordering::SeqCst);
                        tray::set_paused(&handle, info.paused);
                        let launch =
                            format!("http://127.0.0.1:{}/auth/launch?token={token}", info.port);
                        match Url::parse(&launch) {
                            Ok(url) => navigate(&handle, url),
                            Err(e) => show_error(&handle, &format!("Bad engine address: {e}")),
                        }
                    } else if line.starts_with("ANALYST_CMD ") {
                        log::info!("engine command (not handled yet): {}", line.trim());
                        // M8: notifications
                    }
                }
                // The engine masks tokens in its own log lines.
                CommandEvent::Stderr(bytes) => {
                    log::info!("engine: {}", String::from_utf8_lossy(&bytes).trim_end())
                }
                CommandEvent::Error(e) => log::warn!("engine output error: {e}"),
                CommandEvent::Terminated(payload) => {
                    exited_flag.store(true, Ordering::SeqCst);
                    let engine = handle.state::<Engine>();
                    let current = engine
                        .run
                        .lock()
                        .unwrap()
                        .as_ref()
                        .is_some_and(|r| Arc::ptr_eq(&r.exited, &exited_flag));
                    if current && !engine.quitting.load(Ordering::SeqCst) {
                        show_error(&handle, &format!(
                            "The engine stopped unexpectedly (exit code {}). Check the log folder, then press Restart.",
                            payload.code.map_or("unknown".into(), |c| c.to_string())));
                    }
                    break;
                }
                _ => {}
            }
        }
    });

    // READY timeout.
    let handle = app.clone();
    std::thread::spawn(move || {
        std::thread::sleep(READY_TIMEOUT);
        if !ready.load(Ordering::SeqCst) && !exited.load(Ordering::SeqCst) {
            show_error(&handle, "The engine did not start within 30 seconds.");
        }
    });
    Ok(())
}

/// Write one command line to the engine's stdin.
pub fn send(app: &AppHandle, line: &str) {
    let engine = app.state::<Engine>();
    let mut run = engine.run.lock().unwrap();
    let Some(child) = run.as_mut().and_then(|r| r.child.as_mut()) else {
        log::warn!("engine not running, `{line}` not sent");
        return;
    };
    if let Err(e) = child.write(format!("{line}\n").as_bytes()) {
        log::warn!("could not send `{line}` to the engine: {e}");
    }
}

/// Ask the engine to shut down, wait up to 3 seconds, then kill it. Safe to call more than once.
pub fn stop(app: &AppHandle) {
    let engine = app.state::<Engine>();
    engine.quitting.store(true, Ordering::SeqCst);
    let Some(mut run) = engine.run.lock().unwrap().take() else {
        return;
    };
    let Some(mut child) = run.child.take() else {
        return;
    };
    let _ = child.write(b"shutdown\n");
    let deadline = Instant::now() + SHUTDOWN_GRACE;
    while !run.exited.load(Ordering::SeqCst) && Instant::now() < deadline {
        std::thread::sleep(Duration::from_millis(50));
    }
    if !run.exited.load(Ordering::SeqCst) {
        log::warn!("engine did not stop within 3 seconds, killing it");
        let _ = child.kill();
    } else {
        log::info!("engine stopped");
    }
}

#[tauri::command]
pub fn restart_engine(app: AppHandle) {
    stop(&app);
    splash(&app, None);
    start(&app);
}

#[tauri::command]
pub fn open_log_folder(app: AppHandle) -> Result<(), String> {
    let logs = data_dir(&app)?.join("logs");
    std::fs::create_dir_all(&logs).map_err(|e| e.to_string())?;
    let opener = if cfg!(target_os = "macos") {
        "open"
    } else if cfg!(target_os = "windows") {
        "explorer"
    } else {
        "xdg-open"
    };
    std::process::Command::new(opener)
        .arg(&logs)
        .spawn()
        .map(|_| ())
        .map_err(|e| e.to_string())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_ready_line() {
        let ready = parse_ready(
            "ANALYST_READY {\"port\": 51234, \"version\": \"0.2.0\", \"paused\": true}\n",
        )
        .unwrap();
        assert_eq!(
            ready,
            Ready {
                port: 51234,
                version: "0.2.0".into(),
                paused: true
            }
        );
        let old = parse_ready("ANALYST_READY {\"port\": 1, \"version\": \"0.1.0\"}").unwrap();
        assert!(!old.paused);
    }

    #[test]
    fn ignores_other_lines() {
        assert!(parse_ready("INFO starting").is_none());
        assert!(parse_ready("ANALYST_READY not json").is_none());
        assert!(parse_ready("ANALYST_CMD {\"cmd\": \"notify\"}").is_none());
    }

    #[test]
    fn random_hex_is_64_chars_and_differs() {
        let a = random_hex(32).unwrap();
        let b = random_hex(32).unwrap();
        assert_eq!(a.len(), 64);
        assert!(a.chars().all(|c| c.is_ascii_hexdigit()));
        assert_ne!(a, b);
    }

    #[test]
    fn splits_backend_command() {
        assert_eq!(
            split_command("python -m analyst"),
            Some(("python".into(), vec!["-m".into(), "analyst".into()]))
        );
        assert_eq!(split_command("   "), None);
        assert_eq!(
            split_command("\"/a b/python\" -m analyst"),
            Some(("/a b/python".into(), vec!["-m".into(), "analyst".into()]))
        );
        assert_eq!(split_command("'/x y/py'"), Some(("/x y/py".into(), vec![])));
    }

    #[test]
    fn runtime_dir_is_made_and_old_unpacked_folders_go() {
        let data = std::env::temp_dir().join(format!("sa-runtime-test-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&data);
        std::fs::create_dir_all(data.join("runtime/_MEI123abc/certifi")).unwrap();
        std::fs::write(data.join("runtime/keep.txt"), "x").unwrap();
        let path = runtime_dir(&data).unwrap();
        assert_eq!(std::path::PathBuf::from(&path), data.join("runtime"));
        assert!(!data.join("runtime/_MEI123abc").exists());
        assert!(data.join("runtime/keep.txt").exists());
        std::fs::remove_dir_all(&data).unwrap();
    }
}
