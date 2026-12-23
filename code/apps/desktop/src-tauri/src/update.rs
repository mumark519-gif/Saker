//! Keeping Saker for desktop up to date, like Claude's desktop app.
//!
//! The pages (Saker and Saker Code) load from the web, so they're always current. The app around them
//! (tray, terminal, folders, Quick Entry) changes with a release. When releases are signed (the
//! updater's public key is set at build time), the app downloads a new version quietly in the background
//! and Saker Code shows "Relaunch to update"; one click installs it and reopens Saker. Builds without a
//! key, and the Microsoft Store version (which the Store updates), just say a new version is out.

use serde::Serialize;
use std::sync::Mutex;
use std::thread;
use std::time::Duration;
use tauri::{AppHandle, Emitter, Manager};

/// Installers have a public repository of their own; the main one is where releases up to 1.4 are.
const LATEST: [&str; 2] = [
    "https://api.github.com/repos/mumark519-gif/saker-releases/releases/latest",
    "https://api.github.com/repos/mumark519-gif/Saker/releases/latest",
];
const DOWNLOAD: &str = "https://saker.llc/download";
const STORE_UPDATES: &str = "ms-windows-store://downloadsandupdates";
const EVERY: Duration = Duration::from_secs(4 * 3600);

#[derive(Default, Clone, Serialize)]
pub struct UpdateInfo {
    pub current: String,
    pub latest: Option<String>,
    /// A newer version exists.
    pub available: bool,
    /// Downloaded and ready: "Relaunch to update" installs it.
    pub ready: bool,
    /// Downloading right now (0–100 when the size is known).
    pub progress: Option<u8>,
    /// The Microsoft Store version (the Store installs updates).
    pub store: bool,
}

#[derive(Default)]
pub struct Latest {
    info: Mutex<UpdateInfo>,
    pending: Mutex<Option<(tauri_plugin_updater::Update, Vec<u8>)>>,
}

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

/// The app was built with the updater's public key (signed releases).
pub fn signed_updates(config: &tauri::Config) -> bool {
    config
        .plugins
        .0
        .get("updater")
        .and_then(|u| u.get("pubkey"))
        .and_then(|k| k.as_str())
        .map(|k| !k.trim().is_empty())
        .unwrap_or(false)
}

fn set(app: &AppHandle, change: impl FnOnce(&mut UpdateInfo)) {
    if let Some(state) = app.try_state::<Latest>() {
        if let Ok(mut info) = state.info.lock() {
            change(&mut info);
            let _ = app.emit("saker://update", info.clone());
        }
    }
}

pub fn start(app: &AppHandle) {
    let current = app.package_info().version.to_string();
    app.manage(Latest {
        info: Mutex::new(UpdateInfo { current: current.clone(), store: store_package(), ..Default::default() }),
        pending: Mutex::new(None),
    });
    let background = !store_package() && signed_updates(&app.config());
    let app = app.clone();
    tauri::async_runtime::spawn(async move {
        // Let the window open first.
        tokio_sleep(Duration::from_secs(15)).await;
        loop {
            if background {
                check_and_download(&app).await;
            } else {
                notify_only(&app, &current).await;
            }
            tokio_sleep(EVERY).await;
        }
    });
}

async fn tokio_sleep(d: Duration) {
    let _ = tauri::async_runtime::spawn_blocking(move || thread::sleep(d)).await;
}

/// Signed releases: download quietly, then offer "Relaunch to update".
async fn check_and_download(app: &AppHandle) {
    use tauri_plugin_updater::UpdaterExt;
    if app.try_state::<Latest>().map(|s| s.pending.lock().map(|p| p.is_some()).unwrap_or(false)).unwrap_or(false) {
        return; // already downloaded and waiting
    }
    let Ok(updater) = app.updater() else { return };
    let Ok(Some(update)) = updater.check().await else { return };
    let version = update.version.clone();
    set(app, |i| { i.latest = Some(version.clone()); i.available = true; i.progress = Some(0); });
    let mut got: u64 = 0;
    let progress_app = app.clone();
    let bytes = update
        .download(
            move |chunk, total| {
                got += chunk as u64;
                if let Some(t) = total.filter(|t| *t > 0) {
                    let pct = ((got * 100) / t).min(100) as u8;
                    set(&progress_app, |i| i.progress = Some(pct));
                }
            },
            || {},
        )
        .await;
    match bytes {
        Ok(bytes) => {
            if let Some(state) = app.try_state::<Latest>() {
                if let Ok(mut p) = state.pending.lock() {
                    *p = Some((update, bytes));
                }
            }
            set(app, |i| { i.ready = true; i.progress = None; });
            crate::shell::notify(app, "Saker is ready to update", &format!("Version {version} is downloaded. Relaunch Saker to use it."));
        }
        Err(_) => set(app, |i| i.progress = None),
    }
}

/// Unsigned builds and the Microsoft Store version: say once per version that a new one is out.
async fn notify_only(app: &AppHandle, current: &str) {
    let current = current.to_string();
    let latest = tauri::async_runtime::spawn_blocking(fetch_latest).await.ok().flatten();
    let Some(latest) = latest else { return };
    let available = newer(&latest, &current);
    set(app, |i| { i.latest = Some(latest.clone()); i.available = available; });
    if !available {
        return;
    }
    let Some(marker) = app.path().app_config_dir().ok().map(|d| d.join(format!("update-told-{latest}.flag"))) else { return };
    if marker.exists() {
        return;
    }
    if let Some(dir) = marker.parent() {
        let _ = std::fs::create_dir_all(dir);
    }
    let _ = std::fs::write(&marker, b"1");
    crate::shell::notify(
        app,
        &format!("Saker {latest} is available"),
        if store_package() { "The Microsoft Store will install it. Open Saker Code to update now." } else { "Open Saker Code to download it." },
    );
}

fn fetch_latest() -> Option<String> {
    LATEST.iter().find_map(|url| fetch_from(url))
}

fn fetch_from(url: &str) -> Option<String> {
    let res = ureq::get(url)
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

#[tauri::command]
pub fn update_status(app: AppHandle) -> UpdateInfo {
    app.try_state::<Latest>().and_then(|s| s.info.lock().ok().map(|g| g.clone())).unwrap_or_default()
}

/// "Relaunch to update" (or, without a downloaded update, open where to get it).
#[tauri::command]
pub fn open_update(app: AppHandle) -> Result<(), String> {
    let pending = app.try_state::<Latest>().and_then(|s| s.pending.lock().ok().and_then(|mut p| p.take()));
    if let Some((update, bytes)) = pending {
        update.install(bytes).map_err(|e| e.to_string())?;
        // Windows runs the installer and closes Saker itself; elsewhere reopen now.
        app.restart();
    }
    use tauri_plugin_opener::OpenerExt;
    let _ = app.opener().open_url(if store_package() { STORE_UPDATES } else { DOWNLOAD }, None::<&str>);
    Ok(())
}

/// Checks right away (the "Check for updates…" tray item).
pub fn check_now(app: &AppHandle) {
    let app = app.clone();
    tauri::async_runtime::spawn(async move {
        if !store_package() && signed_updates(&app.config()) {
            check_and_download(&app).await;
            let ready = update_status(app.clone()).ready;
            if ready {
                // Asked for by hand and already downloaded: install it and reopen.
                if let Err(e) = open_update(app.clone()) {
                    crate::shell::notify(&app, "Couldn't install the update", &e);
                }
            } else {
                let info = update_status(app.clone());
                if !info.available {
                    crate::shell::notify(&app, "Saker is up to date", &format!("You have the newest version, {}.", info.current));
                }
            }
        } else {
            let current = app.package_info().version.to_string();
            let latest = tauri::async_runtime::spawn_blocking(fetch_latest).await.ok().flatten();
            match latest {
                Some(l) if newer(&l, &current) => {
                    set(&app, |i| { i.latest = Some(l.clone()); i.available = true; });
                    let _ = open_update(app.clone());
                }
                _ => crate::shell::notify(&app, "Saker is up to date", &format!("You have the newest version, {current}.")),
            }
        }
    });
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
