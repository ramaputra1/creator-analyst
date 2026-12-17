//! Tray menu: Open, Collect data now, Pause schedule, Start at login, Quit (BLUEPRINT section 3.2).

use tauri::menu::{CheckMenuItem, Menu, MenuEvent, MenuItem, PredefinedMenuItem};
use tauri::tray::TrayIconBuilder;
use tauri::{AppHandle, Manager, Wry};
use tauri_plugin_autostart::ManagerExt;

use crate::sidecar;

struct Items {
    pause: CheckMenuItem<Wry>,
    autostart: CheckMenuItem<Wry>,
}

pub fn create(app: &AppHandle) -> tauri::Result<()> {
    let open = MenuItem::with_id(app, "open", "Open Social Analyst", true, None::<&str>)?;
    let collect = MenuItem::with_id(app, "collect", "Collect data now", true, None::<&str>)?;
    let pause = CheckMenuItem::with_id(app, "pause", "Pause schedule", true, false, None::<&str>)?;
    let at_login = app.autolaunch().is_enabled().unwrap_or(false);
    let autostart = CheckMenuItem::with_id(
        app,
        "autostart",
        "Start at login",
        true,
        at_login,
        None::<&str>,
    )?;
    let quit = MenuItem::with_id(app, "quit", "Quit Social Analyst", true, None::<&str>)?;
    let menu = Menu::with_items(
        app,
        &[
            &open,
            &PredefinedMenuItem::separator(app)?,
            &collect,
            &pause,
            &autostart,
            &PredefinedMenuItem::separator(app)?,
            &quit,
        ],
    )?;
    app.manage(Items { pause, autostart });

    let mut tray = TrayIconBuilder::with_id("main")
        .tooltip("Social Analyst")
        .menu(&menu)
        .show_menu_on_left_click(true)
        .on_menu_event(on_menu_event);
    if let Some(icon) = app.default_window_icon() {
        tray = tray.icon(icon.clone());
    }
    tray.build(app)?;
    Ok(())
}

fn on_menu_event(app: &AppHandle, event: MenuEvent) {
    match event.id().as_ref() {
        "open" => crate::show_main(app),
        "collect" => sidecar::send(app, "run collect"),
        "pause" => {
            // A check item flips itself when clicked; send the state it now shows.
            let paused = app.state::<Items>().pause.is_checked().unwrap_or(false);
            sidecar::send(app, if paused { "pause" } else { "resume" });
        }
        "autostart" => {
            let items = app.state::<Items>();
            let wanted = items.autostart.is_checked().unwrap_or(false);
            let result = if wanted {
                app.autolaunch().enable()
            } else {
                app.autolaunch().disable()
            };
            if let Err(e) = result {
                log::error!("could not change Start at login: {e}");
                let _ = items.autostart.set_checked(!wanted);
            }
        }
        "quit" => crate::quit(app),
        _ => {}
    }
}

/// Called when the engine reports READY, so the checkbox matches the saved setting.
pub fn set_paused(app: &AppHandle, paused: bool) {
    if let Some(items) = app.try_state::<Items>() {
        let _ = items.pause.set_checked(paused);
    }
}
