//! Tells people when a newer Saker for desktop is out.
//!
//! The pages (Saker and Saker Code) load from the web, so they're always current. The app around them
//! (tray, terminal, folders, Quick Entry) only changes with a new release, so the app checks the
//! latest GitHub release at start and every 6 hours. When there's a newer one it asks once per
//! version: download it (or, in the Microsoft Store version, open the Store's updates page).

use serde::Serialize;
use std::sync::Mutex;
use std::thread;
use std::time::Duration;
use tauri::{AppHandle, Manager};

const LATEST: &str = "https://api.github.com/repos/mumark519-gif/Saker/releases/latest";
const DOWNLOAD: &str = "https://saker.llc/download";
const STORE_UPDATES: &str = "ms-windows-store://downloadsandupdates";

#[derive(Default, Clone, Serialize)]
pub struct UpdateInfo {
    pub current: String,
    pub latest: Option<String>,
    pub available: bool,
    pub store: bool,
}

#[derive(Default)]
pub struct Latest(Mutex<UpdateInfo>);

fn parse(v: &str) -> Vec<u64> {
    v.trim().trim_start_matches('v').split(['.', '-', '+']).take(3).map(|p| p.parse().unwrap_or(0)).collect()
}

/// True when `latest` is a newer version than `current` (1.10.0 > 1.9.3).
pub fn newer(latest: &str, current: &str) -> bool {
    let (a, b) = (parse(latest), parse(current));
    for i in 0..3 {
        let (x, y) = (a.get(i).copied().unwrap_or(0), b.get(i).copied().unwrap_or(0));
        if x != y {
            return x > y;
        }
    }
    false
}

fn store_package() -> bool {
    std::env::current_exe()
        .map(|p| p.to_string_lossy().to_ascii_lowercase().contains("\\windowsapps\\"))
        .unwrap_or(false)
}

fn fetch_latest() -> Option<String> {
    let res = ureq::get(LATEST)
        .set("User-Agent", "Saker-desktop")
        .set("Accept", "application/vnd.github+json")
        .timeout(Duration::from_secs(20))
        .call()
        .ok()?;
    let body: serde_json::Value = res.into_json().ok()?;
    if body.get("draft").and_then(|v| v.as_bool()) == Some(true) || body.get("prerelease").and_then(|v| v.as_bool()) == Some(true) {
        return None;
    }
    body.get("tag_name").and_then(|v| v.as_str()).map(|s| s.trim_start_matches('v').to_string())
}

fn asked_marker(app: &AppHandle, version: &str) -> Option<std::path::PathBuf> {
    app.path().app_config_dir().ok().map(|d| d.join(format!("update-asked-{version}.flag")))
}

pub fn start(app: &AppHandle) {
    let current = app.package_info().version.to_string();
    app.manage(Latest(Mutex::new(UpdateInfo { current: current.clone(), store: store_package(), ..Default::default() })));
    let app = app.clone();
    thread::spawn(move || {
        // Let the window open first.
        thread::sleep(Duration::from_secs(20));
        loop {
            if let Some(latest) = fetch_latest() {
                let available = newer(&latest, &current);
                if let Some(state) = app.try_state::<Latest>() {
                    if let Ok(mut info) = state.0.lock() {
                        info.latest = Some(latest.clone());
                        info.available = available;
                    }
                }
                if available {
                    ask(&app, &latest);
                }
            }
            thread::sleep(Duration::from_secs(6 * 3600));
        }
    });
}

fn ask(app: &AppHandle, latest: &str) {
    let Some(marker) = asked_marker(app, latest) else { return };
    if marker.exists() {
        return;
    }
    if let Some(dir) = marker.parent() {
        let _ = std::fs::create_dir_all(dir);
    }
    let _ = std::fs::write(&marker, b"1");
    use tauri_plugin_dialog::{DialogExt, MessageDialogButtons, MessageDialogKind};
    let store = store_package();
    let app2 = app.clone();
    app.dialog()
        .message(if store {
            format!("Saker {latest} is out. The Microsoft Store installs it for you; open the Store's updates to get it now.")
        } else {
            format!("Saker {latest} is out, with fixes and new features. Download it and run the installer to update; your sign-in and folders stay as they are.")
        })
        .title("A new version of Saker")
        .kind(MessageDialogKind::Info)
        .buttons(MessageDialogButtons::OkCancelCustom(
            if store { "Open updates".into() } else { "Download".into() },
            "Later".into(),
        ))
        .show(move |yes| {
            if yes {
                open(&app2, store);
            }
        });
}

fn open(app: &AppHandle, store: bool) {
    use tauri_plugin_opener::OpenerExt;
    let _ = app.opener().open_url(if store { STORE_UPDATES } else { DOWNLOAD }, None::<&str>);
}

/// For Saker Code's "Update available" note.
#[tauri::command]
pub fn update_status(app: AppHandle) -> UpdateInfo {
    app.try_state::<Latest>().and_then(|s| s.0.lock().ok().map(|g| g.clone())).unwrap_or_default()
}

#[tauri::command]
pub fn open_update(app: AppHandle) {
    open(&app, store_package());
}

#[cfg(test)]
mod tests {
    use super::newer;

    #[test]
    fn compares_versions() {
        assert!(newer("1.3.0", "1.2.0"));
        assert!(newer("v1.10.0", "1.9.3"));
        assert!(newer("2.0.0", "1.99.99"));
        assert!(!newer("1.2.0", "1.2.0"));
        assert!(!newer("1.1.9", "1.2.0"));
    }
}
