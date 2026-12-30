//! Background jobs in a linked folder: a dev server or watcher Saker keeps running, e.g. `npm run dev`.
//!
//! The same operations as `saker-connect.mjs` (`job_start`, `job_check`, `job_stop`, `job_list`), answered for
//! the server's `local_jobs.py`. Each job runs in its own process group (its own job tree on Windows) so stopping
//! it also stops what it started (npm -> vite -> esbuild). Output stays in memory, never in the person's folder.
//! Unlinking a folder or quitting the app stops the jobs Saker started there, so nothing keeps holding a port.

use serde_json::{json, Value};
use std::collections::HashMap;
use std::io::Read;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::{Arc, Condvar, Mutex, OnceLock};
use std::thread;
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

const MAX_RUNNING: usize = 8;
const MAX_KEPT: usize = 20;
const BUFFER: usize = 512 * 1024;
const READ: u64 = 24_000;
/// What a job stopped on purpose reports, the same on every system (128 + SIGTERM).
const STOPPED: i32 = 143;

type OpResult = Result<Value, (u16, String)>;
type Shared = Arc<(Mutex<Out>, Condvar)>;

#[derive(Default)]
struct Out {
    buf: Vec<u8>,
    end: u64,
    exit: Option<i32>,
    stopping: bool,
}

impl Out {
    fn start(&self) -> u64 {
        self.end - self.buf.len() as u64
    }
    fn push(&mut self, bytes: &[u8]) {
        self.buf.extend_from_slice(bytes);
        self.end += bytes.len() as u64;
        if self.buf.len() > BUFFER {
            let cut = self.buf.len() - BUFFER;
            self.buf.drain(..cut);
        }
    }
}

struct Job {
    root: PathBuf,
    command: String,
    pid: u32,
    started: u64,
    out: Shared,
}

fn registry() -> &'static Mutex<HashMap<String, Job>> {
    static JOBS: OnceLock<Mutex<HashMap<String, Job>>> = OnceLock::new();
    JOBS.get_or_init(|| Mutex::new(HashMap::new()))
}

fn now() -> u64 {
    SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0)
}

fn view(id: &str, command: &str, started: u64, out: &Out) -> Value {
    json!({
        "job_id": id, "command": command, "started_at": started,
        "state": if out.exit.is_some() { "exited" } else { "running" }, "exit_code": out.exit,
    })
}

fn shell(command: &str) -> Command {
    if cfg!(windows) {
        let mut c = Command::new("powershell.exe");
        c.args(["-NoLogo", "-NoProfile", "-NonInteractive", "-Command", command]);
        c
    } else {
        let shell = std::env::var("SHELL").unwrap_or_else(|_| "/bin/sh".into());
        let mut c = Command::new(shell);
        c.args(["-lc", command]);
        c
    }
}

/// Signal the whole group (or job tree): `force` is SIGKILL / taskkill /F.
fn signal(pid: u32, force: bool) {
    if cfg!(windows) {
        let mut c = Command::new("taskkill");
        c.args(["/pid", &pid.to_string(), "/T", "/F"]).stdout(Stdio::null()).stderr(Stdio::null());
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            c.creation_flags(0x0800_0000);
        }
        let _ = c.status();
    } else {
        let sig = if force { "-KILL" } else { "-TERM" };
        let group = Command::new("kill").args([sig, "--", &format!("-{pid}")]).stderr(Stdio::null()).status();
        if !group.map(|s| s.success()).unwrap_or(false) {
            let _ = Command::new("kill").args([sig, &pid.to_string()]).stderr(Stdio::null()).status();
        }
    }
}

pub fn start(root: &Path, command: &str) -> OpResult {
    if command.trim().is_empty() {
        return Err((400, "There's no command to run.".into()));
    }
    let mut jobs = registry().lock().map_err(|_| (500, "Try again in a moment.".to_string()))?;
    let running = jobs.values().filter(|j| j.out.0.lock().map(|o| o.exit.is_none()).unwrap_or(false)).count();
    if running >= MAX_RUNNING {
        return Err((429, format!("{MAX_RUNNING} background jobs are already running here. Stop one first.")));
    }
    // Forget the oldest finished jobs.
    while jobs.len() >= MAX_KEPT {
        let oldest = jobs
            .iter()
            .filter(|(_, j)| j.out.0.lock().map(|o| o.exit.is_some()).unwrap_or(false))
            .min_by_key(|(_, j)| j.started)
            .map(|(id, _)| id.clone());
        match oldest {
            Some(id) => jobs.remove(&id),
            None => break,
        };
    }

    let mut cmd = shell(command);
    cmd.current_dir(root).stdin(Stdio::null()).stdout(Stdio::piped()).stderr(Stdio::piped());
    #[cfg(unix)]
    {
        use std::os::unix::process::CommandExt;
        cmd.process_group(0);
    }
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x0800_0000 | 0x0000_0200); // no console window, own process group
    }
    let mut child = cmd.spawn().map_err(|e| (400, format!("That didn't start on this computer: {e}")))?;
    let out: Shared = Arc::new((Mutex::new(Out::default()), Condvar::new()));
    for stream in [child.stdout.take().map(|s| Box::new(s) as Box<dyn Read + Send>), child.stderr.take().map(|s| Box::new(s) as Box<dyn Read + Send>)]
        .into_iter()
        .flatten()
    {
        let out = out.clone();
        thread::spawn(move || {
            let mut r = stream;
            let mut chunk = [0u8; 8192];
            while let Ok(n) = r.read(&mut chunk) {
                if n == 0 {
                    break;
                }
                if let Ok(mut o) = out.0.lock() {
                    o.push(&chunk[..n]);
                }
                out.1.notify_all();
            }
        });
    }
    let pid = child.id();
    {
        let out = out.clone();
        thread::spawn(move || {
            let status = child.wait();
            // Let the readers take the last output before saying it ended.
            thread::sleep(Duration::from_millis(50));
            let code = match status {
                Ok(s) => s.code().unwrap_or_else(|| {
                    #[cfg(unix)]
                    {
                        use std::os::unix::process::ExitStatusExt;
                        s.signal().map(|n| 128 + n).unwrap_or(1)
                    }
                    #[cfg(not(unix))]
                    {
                        1
                    }
                }),
                Err(_) => -1,
            };
            if let Ok(mut o) = out.0.lock() {
                o.exit = Some(if o.stopping { STOPPED } else { code });
            }
            out.1.notify_all();
        });
    }
    let id = uuid::Uuid::new_v4().simple().to_string()[..8].to_string();
    jobs.insert(id.clone(), Job { root: root.to_path_buf(), command: command.chars().take(500).collect(), pid, started: now(), out });
    Ok(json!({"job_id": id}))
}

type Found = (String, u32, u64, Shared);

/// A job of this folder: a job started in another linked folder is "missing" here.
fn find(root: &Path, id: &str) -> Option<Found> {
    let jobs = registry().lock().ok()?;
    let j = jobs.get(id).filter(|j| j.root == root)?;
    Some((j.command.clone(), j.pid, j.started, j.out.clone()))
}

pub fn check(root: &Path, id: &str, since: u64, wait: f64) -> OpResult {
    let Some((command, _, started, out)) = find(root, id) else {
        return Ok(json!({"job_id": id, "state": "missing"}));
    };
    let (lock, cv) = &*out;
    let mut o = lock.lock().map_err(|_| (500, "Try again in a moment.".to_string()))?;
    if since >= o.end && o.exit.is_none() && wait > 0.0 {
        let deadline = Instant::now() + Duration::from_secs_f64(wait.min(10.0));
        while o.end <= since && o.exit.is_none() {
            let left = deadline.saturating_duration_since(Instant::now());
            if left.is_zero() {
                break;
            }
            o = cv.wait_timeout(o, left).map_err(|_| (500, "Try again in a moment.".to_string()))?.0;
        }
    }
    let from = since.max(o.start()).max(o.end.saturating_sub(READ));
    let text = String::from_utf8_lossy(&o.buf[(from - o.start()) as usize..]).into_owned();
    let mut v = view(id, &command, started, &o);
    v["size"] = json!(o.end);
    v["output"] = json!(text);
    Ok(v)
}

pub fn stop(root: &Path, id: &str) -> OpResult {
    let Some((_, pid, _, out)) = find(root, id) else {
        return Ok(json!({"job_id": id, "result": "missing"}));
    };
    let (lock, cv) = &*out;
    {
        let mut o = lock.lock().map_err(|_| (500, "Try again in a moment.".to_string()))?;
        if let Some(code) = o.exit {
            return Ok(json!({"job_id": id, "result": "already", "exit_code": code}));
        }
        o.stopping = true;
    }
    let wait_end = |secs: u64| -> bool {
        let deadline = Instant::now() + Duration::from_secs(secs);
        let Ok(mut o) = lock.lock() else { return false };
        while o.exit.is_none() {
            let left = deadline.saturating_duration_since(Instant::now());
            if left.is_zero() {
                return false;
            }
            match cv.wait_timeout(o, left) {
                Ok((g, _)) => o = g,
                Err(_) => return false,
            }
        }
        true
    };
    signal(pid, false);
    let result = if wait_end(3) {
        "stopped"
    } else {
        signal(pid, true);
        wait_end(2);
        "killed"
    };
    Ok(json!({"job_id": id, "result": result, "exit_code": STOPPED}))
}

pub fn list(root: &Path) -> OpResult {
    let jobs = registry().lock().map_err(|_| (500, "Try again in a moment.".to_string()))?;
    let mut items: Vec<(&String, &Job)> = jobs.iter().filter(|(_, j)| j.root == root).collect();
    items.sort_by_key(|(_, j)| j.started);
    Ok(Value::Array(
        items.into_iter().filter_map(|(id, j)| j.out.0.lock().ok().map(|o| view(id, &j.command, j.started, &o))).collect(),
    ))
}

/// Stop every job Saker started in `root` (or everywhere): when a folder is unlinked or the app quits.
pub fn stop_all(root: Option<&Path>) {
    let targets: Vec<(u32, Shared)> = match registry().lock() {
        Ok(jobs) => jobs
            .values()
            .filter(|j| root.map(|r| j.root == r).unwrap_or(true))
            .map(|j| (j.pid, j.out.clone()))
            .collect(),
        Err(_) => return,
    };
    for (pid, out) in targets {
        let running = match out.0.lock() {
            Ok(mut o) if o.exit.is_none() => {
                o.stopping = true;
                true
            }
            _ => false,
        };
        if running {
            signal(pid, false);
            let force = out.0.lock().map(|o| o.exit.is_none()).unwrap_or(false);
            if force {
                thread::sleep(Duration::from_millis(300));
                if out.0.lock().map(|o| o.exit.is_none()).unwrap_or(false) {
                    signal(pid, true);
                }
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn folder(name: &str) -> PathBuf {
        let dir = std::env::temp_dir().join(format!("saker-jobs-{name}-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        std::fs::canonicalize(&dir).unwrap()
    }

    fn wait_for(root: &Path, id: &str, until: impl Fn(&Value) -> bool) -> Value {
        let mut since = 0;
        let mut seen = String::new();
        for _ in 0..40 {
            let v = check(root, id, since, 0.5).unwrap();
            since = v["size"].as_u64().unwrap_or(since);
            seen.push_str(v["output"].as_str().unwrap_or(""));
            let mut all = v.clone();
            all["output"] = json!(seen);
            if until(&all) {
                return all;
            }
        }
        panic!("job {id} never got there; saw {seen:?}");
    }

    #[cfg(unix)]
    #[test]
    fn a_job_keeps_running_reports_output_and_stops_with_what_it_started() {
        let root = folder("run");
        // A parent that starts a child, like npm starting vite: stopping must stop both.
        let id = start(&root, "sh -c 'echo ready on port 5173; sleep 60' & echo started; wait").unwrap()["job_id"]
            .as_str().unwrap().to_string();
        let v = wait_for(&root, &id, |v| v["output"].as_str().unwrap().contains("port 5173"));
        assert_eq!(v["state"], "running");
        assert_eq!(list(&root).unwrap().as_array().unwrap().len(), 1);
        let other = folder("other");
        assert_eq!(check(&other, &id, 0, 0.0).unwrap()["state"], "missing", "jobs belong to their folder");
        let s = stop(&root, &id).unwrap();
        assert_eq!(s["result"], "stopped");
        let after = check(&root, &id, 0, 0.0).unwrap();
        assert_eq!((after["state"].as_str(), after["exit_code"].as_i64()), (Some("exited"), Some(143)));
        // The grandchild (sleep 60) went too: no process of this job's group is left.
        let left = Command::new("sh").args(["-c", "pgrep -f 'slee[p] 60' | wc -l"]).output().unwrap();
        assert_eq!(String::from_utf8_lossy(&left.stdout).trim(), "0");
        assert_eq!(stop(&root, &id).unwrap()["result"], "already");
    }

    #[cfg(unix)]
    #[test]
    fn a_crash_says_its_exit_code_and_reasons() {
        let root = folder("crash");
        let id = start(&root, "echo 'Error: Cannot find module vite' >&2; exit 3").unwrap()["job_id"].as_str().unwrap().to_string();
        let v = wait_for(&root, &id, |v| v["state"] == "exited");
        assert_eq!(v["exit_code"], 3);
        assert!(v["output"].as_str().unwrap().contains("Cannot find module"));
        assert!(start(&root, "  ").is_err());
        assert_eq!(check(&root, "deadbeef", 0, 0.0).unwrap()["state"], "missing");
        assert_eq!(stop(&root, "deadbeef").unwrap()["result"], "missing");
    }

    #[cfg(unix)]
    #[test]
    fn unlinking_stops_everything_started_there() {
        let root = folder("unlink");
        let id = start(&root, "sleep 30").unwrap()["job_id"].as_str().unwrap().to_string();
        stop_all(Some(&root));
        let v = wait_for(&root, &id, |v| v["state"] == "exited");
        assert_eq!(v["exit_code"], 143);
    }
}
