//! Small flags the shell remembers between runs (shell-state.json in the app data folder).

use serde::{Deserialize, Serialize};
use tauri::AppHandle;

#[derive(Debug, Default, Deserialize, Serialize, PartialEq)]
#[serde(default)]
pub struct ShellState {
    pub first_run_done: bool,
    pub close_hint_shown: bool,
}

fn path(app: &AppHandle) -> Option<std::path::PathBuf> {
    crate::sidecar::data_dir(app)
        .ok()
        .map(|dir| dir.join("shell-state.json"))
}

pub fn load(app: &AppHandle) -> ShellState {
    path(app)
        .and_then(|p| std::fs::read_to_string(p).ok())
        .and_then(|text| serde_json::from_str(&text).ok())
        .unwrap_or_default()
}

pub fn save(app: &AppHandle, state: &ShellState) {
    let Some(p) = path(app) else { return };
    if let Some(dir) = p.parent() {
        let _ = std::fs::create_dir_all(dir);
    }
    match serde_json::to_string_pretty(state) {
        Ok(text) => {
            if let Err(e) = std::fs::write(&p, text) {
                log::warn!("could not save {}: {e}", p.display());
            }
        }
        Err(e) => log::warn!("could not encode shell state: {e}"),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn missing_fields_default_to_false() {
        let state: ShellState = serde_json::from_str("{\"first_run_done\": true}").unwrap();
        assert_eq!(
            state,
            ShellState {
                first_run_done: true,
                close_hint_shown: false
            }
        );
    }
}
