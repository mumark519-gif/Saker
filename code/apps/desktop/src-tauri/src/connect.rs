//! Folders on this computer, built into the app (no separate Saker Connect script).
//!
//! Opening a folder in Saker Code links it to the person's account as a project, the same way
//! `saker-connect.mjs` does: the app holds a WebSocket to `/api/bridge/ws` and answers the
//! server's requests (list, read, write, search, run a command) inside that folder and nowhere else.
//! So the IDE, chat and agents all work on the real files, like Cursor and Claude Code.
//! Linked folders reconnect when the app starts, and stay linked while it runs in the tray.

use base64::Engine;
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::collections::HashMap;
use std::fs;
use std::io::Read;
use std::net::TcpStream;
use std::path::{Component, Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::mpsc;
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::{Duration, Instant};
use tauri::{AppHandle, Manager, State};
use tungstenite::stream::MaybeTlsStream;
use tungstenite::{Message, WebSocket};

/// 2: background jobs (`job_*`, src/jobs.rs).
const VERSION: u32 = 2;
const SKIP_DIRS: &[&str] = &[".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", ".next", ".turbo", ".cache", "target"];
const MAX_READ: u64 = 2_000_000;
const MAX_RAW: u64 = 10_000_000;
const MAX_OUT: usize = 200_000;
pub const MAX_TREE: usize = 20_000;

#[derive(Clone, Serialize)]
pub struct Linked {
    pub path: String,
    pub project_id: Option<String>,
    pub name: String,
    pub online: bool,
}

struct Link {
    stop: Arc<AtomicBool>,
    online: Arc<AtomicBool>,
    project_id: Arc<Mutex<Option<String>>>,
    name: String,
}

#[derive(Default)]
pub struct Folders(Mutex<HashMap<String, Link>>);

#[derive(Serialize, Deserialize, Default, Clone)]
struct Saved {
    server: String,
    token: String,
}

// ------------------------------------------------------------------ saved links
fn store_path(app: &AppHandle) -> Option<PathBuf> {
    app.path().app_config_dir().ok().map(|d| d.join("folders.json"))
}

fn load_store(app: &AppHandle) -> HashMap<String, Saved> {
    store_path(app)
        .and_then(|p| fs::read_to_string(p).ok())
        .and_then(|s| serde_json::from_str(&s).ok())
        .unwrap_or_default()
}

fn save_store(app: &AppHandle, store: &HashMap<String, Saved>) {
    if let Some(p) = store_path(app) {
        if let Some(dir) = p.parent() {
            let _ = fs::create_dir_all(dir);
        }
        let _ = fs::write(p, serde_json::to_vec_pretty(store).unwrap_or_default());
    }
}

/// Only Saker's own servers (and a local one while developing).
fn allowed_server(server: &str) -> bool {
    let Ok(url) = tauri::Url::parse(server) else { return false };
    let host = url.host_str().unwrap_or("");
    match url.scheme() {
        "https" => host == "saker.llc" || host.ends_with(".saker.llc"),
        "http" => host == "127.0.0.1" || host == "localhost",
        _ => false,
    }
}

fn folder_name(root: &Path) -> String {
    root.file_name().map(|n| n.to_string_lossy().into_owned()).unwrap_or_else(|| "My folder".into())
}

// ------------------------------------------------------------------ commands
/// Link a folder (or reconnect it) and return its project. `code` comes from POST /api/bridge/pair.
#[tauri::command]
pub async fn connect_folder(app: AppHandle, server: String, path: String, code: Option<String>) -> Result<Linked, String> {
    if !allowed_server(&server) {
        return Err("That isn't a Saker address.".into());
    }
    let root = fs::canonicalize(&path).map_err(|_| format!("Can't open the folder {path}"))?;
    if !root.is_dir() {
        return Err("That isn't a folder.".into());
    }
    let home = dirs_home();
    if root.parent().is_none() || home.as_deref() == Some(root.as_path()) {
        return Err("Pick a project folder, not your whole drive or home folder.".into());
    }
    let key = root.to_string_lossy().into_owned();
    // Already linked and online: nothing to do.
    {
        let state = app.state::<Folders>();
        let map = state.0.lock().map_err(|_| "busy")?;
        if let Some(l) = map.get(&key) {
            if l.online.load(Ordering::SeqCst) {
                if let Some(id) = l.project_id.lock().ok().and_then(|g| g.clone()) {
                    return Ok(Linked { path: key, project_id: Some(id), name: l.name.clone(), online: true });
                }
            }
        }
    }
    let saved = load_store(&app).get(&key).cloned().filter(|s| s.server == server);
    if saved.is_none() && code.as_deref().unwrap_or("").is_empty() {
        return Err("This folder needs a link code.".into());
    }
    let (tx, rx) = mpsc::channel::<Result<(String, String), String>>();
    start(&app, server, root.clone(), saved.map(|s| s.token), code, Some(tx));
    let first = tauri::async_runtime::spawn_blocking(move || rx.recv_timeout(Duration::from_secs(25)))
        .await
        .map_err(|e| e.to_string())?;
    match first {
        Ok(Ok((id, name))) => Ok(Linked { path: key, project_id: Some(id), name, online: true }),
        Ok(Err(e)) => {
            stop(&app, &key);
            Err(e)
        }
        Err(_) => Err("Saker didn't answer. Check your internet connection and try again.".into()),
    }
}

#[tauri::command]
pub fn connected_folders(state: State<'_, Folders>) -> Vec<Linked> {
    let map = match state.0.lock() {
        Ok(m) => m,
        Err(_) => return Vec::new(),
    };
    map.iter()
        .map(|(path, l)| Linked {
            path: path.clone(),
            project_id: l.project_id.lock().ok().and_then(|g| g.clone()),
            name: l.name.clone(),
            online: l.online.load(Ordering::SeqCst),
        })
        .collect()
}

#[tauri::command]
pub fn disconnect_folder(app: AppHandle, path: String) {
    stop(&app, &path);
    // Unlinking stops the dev servers and watchers Saker started there.
    crate::jobs::stop_all(Some(Path::new(&path)));
    let mut store = load_store(&app);
    if store.remove(&path).is_some() {
        save_store(&app, &store);
    }
}

/// Reconnect every folder linked before (called when the app starts).
pub fn resume_all(app: &AppHandle) {
    for (path, saved) in load_store(app) {
        let root = PathBuf::from(&path);
        if root.is_dir() && allowed_server(&saved.server) && !saved.token.is_empty() {
            start(app, saved.server, root, Some(saved.token), None, None);
        }
    }
}

fn stop(app: &AppHandle, key: &str) {
    let state = app.state::<Folders>();
    let mut map = match state.0.lock() {
        Ok(m) => m,
        Err(_) => return,
    };
    if let Some(l) = map.remove(key) {
        l.stop.store(true, Ordering::SeqCst);
    }
}

fn dirs_home() -> Option<PathBuf> {
    std::env::var_os(if cfg!(windows) { "USERPROFILE" } else { "HOME" })
        .map(PathBuf::from)
        .and_then(|p| fs::canonicalize(p).ok())
}

// ------------------------------------------------------------------ connection
type Ready = mpsc::Sender<Result<(String, String), String>>;

fn start(app: &AppHandle, server: String, root: PathBuf, token: Option<String>, code: Option<String>, ready: Option<Ready>) {
    let key = root.to_string_lossy().into_owned();
    stop(app, &key);
    let link = Link {
        stop: Arc::new(AtomicBool::new(false)),
        online: Arc::new(AtomicBool::new(false)),
        project_id: Arc::new(Mutex::new(None)),
        name: folder_name(&root),
    };
    let (stop_flag, online, project) = (link.stop.clone(), link.online.clone(), link.project_id.clone());
    if let Ok(mut map) = app.state::<Folders>().0.lock() {
        map.insert(key.clone(), link);
    }
    let app = app.clone();
    thread::spawn(move || {
        let mut token = token;
        let mut code = code;
        let mut ready = ready;
        let mut wait = 0usize;
        while !stop_flag.load(Ordering::SeqCst) {
            let (t0, c0) = (token.clone(), code.clone());
            let outcome = session(&server, &root, t0.as_deref(), c0.as_deref(), &stop_flag, &online, |id, name, new_token| {
                if let Ok(mut g) = project.lock() {
                    *g = Some(id.to_string());
                }
                if let Some(t) = new_token {
                    token = Some(t.to_string());
                    let mut store = load_store(&app);
                    store.insert(key.clone(), Saved { server: server.clone(), token: t.to_string() });
                    save_store(&app, &store);
                }
                code = None;
                if let Some(r) = ready.take() {
                    let _ = r.send(Ok((id.to_string(), name.to_string())));
                }
                wait = 0;
            });
            online.store(false, Ordering::SeqCst);
            if let Err(Fatal(msg)) = outcome {
                // The server refused this link (expired code, deleted project): forget it.
                if let Some(r) = ready.take() {
                    let _ = r.send(Err(msg));
                }
                let mut store = load_store(&app);
                if store.remove(&key).is_some() {
                    save_store(&app, &store);
                }
                break;
            }
            if let Some(r) = ready.take() {
                let _ = r.send(Err("Couldn't reach Saker. Check your internet connection and try again.".into()));
                break;
            }
            let secs = [1u64, 2, 5, 10, 30][wait.min(4)];
            wait += 1;
            let until = Instant::now() + Duration::from_secs(secs);
            while Instant::now() < until && !stop_flag.load(Ordering::SeqCst) {
                thread::sleep(Duration::from_millis(200));
            }
        }
    });
}

struct Fatal(String);

fn set_timeout(ws: &WebSocket<MaybeTlsStream<TcpStream>>, d: Duration) {
    let tcp: Option<&TcpStream> = match ws.get_ref() {
        MaybeTlsStream::Plain(s) => Some(s),
        MaybeTlsStream::Rustls(s) => Some(s.get_ref()),
        _ => None,
    };
    if let Some(t) = tcp {
        let _ = t.set_read_timeout(Some(d));
    }
}

/// One connection, until it drops. Err(Fatal) when the server says this link can't work.
fn session(
    server: &str,
    root: &Path,
    token: Option<&str>,
    code: Option<&str>,
    stop_flag: &AtomicBool,
    online: &AtomicBool,
    mut on_welcome: impl FnMut(&str, &str, Option<&str>),
) -> Result<(), Fatal> {
    let url = format!("{}/api/bridge/ws", server.trim_end_matches('/').replacen("http", "ws", 1));
    let Ok((mut ws, _)) = tungstenite::connect(url.as_str()) else { return Ok(()) };
    let hello = json!({
        "type": "hello", "version": VERSION,
        "token": token, "code": if token.is_some() { None } else { code },
        "folder": folder_name(root), "path": root.to_string_lossy(),
        "os": format!("{} {}", std::env::consts::OS, std::env::consts::ARCH),
        "client": "desktop",
    });
    if ws.send(Message::text(hello.to_string())).is_err() {
        return Ok(());
    }
    set_timeout(&ws, Duration::from_millis(150));
    let (out_tx, out_rx) = mpsc::channel::<String>();
    let mut last_ping = Instant::now();
    loop {
        if stop_flag.load(Ordering::SeqCst) {
            let _ = ws.close(None);
            return Ok(());
        }
        while let Ok(text) = out_rx.try_recv() {
            if ws.send(Message::text(text)).is_err() {
                return Ok(());
            }
        }
        if last_ping.elapsed() > Duration::from_secs(20) {
            last_ping = Instant::now();
            if ws.send(Message::text(r#"{"type":"ping"}"#)).is_err() {
                return Ok(());
            }
        }
        let msg = match ws.read() {
            Ok(m) => m,
            Err(tungstenite::Error::Io(e)) if matches!(e.kind(), std::io::ErrorKind::WouldBlock | std::io::ErrorKind::TimedOut) => continue,
            Err(_) => return Ok(()),
        };
        let Message::Text(text) = msg else { continue };
        let Ok(v) = serde_json::from_str::<Value>(text.as_str()) else { continue };
        match v.get("type").and_then(Value::as_str) {
            Some("welcome") => {
                online.store(true, Ordering::SeqCst);
                let id = v.get("project_id").and_then(Value::as_str).unwrap_or("");
                let name = v.get("name").and_then(Value::as_str).unwrap_or("");
                on_welcome(id, name, v.get("token").and_then(Value::as_str));
            }
            Some("error") => {
                return Err(Fatal(v.get("message").and_then(Value::as_str).unwrap_or("Saker refused the link.").to_string()));
            }
            Some("req") => {
                let tx = out_tx.clone();
                let root = root.to_path_buf();
                thread::spawn(move || {
                    let id = v.get("id").cloned().unwrap_or(Value::Null);
                    let op = v.get("op").and_then(Value::as_str).unwrap_or("").to_string();
                    let args = v.get("args").cloned().unwrap_or(Value::Null);
                    let res = match handle(&root, &op, &args) {
                        Ok(result) => json!({"type": "res", "id": id, "ok": true, "result": result}),
                        Err((status, error)) => json!({"type": "res", "id": id, "ok": false, "error": error, "status": status}),
                    };
                    let _ = tx.send(res.to_string());
                });
            }
            _ => {}
        }
    }
}

// ------------------------------------------------------------------ operations
type OpResult = Result<Value, (u16, String)>;

fn bad(msg: &str) -> (u16, String) {
    (400, msg.to_string())
}

/// A path inside the folder, never outside it (no "..", no absolute paths, no links that lead out).
pub(crate) fn safe(root: &Path, rel: &str) -> Result<PathBuf, (u16, String)> {
    let p = Path::new(rel);
    if rel.is_empty() || p.is_absolute() || p.components().any(|c| !matches!(c, Component::Normal(_) | Component::CurDir)) {
        return Err(bad("Path outside the folder"));
    }
    let full = root.join(p);
    let mut probe = full.clone();
    loop {
        if let Ok(real) = fs::canonicalize(&probe) {
            if !real.starts_with(root) {
                return Err(bad("Path outside the folder"));
            }
            break;
        }
        match probe.parent() {
            Some(parent) if parent.starts_with(root) && parent != probe => probe = parent.to_path_buf(),
            _ => break,
        }
    }
    Ok(full)
}

pub fn rel(root: &Path, full: &Path) -> String {
    full.strip_prefix(root).unwrap_or(full).to_string_lossy().replace('\\', "/")
}

pub fn walk(root: &Path, mut each: impl FnMut(&Path, bool) -> bool) {
    let mut it = walkdir::WalkDir::new(root).sort_by_file_name().min_depth(1).into_iter();
    while let Some(entry) = it.next() {
        let Ok(e) = entry else { continue };
        let is_dir = e.file_type().is_dir();
        if is_dir && SKIP_DIRS.contains(&e.file_name().to_string_lossy().as_ref()) {
            it.skip_current_dir();
            continue;
        }
        if !is_dir && !e.file_type().is_file() {
            continue;
        }
        if !each(e.path(), is_dir) {
            break;
        }
    }
}

fn arg<'a>(args: &'a Value, name: &str) -> &'a str {
    args.get(name).and_then(Value::as_str).unwrap_or("")
}

fn handle(root: &Path, op: &str, args: &Value) -> OpResult {
    let io = |e: std::io::Error| (400u16, format!("That didn't work on this computer: {e}"));
    match op {
        "tree" => {
            let mut out = Vec::new();
            walk(root, |p, dir| {
                out.push(json!({"path": rel(root, p), "type": if dir { "dir" } else { "file" }}));
                out.len() < MAX_TREE
            });
            Ok(Value::Array(out))
        }
        "read" => {
            let full = safe(root, arg(args, "path"))?;
            let meta = fs::metadata(&full).map_err(|_| (404, "File not found".to_string()))?;
            if !meta.is_file() {
                return Err((404, "File not found".into()));
            }
            if meta.len() > MAX_READ {
                return Err((413, "File too large".into()));
            }
            let bytes = fs::read(&full).map_err(io)?;
            Ok(Value::String(String::from_utf8_lossy(&bytes).into_owned()))
        }
        "read_b64" => {
            let full = safe(root, arg(args, "path"))?;
            let meta = fs::metadata(&full).map_err(|_| (404, "File not found".to_string()))?;
            if !meta.is_file() {
                return Err((404, "File not found".into()));
            }
            if meta.len() > MAX_RAW {
                return Err((413, "File too large".into()));
            }
            Ok(Value::String(base64::engine::general_purpose::STANDARD.encode(fs::read(&full).map_err(io)?)))
        }
        "write" => {
            let full = safe(root, arg(args, "path"))?;
            if let Some(parent) = full.parent() {
                fs::create_dir_all(parent).map_err(io)?;
            }
            fs::write(&full, arg(args, "content")).map_err(io)?;
            Ok(Value::Bool(true))
        }
        "write_b64" => {
            let full = safe(root, arg(args, "path"))?;
            let data = base64::engine::general_purpose::STANDARD.decode(arg(args, "data")).map_err(|_| bad("The file didn't arrive whole."))?;
            if let Some(parent) = full.parent() {
                fs::create_dir_all(parent).map_err(io)?;
            }
            fs::write(&full, data).map_err(io)?;
            Ok(Value::Bool(true))
        }
        "delete" => {
            let full = safe(root, arg(args, "path"))?;
            let meta = fs::metadata(&full).map_err(|_| (404, "Path not found".to_string()))?;
            if meta.is_dir() {
                fs::remove_dir_all(&full).map_err(io)?;
            } else {
                fs::remove_file(&full).map_err(io)?;
            }
            Ok(Value::Bool(true))
        }
        "mkdir" => {
            fs::create_dir_all(safe(root, arg(args, "path"))?).map_err(io)?;
            Ok(Value::Bool(true))
        }
        "rename" => {
            let a = safe(root, arg(args, "from"))?;
            let b = safe(root, arg(args, "to"))?;
            if b.exists() {
                return Err((409, "Destination already exists".into()));
            }
            if let Some(parent) = b.parent() {
                fs::create_dir_all(parent).map_err(io)?;
            }
            fs::rename(a, b).map_err(io)?;
            Ok(Value::Bool(true))
        }
        "search" if args.get("all").and_then(Value::as_bool).unwrap_or(false) => find_all(root, args),
        "search" => {
            let q = arg(args, "query").to_lowercase();
            let limit = args.get("limit").and_then(Value::as_u64).unwrap_or(50).min(500) as usize;
            let mut hits = Vec::new();
            if q.is_empty() {
                return Ok(Value::Array(hits));
            }
            walk(root, |p, dir| {
                if dir {
                    return true;
                }
                if fs::metadata(p).map(|m| m.len() > 1_000_000).unwrap_or(true) {
                    return true;
                }
                let text = fs::read(p).map(|b| String::from_utf8_lossy(&b).into_owned()).unwrap_or_default();
                let name = p.file_name().map(|n| n.to_string_lossy().to_lowercase()).unwrap_or_default();
                let line = text.lines().position(|l| l.to_lowercase().contains(&q));
                if line.is_none() && !name.contains(&q) {
                    return true;
                }
                let snippet = line.and_then(|i| text.lines().nth(i)).map(|l| l.trim().chars().take(240).collect::<String>()).unwrap_or_default();
                hits.push(json!({"path": rel(root, p), "line": line.map(|i| i + 1).unwrap_or(0), "snippet": snippet}));
                hits.len() < limit
            });
            Ok(Value::Array(hits))
        }
        "exec" => Ok(exec(root, arg(args, "command"), args.get("timeout").and_then(Value::as_u64).unwrap_or(240).min(600))),
        "job_start" => crate::jobs::start(root, arg(args, "command")),
        "job_check" => crate::jobs::check(
            root,
            arg(args, "job_id"),
            args.get("since").and_then(Value::as_u64).unwrap_or(0),
            args.get("wait").and_then(Value::as_f64).unwrap_or(0.0),
        ),
        "job_stop" => crate::jobs::stop(root, arg(args, "job_id")),
        "job_list" => crate::jobs::list(root),
        op if op.starts_with("term_") => Err((400, "Use the terminal in Saker's editor on this computer.".into())),
        _ => Err(bad("Unknown request")),
    }
}

/// Every match in the folder, for the editor's search: case, whole word, regular expressions.
fn find_all(root: &Path, args: &Value) -> OpResult {
    let on = |name: &str| args.get(name).and_then(Value::as_bool).unwrap_or(false);
    let query = arg(args, "query");
    let limit = args.get("limit").and_then(Value::as_u64).unwrap_or(2000).min(5000) as usize;
    let mut body = if on("regex") { query.to_string() } else { regex::escape(query) };
    if on("word") {
        body = format!(r"\b(?:{body})\b");
    }
    let pat = regex::RegexBuilder::new(&body)
        .case_insensitive(!on("case"))
        .size_limit(5_000_000)
        .build()
        .map_err(|_| bad("That isn't a valid regular expression."))?;
    let mut hits = Vec::new();
    if query.is_empty() {
        return Ok(Value::Array(hits));
    }
    walk(root, |p, dir| {
        if dir || fs::metadata(p).map(|m| m.len() > 1_000_000).unwrap_or(true) {
            return true;
        }
        let Ok(bytes) = fs::read(p) else { return true };
        if bytes[..bytes.len().min(4096)].contains(&0) {
            return true; // not text
        }
        let text = String::from_utf8_lossy(&bytes);
        for (n, line) in text.lines().enumerate() {
            if line.len() > 20_000 {
                continue;
            }
            for m in pat.find_iter(line) {
                if m.is_empty() {
                    continue;
                }
                // Columns count the way the editor does: UTF-16 units.
                let units = |s: &str| s.encode_utf16().count();
                let before = &line[..m.start()];
                let lead: String = before.chars().rev().take(60).collect::<Vec<_>>().into_iter().rev().collect();
                let rest: String = line[m.start()..].chars().take(240).collect();
                hits.push(json!({"path": rel(root, p), "line": n + 1, "col": units(before) + 1, "length": units(m.as_str()),
                    "snippet": format!("{lead}{rest}"), "at": units(&lead)}));
                if hits.len() >= limit {
                    return false;
                }
            }
        }
        true
    });
    Ok(Value::Array(hits))
}

fn exec(root: &Path, command: &str, timeout: u64) -> Value {
    let started = Instant::now();
    let mut cmd = if cfg!(windows) {
        let mut c = Command::new("powershell.exe");
        c.args(["-NoLogo", "-NoProfile", "-NonInteractive", "-Command", command]);
        c
    } else {
        let shell = std::env::var("SHELL").unwrap_or_else(|_| "/bin/sh".into());
        let mut c = Command::new(shell);
        c.args(["-lc", command]);
        c
    };
    cmd.current_dir(root).stdin(Stdio::null()).stdout(Stdio::piped()).stderr(Stdio::piped());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x0800_0000); // no console window
    }
    let mut child = match cmd.spawn() {
        Ok(c) => c,
        Err(e) => return json!({"exit_code": 127, "stdout": "", "stderr": e.to_string()}),
    };
    let read_all = |mut r: Box<dyn Read + Send>| {
        thread::spawn(move || {
            let mut buf = Vec::new();
            let mut chunk = [0u8; 8192];
            while let Ok(n) = r.read(&mut chunk) {
                if n == 0 {
                    break;
                }
                if buf.len() < MAX_OUT {
                    buf.extend_from_slice(&chunk[..n]);
                }
            }
            String::from_utf8_lossy(&buf[..buf.len().min(MAX_OUT)]).into_owned()
        })
    };
    let out = read_all(Box::new(child.stdout.take().expect("piped")));
    let err = read_all(Box::new(child.stderr.take().expect("piped")));
    let mut killed = false;
    let code = loop {
        match child.try_wait() {
            Ok(Some(status)) => break status.code().unwrap_or(-1),
            Ok(None) if started.elapsed() > Duration::from_secs(timeout) => {
                let _ = child.kill();
                let _ = child.wait();
                killed = true;
                break 124;
            }
            Ok(None) => thread::sleep(Duration::from_millis(50)),
            Err(_) => break -1,
        }
    };
    let stdout = out.join().unwrap_or_default();
    let mut stderr = err.join().unwrap_or_default();
    if killed {
        stderr = format!("Stopped: took too long.\n{stderr}");
    }
    json!({"exit_code": code, "stdout": stdout, "stderr": stderr})
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn paths_stay_inside_the_folder() {
        let dir = std::env::temp_dir().join(format!("saker-connect-test-{}", std::process::id()));
        fs::create_dir_all(dir.join("src")).unwrap();
        let root = fs::canonicalize(&dir).unwrap();
        assert!(safe(&root, "src/a.ts").is_ok());
        assert!(safe(&root, "../x").is_err());
        assert!(safe(&root, "/etc/passwd").is_err());
        assert!(safe(&root, "").is_err());
        assert!(handle(&root, "write", &json!({"path": "src/a.ts", "content": "hi"})).is_ok());
        assert_eq!(handle(&root, "read", &json!({"path": "src/a.ts"})).unwrap(), json!("hi"));
        let tree = handle(&root, "tree", &json!({})).unwrap();
        assert!(tree.as_array().unwrap().iter().any(|e| e["path"] == "src/a.ts"));
        let hits = handle(&root, "search", &json!({"query": "HI"})).unwrap();
        assert_eq!(hits[0]["path"], "src/a.ts");
        handle(&root, "write", &json!({"path": "src/c.ts", "content": "User user\nsuperuser é user\n"})).unwrap();
        let find = |extra: Value| {
            let mut a = json!({"query": "user", "all": true});
            a.as_object_mut().unwrap().extend(extra.as_object().unwrap().clone());
            handle(&root, "search", &a).unwrap().as_array().unwrap().clone()
        };
        assert_eq!(find(json!({})).len(), 4);
        assert_eq!(find(json!({"case": true, "word": true})).len(), 2);
        let last = find(json!({"word": true})).pop().unwrap();
        assert_eq!((last["line"].as_u64(), last["col"].as_u64(), last["at"].as_u64()), (Some(2), Some(13), Some(12)));
        assert!(handle(&root, "search", &json!({"query": "(", "regex": true, "all": true})).is_err());
        assert_eq!(handle(&root, "read_b64", &json!({"path": "src/a.ts"})).unwrap(), json!("aGk="));
        assert!(handle(&root, "rename", &json!({"from": "src/a.ts", "to": "b.ts"})).is_ok());
        let run = handle(&root, "exec", &json!({"command": "echo saker"})).unwrap();
        assert_eq!(run["exit_code"], 0);
        assert!(run["stdout"].as_str().unwrap().contains("saker"));
        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn only_saker_servers() {
        assert!(allowed_server("https://code.saker.llc"));
        assert!(allowed_server("http://127.0.0.1:8000"));
        assert!(!allowed_server("https://evil.example"));
        assert!(!allowed_server("http://code.saker.llc"));
    }
}

#[cfg(test)]
mod live {
    use super::*;

    /// Against a local Saker Code API: SAKER_TEST_CODE (from POST /api/bridge/pair) and SAKER_TEST_TOKEN.
    #[test]
    #[ignore]
    fn links_a_folder_end_to_end() {
        let code = std::env::var("SAKER_TEST_CODE").unwrap();
        let bearer = std::env::var("SAKER_TEST_TOKEN").unwrap();
        let dir = std::env::temp_dir().join("saker-live-folder");
        fs::create_dir_all(dir.join("src")).unwrap();
        fs::write(dir.join("src/main.rs"), "fn main() {}\n").unwrap();
        let root = fs::canonicalize(&dir).unwrap();
        let stop = Arc::new(AtomicBool::new(false));
        let online = Arc::new(AtomicBool::new(false));
        let (tx, rx) = mpsc::channel();
        let (s2, o2, r2) = (stop.clone(), online.clone(), root.clone());
        let t = thread::spawn(move || {
            let _ = session("http://127.0.0.1:8000", &r2, None, Some(&code), &s2, &o2, |id, _, tok| {
                tx.send((id.to_string(), tok.map(String::from))).unwrap();
            });
        });
        let (id, token) = rx.recv_timeout(Duration::from_secs(15)).expect("welcome");
        assert!(token.is_some());
        let tree: Value = ureq::get(&format!("http://127.0.0.1:8000/api/projects/{id}/files/tree"))
            .set("Authorization", &format!("Bearer {bearer}")).set("X-Saker-Client", "desktop")
            .call().unwrap().into_json().unwrap();
        println!("tree: {tree}");
        assert!(tree.to_string().contains("src/main.rs"));
        stop.store(true, Ordering::SeqCst);
        t.join().unwrap();
    }
}
