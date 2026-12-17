//! Social Analyst desktop shell: window, tray, sidecar, autostart, single instance.
//! Business logic lives in the Python engine (AGENTS.md hard rule 11).

mod shell_state;
mod sidecar;
mod tray;

use tauri::{AppHandle, Manager, RunEvent, WebviewUrl, WebviewWindowBuilder, WindowEvent};
use tauri_plugin_autostart::MacosLauncher;

pub const MAIN: &str = "main";
const HIDDEN_ARG: &str = "--hidden";

const CLOSE_HINT_JS: &str = r#"(() => {
  const el = document.createElement("div");
  el.textContent = "Social Analyst keeps running in the tray. Use the tray icon to open it again or to quit.";
  el.style.cssText = "position:fixed;left:50%;bottom:24px;transform:translateX(-50%);z-index:2147483647;" +
    "max-width:420px;padding:12px 16px;border-radius:10px;background:#111827;color:#fff;" +
    "font:14px -apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;box-shadow:0 8px 24px rgba(0,0,0,.25)";
  document.body.appendChild(el);
})();"#;

pub fn show_main(app: &AppHandle) {
    if let Some(window) = app.get_webview_window(MAIN) {
        let _ = window.unminimize();
        let _ = window.show();
        let _ = window.set_focus();
    }
}

/// Closing the window only hides it. The first time, say so before hiding.
fn hide_main(app: &AppHandle) {
    let Some(window) = app.get_webview_window(MAIN) else {
        return;
    };
    let mut state = shell_state::load(app);
    if state.close_hint_shown {
        let _ = window.hide();
        return;
    }
    state.close_hint_shown = true;
    shell_state::save(app, &state);
    let _ = window.eval(CLOSE_HINT_JS);
    std::thread::spawn(move || {
        std::thread::sleep(std::time::Duration::from_millis(2500));
        let _ = window.hide();
    });
}

pub fn quit(app: &AppHandle) {
    sidecar::stop(app);
    app.exit(0);
}

/// Release builds turn on Start at login the first time the app runs.
fn first_run(app: &AppHandle) {
    let mut state = shell_state::load(app);
    if state.first_run_done {
        return;
    }
    if cfg!(not(debug_assertions)) {
        use tauri_plugin_autostart::ManagerExt;
        if let Err(e) = app.autolaunch().enable() {
            log::error!("could not turn on Start at login: {e}");
        }
    }
    state.first_run_done = true;
    shell_state::save(app, &state);
}

pub fn run() {
    let hidden = std::env::args().any(|a| a == HIDDEN_ARG);
    tauri::Builder::default()
        // Registered first, so a second launch only focuses the running app.
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            show_main(app)
        }))
        .plugin(
            tauri_plugin_log::Builder::new()
                .level(log::LevelFilter::Info)
                .build(),
        )
        .plugin(tauri_plugin_shell::init())
        .plugin(tauri_plugin_autostart::init(
            MacosLauncher::LaunchAgent,
            Some(vec![HIDDEN_ARG]),
        ))
        .manage(sidecar::Engine::default())
        .invoke_handler(tauri::generate_handler![
            sidecar::restart_engine,
            sidecar::open_log_folder
        ])
        .setup(move |app| {
            WebviewWindowBuilder::new(app, MAIN, WebviewUrl::App("index.html".into()))
                .title("Social Analyst")
                .inner_size(1280.0, 860.0)
                .min_inner_size(900.0, 600.0)
                .visible(!hidden)
                .build()?;
            let handle = app.handle();
            sidecar::remember_splash(handle);
            first_run(handle);
            tray::create(handle)?;
            sidecar::start(handle);
            Ok(())
        })
        .on_window_event(|window, event| {
            if let WindowEvent::CloseRequested { api, .. } = event {
                if window.label() == MAIN {
                    api.prevent_close();
                    hide_main(window.app_handle());
                }
            }
        })
        .build(tauri::generate_context!())
        .expect("error while building the Social Analyst app")
        .run(|app, event| {
            if let RunEvent::Exit = event {
                sidecar::stop(app); // no-op when Quit already stopped it
            }
        });
}
