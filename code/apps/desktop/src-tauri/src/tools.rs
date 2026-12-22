//! Language servers and debuggers on this computer, for Saker Editor.
//!
//! The editor speaks the same two protocols VS Code uses (Language Server Protocol and Debug Adapter Protocol).
//! This starts the person's own installed tool in the project folder and passes messages both ways: over the
//! tool's stdin and stdout, or a local port for the few debuggers that only offer one (Go's `dlv dap`).
//! `watch_folder` tells the editor when files change outside it, so the file list and open tabs stay current.

use serde::Serialize;
use serde_json::{json, Value};
use std::collections::HashMap;
use std::io::{BufRead, BufReader, Read, Write};
use std::net::{TcpListener, TcpStream};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::{Duration, Instant, UNIX_EPOCH};
use tauri::{AppHandle, Emitter, Manager, State};

/// Node's debugger, as a debug adapter (Node has none built in). Runs with the person's own Node.
const NODE_DEBUG: &str = include_str!("../resources/node-debug.mjs");
/// "@node-debug" in the arguments becomes that file's path; "{port}" a free local port.
const NODE_DEBUG_ARG: &str = "@node-debug";
const MAX_MESSAGE: usize = 64 * 1024 * 1024;

struct Tool {
    child: Child,
    writer: Box<dyn Write + Send>,
}

#[derive(Default)]
pub struct Tools(Mutex<HashMap<String, Tool>>);

#[derive(Default)]
pub struct Watches(Mutex<HashMap<String, Arc<AtomicBool>>>);

#[derive(Clone, Serialize)]
struct ToolMessage {
    id: String,
    message: Value,
}

#[derive(Clone, Serialize)]
struct ToolExit {
    id: String,
    code: Option<i32>,
    error: String,
}

fn is_name(program: &str) -> bool {
    !program.is_empty() && program.len() < 100 && program.chars().all(|c| c.is_ascii_alphanumeric() || "-_.+".contains(c))
}

/// Tools a project brings itself come first: node_modules/.bin and Python virtual environments.
fn project_bins(root: &Path) -> Vec<PathBuf> {
    let py = if cfg!(windows) { "Scripts" } else { "bin" };
    ["node_modules/.bin".to_string(), format!(".venv/{py}"), format!("venv/{py}")]
        .iter()
        .map(|d| root.join(d))
        .filter(|d| d.is_dir())
        .collect()
}

/// A command that finds tools the way the person's terminal does. (An app started from the Dock or a menu
/// doesn't get the PATH set in the shell's profile, so on macOS and Linux it goes through the login shell.)
fn command(root: &Path, program: &str, args: &[String]) -> Command {
    let bins = project_bins(root);
    let mut cmd;
    if cfg!(windows) {
        // npm installs tools as .cmd files, which only cmd can start.
        cmd = Command::new("cmd");
        cmd.arg("/D").arg("/C").arg(program).args(args);
        let mut dirs = bins;
        dirs.extend(std::env::var_os("PATH").map(|p| std::env::split_paths(&p).collect::<Vec<_>>()).unwrap_or_default());
        if let Ok(path) = std::env::join_paths(dirs) {
            cmd.env("PATH", path);
        }
    } else {
        let shell = std::env::var("SHELL").unwrap_or_else(|_| "/bin/sh".into());
        let prefix = bins.iter().map(|d| d.to_string_lossy().into_owned()).collect::<Vec<_>>().join(":");
        cmd = Command::new(shell);
        cmd.args(["-lc", r#"[ -n "$SAKER_BINS" ] && PATH="$SAKER_BINS:$PATH"; export PATH; exec "$0" "$@""#]).arg(program).args(args);
        cmd.env("SAKER_BINS", prefix);
    }
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x0800_0000); // no console window
    }
    cmd.current_dir(root);
    cmd
}

/// Which of these tools are installed, in the order asked.
#[tauri::command]
pub async fn tool_find(root: String, programs: Vec<String>) -> Vec<String> {
    tauri::async_runtime::spawn_blocking(move || find(Path::new(&root), &programs)).await.unwrap_or_default()
}

fn find(root: &Path, programs: &[String]) -> Vec<String> {
    let names: Vec<String> = programs.iter().filter(|p| is_name(p)).take(60).cloned().collect();
    if names.is_empty() || !root.is_dir() {
        return Vec::new();
    }
    if cfg!(windows) {
        return names
            .into_iter()
            .filter(|n| {
                command(root, "where", &[n.clone()]).stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null())
                    .status().map(|s| s.success()).unwrap_or(false)
            })
            .collect();
    }
    let script = r#"for t in "$@"; do command -v "$t" >/dev/null 2>&1 && echo "saker:$t"; done; true"#;
    let mut args = vec!["-c".to_string(), script.to_string(), "find".to_string()];
    args.extend(names.iter().cloned());
    let out = command(root, "sh", &args).stdin(Stdio::null()).stderr(Stdio::null()).output();
    let text = out.map(|o| String::from_utf8_lossy(&o.stdout).into_owned()).unwrap_or_default();
    let found: Vec<&str> = text.lines().filter_map(|l| l.trim().strip_prefix("saker:")).collect();
    names.into_iter().filter(|n| found.contains(&n.as_str())).collect()
}

/// Read one "Content-Length: N\r\n\r\n{json}" message. None when the tool closed the connection.
fn read_message(r: &mut impl BufRead) -> Option<Value> {
    loop {
        let mut length = 0usize;
        loop {
            let mut line = String::new();
            if r.read_line(&mut line).ok()? == 0 {
                return None;
            }
            let line = line.trim_end();
            if line.is_empty() {
                break;
            }
            if let Some((name, value)) = line.split_once(':') {
                if name.eq_ignore_ascii_case("content-length") {
                    length = value.trim().parse().unwrap_or(0);
                }
            }
        }
        if length == 0 {
            continue; // something the tool printed that isn't a message
        }
        if length > MAX_MESSAGE {
            return None;
        }
        let mut body = vec![0u8; length];
        r.read_exact(&mut body).ok()?;
        if let Ok(v) = serde_json::from_slice(&body) {
            return Some(v);
        }
    }
}

fn frame(message: &Value) -> Vec<u8> {
    let body = message.to_string();
    let mut out = format!("Content-Length: {}\r\n\r\n", body.len()).into_bytes();
    out.extend_from_slice(body.as_bytes());
    out
}

type Pipes = (Box<dyn Read + Send>, Box<dyn Write + Send>);

/// Start the tool; returns it with its two pipes and the end of its error output.
fn start(root: &Path, program: &str, args: &[String], scripts: &Path) -> Result<(Child, Pipes, Arc<Mutex<String>>), String> {
    if !is_name(program) {
        return Err("That isn't a tool Saker can start.".into());
    }
    let mut port = None;
    let mut real = Vec::new();
    for a in args {
        if a == NODE_DEBUG_ARG {
            let file = scripts.join("node-debug.mjs");
            std::fs::create_dir_all(scripts).map_err(|e| e.to_string())?;
            std::fs::write(&file, NODE_DEBUG).map_err(|e| e.to_string())?;
            real.push(file.to_string_lossy().into_owned());
        } else if a.contains("{port}") {
            let free = TcpListener::bind("127.0.0.1:0").and_then(|l| l.local_addr()).map_err(|e| e.to_string())?.port();
            port = Some(free);
            real.push(a.replace("{port}", &free.to_string()));
        } else {
            real.push(a.clone());
        }
    }
    let mut child = command(root, program, &real)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .map_err(|e| format!("Couldn't start {program}: {e}"))?;
    let errors = Arc::new(Mutex::new(String::new()));
    if let Some(err) = child.stderr.take() {
        let errors = errors.clone();
        thread::spawn(move || {
            for line in BufReader::new(err).lines().map_while(Result::ok) {
                if let Ok(mut e) = errors.lock() {
                    e.push_str(&line);
                    e.push('\n');
                    if e.len() > 4000 {
                        let mut cut = e.len() - 2000;
                        while !e.is_char_boundary(cut) {
                            cut += 1;
                        }
                        e.drain(..cut);
                    }
                }
            }
        });
    }
    let pipes: Pipes = if let Some(port) = port {
        let until = Instant::now() + Duration::from_secs(15);
        let stream = loop {
            match TcpStream::connect(("127.0.0.1", port)) {
                Ok(s) => break s,
                Err(_) if Instant::now() < until && matches!(child.try_wait(), Ok(None)) => thread::sleep(Duration::from_millis(100)),
                Err(_) => {
                    let _ = child.kill();
                    let why = errors.lock().map(|e| e.clone()).unwrap_or_default();
                    return Err(format!("{program} didn't start. {}", why.trim()));
                }
            }
        };
        (Box::new(stream.try_clone().map_err(|e| e.to_string())?), Box::new(stream))
    } else {
        (Box::new(child.stdout.take().ok_or("no output")?), Box::new(child.stdin.take().ok_or("no input")?))
    };
    Ok((child, pipes, errors))
}

#[tauri::command]
pub async fn tool_start(app: AppHandle, root: String, program: String, args: Vec<String>) -> Result<String, String> {
    let dir = std::fs::canonicalize(&root).map_err(|_| format!("Can't open the folder {root}"))?;
    let scripts = app.path().app_data_dir().map_err(|e| e.to_string())?.join("tools");
    let (child, (reader, writer), errors) = tauri::async_runtime::spawn_blocking(move || start(&dir, &program, &args, &scripts))
        .await
        .map_err(|e| e.to_string())??;
    let id = uuid::Uuid::new_v4().to_string();
    app.state::<Tools>().0.lock().map_err(|_| "busy")?.insert(id.clone(), Tool { child, writer });
    let (sid, app2) = (id.clone(), app.clone());
    thread::spawn(move || {
        let mut r = BufReader::new(reader);
        while let Some(message) = read_message(&mut r) {
            let _ = app2.emit_to("main", "tool://message", ToolMessage { id: sid.clone(), message });
        }
        let tool = app2.state::<Tools>().0.lock().ok().and_then(|mut m| m.remove(&sid));
        let code = tool.and_then(|mut t| {
            let until = Instant::now() + Duration::from_secs(2);
            loop {
                match t.child.try_wait() {
                    Ok(Some(s)) => return s.code(),
                    Ok(None) if Instant::now() < until => thread::sleep(Duration::from_millis(50)),
                    _ => {
                        let _ = t.child.kill();
                        let _ = t.child.wait();
                        return None;
                    }
                }
            }
        });
        let error = errors.lock().map(|e| e.trim().to_string()).unwrap_or_default();
        let _ = app2.emit_to("main", "tool://exit", ToolExit { id: sid, code, error });
    });
    Ok(id)
}

#[tauri::command]
pub fn tool_send(id: String, message: Value, state: State<'_, Tools>) -> Result<(), String> {
    let mut map = state.0.lock().map_err(|_| "busy")?;
    let tool = map.get_mut(&id).ok_or("It has stopped.")?;
    tool.writer.write_all(&frame(&message)).and_then(|_| tool.writer.flush()).map_err(|e| e.to_string())
}

#[tauri::command]
pub fn tool_stop(id: String, state: State<'_, Tools>) {
    if let Some(mut t) = state.0.lock().ok().and_then(|mut m| m.remove(&id)) {
        let _ = t.child.kill();
        let _ = t.child.wait();
    }
}

/// Close everything when the app quits, or its page reloads.
#[tauri::command]
pub fn tool_stop_all(tools: State<'_, Tools>, watches: State<'_, Watches>) {
    if let Ok(mut m) = tools.0.lock() {
        for (_, mut t) in m.drain() {
            let _ = t.child.kill();
            let _ = t.child.wait();
        }
    }
    if let Ok(mut m) = watches.0.lock() {
        for (_, stop) in m.drain() {
            stop.store(true, Ordering::SeqCst);
        }
    }
}

// ------------------------------------------------------------------ files changed outside the editor
type Snapshot = HashMap<String, (u64, u128)>;

fn snapshot(root: &Path) -> Snapshot {
    let mut out = Snapshot::new();
    crate::connect::walk(root, |p, dir| {
        let stamp = if dir {
            (0, 0)
        } else {
            p.metadata()
                .map(|m| (m.len(), m.modified().ok().and_then(|t| t.duration_since(UNIX_EPOCH).ok()).map(|d| d.as_nanos()).unwrap_or(0)))
                .unwrap_or((0, 0))
        };
        out.insert(crate::connect::rel(root, p), stamp);
        out.len() < crate::connect::MAX_TREE
    });
    // A commit, checkout or stage in a terminal: the branch and changes shown need another look.
    for f in [".git/HEAD", ".git/index"] {
        if let Ok(m) = root.join(f).metadata() {
            out.insert(f.into(), (m.len(), m.modified().ok().and_then(|t| t.duration_since(UNIX_EPOCH).ok()).map(|d| d.as_nanos()).unwrap_or(0)));
        }
    }
    out
}

/// What changed between two looks: (paths added or removed, paths whose contents changed).
fn changes(a: &Snapshot, b: &Snapshot) -> (Vec<String>, Vec<String>) {
    let moved = b.keys().filter(|k| !a.contains_key(*k)).chain(a.keys().filter(|k| !b.contains_key(*k))).cloned().collect();
    let edited = b.iter().filter(|(k, v)| a.get(*k).is_some_and(|old| old != *v)).map(|(k, _)| k.clone()).collect();
    (moved, edited)
}

#[tauri::command]
pub fn watch_folder(app: AppHandle, path: String, state: State<'_, Watches>) -> Result<(), String> {
    let root = std::fs::canonicalize(&path).map_err(|_| format!("Can't open the folder {path}"))?;
    let stop = Arc::new(AtomicBool::new(false));
    if let Some(old) = state.0.lock().map_err(|_| "busy")?.insert(path.clone(), stop.clone()) {
        old.store(true, Ordering::SeqCst);
    }
    thread::spawn(move || {
        let mut last = snapshot(&root);
        while !stop.load(Ordering::SeqCst) {
            let started = Instant::now();
            let now = snapshot(&root);
            let took = started.elapsed();
            let (moved, edited) = changes(&last, &now);
            if !moved.is_empty() || !edited.is_empty() {
                let _ = app.emit_to("main", "fs://changed", json!({
                    "root": path, "tree": !moved.is_empty(),
                    "files": edited.iter().chain(moved.iter()).take(500).collect::<Vec<_>>(),
                }));
            }
            last = now;
            // A big folder is looked at less often, so this never takes more than about 2% of one core.
            thread::sleep((took * 50).clamp(Duration::from_millis(1500), Duration::from_secs(20)));
        }
    });
    Ok(())
}

#[tauri::command]
pub fn unwatch_folder(path: String, state: State<'_, Watches>) {
    if let Some(stop) = state.0.lock().ok().and_then(|mut m| m.remove(&path)) {
        stop.store(true, Ordering::SeqCst);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn folder(name: &str) -> PathBuf {
        let dir = std::env::temp_dir().join(format!("saker-tools-{name}-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        std::fs::canonicalize(dir).unwrap()
    }

    #[test]
    fn finds_installed_tools_only() {
        let root = folder("find");
        let got = find(&root, &["sh".into(), "no-such-tool-xyz".into(), "bad;name".into()]);
        if !cfg!(windows) {
            assert_eq!(got, vec!["sh".to_string()]);
        }
        assert!(!is_name("a b") && !is_name("../x") && !is_name("") && is_name("rust-analyzer"));
    }

    #[test]
    fn reads_framed_messages_and_skips_noise() {
        let mut bytes = b"Listening...\n\n".to_vec();
        bytes.extend(frame(&json!({"a": "é"})));
        bytes.extend(frame(&json!({"b": 2})));
        let mut r = BufReader::new(&bytes[..]);
        assert_eq!(read_message(&mut r), Some(json!({"a": "é"})));
        assert_eq!(read_message(&mut r), Some(json!({"b": 2})));
        assert_eq!(read_message(&mut r), None);
    }

    #[test]
    fn notices_new_changed_and_deleted_files() {
        let root = folder("watch");
        std::fs::write(root.join("a.txt"), "1").unwrap();
        std::fs::write(root.join("b.txt"), "1").unwrap();
        let before = snapshot(&root);
        std::fs::write(root.join("a.txt"), "longer").unwrap();
        std::fs::remove_file(root.join("b.txt")).unwrap();
        std::fs::write(root.join("c.txt"), "1").unwrap();
        let (mut moved, edited) = changes(&before, &snapshot(&root));
        moved.sort();
        assert_eq!((moved, edited), (vec!["b.txt".to_string(), "c.txt".into()], vec!["a.txt".to_string()]));
        let _ = std::fs::remove_dir_all(&root);
    }

    /// Debugs a real Node program from start to finish (needs Node 22 or newer).
    #[test]
    fn debugs_node_end_to_end() {
        let root = folder("node");
        std::fs::write(root.join("app.js"), "function add(a, b) {\n  const sum = a + b;\n  return sum;\n}\nconsole.log('total', add(2, 3));\n").unwrap();
        let Ok((mut child, (reader, mut writer), _)) = start(&root, "node", &[NODE_DEBUG_ARG.into()], &root.join("tools")) else { return };
        let mut r = BufReader::new(reader);
        let mut seq = 0;
        let mut send = |command: &str, arguments: Value| {
            seq += 1;
            writer.write_all(&frame(&json!({"seq": seq, "type": "request", "command": command, "arguments": arguments}))).unwrap();
            writer.flush().unwrap();
        };
        send("initialize", json!({"adapterID": "node"}));
        let program = root.join("app.js").to_string_lossy().into_owned();
        send("launch", json!({"program": program, "cwd": root.to_string_lossy()}));
        let mut output = String::new();
        let mut sum = None;
        while let Some(m) = read_message(&mut r) {
            assert_ne!(m["success"], json!(false), "{m}");
            match (m["event"].as_str(), m["command"].as_str()) {
                (Some("initialized"), _) => {
                    send("setBreakpoints", json!({"source": {"path": program}, "breakpoints": [{"line": 3}]}));
                    send("configurationDone", json!({}));
                }
                (Some("stopped"), _) => send("stackTrace", json!({"threadId": 1})),
                (None, Some("stackTrace")) => {
                    assert_eq!(m["body"]["stackFrames"][0]["line"], 3);
                    assert_eq!(m["body"]["stackFrames"][0]["name"], "add");
                    send("evaluate", json!({"expression": "sum * 10", "frameId": m["body"]["stackFrames"][0]["id"]}));
                }
                (None, Some("evaluate")) => {
                    sum = m["body"]["result"].as_str().map(String::from);
                    send("continue", json!({"threadId": 1}));
                }
                (Some("output"), _) => output.push_str(m["body"]["output"].as_str().unwrap_or("")),
                (Some("terminated"), _) => break,
                _ => {}
            }
        }
        assert_eq!(sum.as_deref(), Some("50"));
        assert!(output.contains("total 5"), "{output}");
        let _ = child.kill();
        let _ = std::fs::remove_dir_all(&root);
    }
}
