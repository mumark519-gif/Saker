mod capture;
mod computer;
mod connect;
mod jobs;
mod update;
#[cfg(test)]
mod permissions_test;
mod pty;
mod shell;
mod tools;

use serde::Serialize;
use std::fs;
use std::path::{Path, PathBuf};
use std::sync::Mutex;
use tauri::State;
use walkdir::WalkDir;

#[derive(Default)]
struct WorkspaceRoot(Mutex<Option<PathBuf>>);

#[derive(Serialize)]
struct FileEntry {
    path: String,
    entry_type: String,
}

fn resolve_under_root(root: &Path, rel: &str) -> Result<PathBuf, String> {
    let candidate = root.join(rel);
    let canon_root = root.canonicalize().map_err(|e| e.to_string())?;
    let canon = candidate.canonicalize().map_err(|e| e.to_string())?;
    if !canon.starts_with(&canon_root) {
        return Err("Path escapes workspace root".into());
    }
    Ok(canon)
}

#[tauri::command]
fn set_workspace_root(path: String, state: State<WorkspaceRoot>) -> Result<String, String> {
    let p = PathBuf::from(&path);
    if !p.is_dir() {
        return Err("Not a directory".into());
    }
    let canon = p.canonicalize().map_err(|e| e.to_string())?;
    *state.0.lock().map_err(|_| "lock")? = Some(canon.clone());
    Ok(canon.to_string_lossy().into_owned())
}

#[tauri::command]
fn list_workspace(state: State<WorkspaceRoot>) -> Result<Vec<FileEntry>, String> {
    let guard = state.0.lock().map_err(|_| "lock")?;
    let root = guard.as_ref().ok_or("No workspace open")?;
    let mut out = Vec::new();
    for entry in WalkDir::new(root)
        .max_depth(6)
        .into_iter()
        .filter_map(|e| e.ok())
    {
        let path = entry.path();
        if path == root.as_path() {
            continue;
        }
        let rel = path.strip_prefix(root).unwrap_or(path);
        let rel_s = rel.to_string_lossy().replace('\\', "/");
        if rel_s.contains("node_modules") || rel_s.contains(".git/") {
            continue;
        }
        out.push(FileEntry {
            path: rel_s,
            entry_type: if path.is_dir() {
                "dir".into()
            } else {
                "file".into()
            },
        });
        if out.len() > 2000 {
            break;
        }
    }
    Ok(out)
}

#[tauri::command]
fn read_workspace_file(path: String, state: State<WorkspaceRoot>) -> Result<String, String> {
    let guard = state.0.lock().map_err(|_| "lock")?;
    let root = guard.as_ref().ok_or("No workspace open")?;
    let full = resolve_under_root(root, &path)?;
    fs::read_to_string(full).map_err(|e| e.to_string())
}

#[tauri::command]
fn write_workspace_file(
    path: String,
    content: String,
    state: State<WorkspaceRoot>,
) -> Result<(), String> {
    let guard = state.0.lock().map_err(|_| "lock")?;
    let root = guard.as_ref().ok_or("No workspace open")?;
    // The same check as linked folders: no "..", no absolute or drive paths, no links that lead out of the folder.
    let full = connect::safe(root, &path).map_err(|(_, why)| why)?;
    if let Some(parent) = full.parent() {
        fs::create_dir_all(parent).map_err(|e| e.to_string())?;
    }
    fs::write(full, content).map_err(|e| e.to_string())
}

/// Computer use (see computer.rs): the app's side, so the worker can show the stop bar, notify and save its key.
struct PcHost(tauri::AppHandle);

impl computer::Host for PcHost {
    fn show_bar(&self, text: &str) {
        shell::show_computer_bar(&self.0, text);
    }
    fn hide_bar(&self) {
        shell::hide_computer_bar(&self.0);
    }
    fn notify(&self, title: &str, body: &str) {
        shell::notify(&self.0, title, body);
    }
    fn data_dir(&self) -> std::path::PathBuf {
        use tauri::Manager;
        self.0.path().app_data_dir().unwrap_or_else(|_| std::env::temp_dir().join("saker"))
    }
    fn changed(&self, on: bool) {
        use tauri::Manager;
        if let Some(item) = self.0.try_state::<shell::ComputerMenuItem>() {
            let _ = item.0.set_checked(on);
        }
    }
}

struct Pc(std::sync::Arc<computer::Computer>);

/// Saker's computer use on this machine.
pub(crate) fn pc(app: &tauri::AppHandle) -> std::sync::Arc<computer::Computer> {
    use tauri::Manager;
    app.state::<Pc>().0.clone()
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let start_hidden = std::env::args().any(|a| a == "--hidden");
    let context = tauri::generate_context!();
    // Signed releases update in the background ("Relaunch to update"); see src/update.rs.
    let signed = update::signed_updates(context.config());
    let mut builder = tauri::Builder::default();
    if signed {
        builder = builder.plugin(tauri_plugin_updater::Builder::new().build());
    }
    builder
        .plugin(tauri_plugin_process::init())
        // One Saker at a time: opening it again (or a saker:// link) brings the window forward.
        .plugin(tauri_plugin_single_instance::init(|app, argv, _cwd| {
            // A link reaches on_open_url below by itself (the plugin's deep-link feature). Handling it here
            // too would run it twice, and a sign-in only works once.
            if !argv.iter().any(|a| a.starts_with("saker://")) {
                shell::show_main(app);
            }
        }))
        .plugin(tauri_plugin_deep_link::init())
        .plugin(
            tauri_plugin_window_state::Builder::default()
                .with_denylist(&["quick", "pcbar"])
                .build(),
        )
        .plugin(tauri_plugin_autostart::init(
            tauri_plugin_autostart::MacosLauncher::LaunchAgent,
            Some(vec!["--hidden"]),
        ))
        .plugin(tauri_plugin_global_shortcut::Builder::new().build())
        .plugin(tauri_plugin_opener::init())
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_fs::init())
        .plugin(tauri_plugin_notification::init())
        .manage(WorkspaceRoot::default())
        .manage(pty::PtyRegistry::default())
        .manage(connect::Folders::default())
        .manage(tools::Tools::default())
        .manage(tools::Watches::default())
        .setup(move |app| {
            let handle = app.handle().clone();
            {
                use tauri::Manager;
                let pc = computer::Computer::new(std::sync::Arc::new(PcHost(handle.clone())));
                handle.manage(Pc(pc.clone()));
                if pc.is_linked() {
                    pc.start();
                }
            }
            shell::build_main_window(&handle, start_hidden)?;
            shell::build_computer_bar(&handle)?;
            shell::build_quick_window(&handle)?;
            shell::build_tray(&handle)?;
            // Folders linked before keep working for chat and agents, and the app checks for a newer version.
            connect::resume_all(&handle);
            update::start(&handle);

            {
                use tauri_plugin_global_shortcut::{GlobalShortcutExt, ShortcutState};
                let quick_app = handle.clone();
                // If another app already uses the shortcut, Saker still runs; Quick Entry stays in the tray menu.
                let _ = handle.global_shortcut().on_shortcut(
                    shell::QUICK_SHORTCUT,
                    move |_app, _shortcut, event| {
                        if event.state() == ShortcutState::Pressed {
                            shell::toggle_quick(&quick_app);
                        }
                    },
                );
                // Stop computer use at once, from any app.
                let stop_app = handle.clone();
                let _ = handle.global_shortcut().on_shortcut(
                    "CommandOrControl+Alt+Escape",
                    move |_app, _shortcut, event| {
                        if event.state() == ShortcutState::Pressed {
                            pc(&stop_app).stop();
                        }
                    },
                );
            }

            {
                use tauri_plugin_deep_link::DeepLinkExt;
                #[cfg(any(windows, target_os = "linux"))]
                let _ = handle.deep_link().register_all();
                let link_app = handle.clone();
                handle.deep_link().on_open_url(move |event| {
                    for url in event.urls() {
                        shell::handle_link(&link_app, url.as_str());
                    }
                });
                if let Ok(Some(urls)) = handle.deep_link().get_current() {
                    for url in urls {
                        shell::handle_link(&handle, url.as_str());
                    }
                }
            }
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            set_workspace_root,
            list_workspace,
            read_workspace_file,
            write_workspace_file,
            pty::pty_open,
            pty::pty_write,
            pty::pty_resize,
            pty::pty_close,
            connect::connect_folder,
            connect::connected_folders,
            connect::disconnect_folder,
            tools::tool_find,
            tools::tool_start,
            tools::tool_send,
            tools::tool_stop,
            tools::tool_stop_all,
            tools::watch_folder,
            tools::unwatch_folder,
            update::update_status,
            update::open_update,
            shell::quick_submit,
            shell::quick_hide,
            shell::quick_screenshot,
            shell::pc_stop
        ])
        .build(context)
        .expect("error while starting Saker")
        .run(|app, event| {
            // macOS: clicking the Dock icon brings the window back.
            #[cfg(target_os = "macos")]
            if let tauri::RunEvent::Reopen { .. } = event {
                shell::show_main(app);
            }
            // Quitting stops the dev servers and watchers Saker started, so none keeps holding a port.
            if let tauri::RunEvent::Exit = event {
                jobs::stop_all(None);
            }
            let _ = (app, event);
        });
}
