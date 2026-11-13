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
    for entry in WalkDir::new(root).max_depth(6).into_iter().filter_map(|e| e.ok()) {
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
            entry_type: if path.is_dir() { "dir".into() } else { "file".into() },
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
fn write_workspace_file(path: String, content: String, state: State<WorkspaceRoot>) -> Result<(), String> {
    let guard = state.0.lock().map_err(|_| "lock")?;
    let root = guard.as_ref().ok_or("No workspace open")?;
    let full = {
        let candidate = root.join(&path);
        let parent = candidate.parent().ok_or("invalid path")?;
        fs::create_dir_all(parent).map_err(|e| e.to_string())?;
        // Resolve after create for new files
        let canon_root = root.canonicalize().map_err(|e| e.to_string())?;
        let cleaned = candidate.components().collect::<PathBuf>();
        if !cleaned.starts_with(root) && !cleaned.starts_with(&canon_root) {
            // compare via strip
            let rel = Path::new(&path);
            if rel.is_absolute() || path.contains("..") {
                return Err("Path escapes workspace root".into());
            }
        }
        if path.contains("..") {
            return Err("Path escapes workspace root".into());
        }
        root.join(path)
    };
    fs::write(full, content).map_err(|e| e.to_string())
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_fs::init())
        .plugin(tauri_plugin_notification::init())
        .manage(WorkspaceRoot::default())
        .invoke_handler(tauri::generate_handler![
            set_workspace_root,
            list_workspace,
            read_workspace_file,
            write_workspace_file
        ])
        .run(tauri::generate_context!())
        .expect("error while running Kernel AI desktop");
}
