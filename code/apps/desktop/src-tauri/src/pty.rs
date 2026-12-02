//! Native PTY host (ConPTY on Windows, POSIX PTY elsewhere) for Saker Code desktop.

use portable_pty::{native_pty_system, CommandBuilder, MasterPty, PtySize};
use serde::Serialize;
use std::collections::HashMap;
use std::io::{Read, Write};
use std::sync::Mutex;
use std::thread;
use tauri::{AppHandle, Emitter, State};
use uuid::Uuid;

pub struct PtySession {
    pub master: Box<dyn MasterPty + Send>,
    pub writer: Box<dyn Write + Send>,
}

#[derive(Default)]
pub struct PtyRegistry(pub Mutex<HashMap<String, PtySession>>);

#[derive(Clone, Serialize)]
struct PtyOutputEvent {
    session_id: String,
    data: String,
}

#[derive(Clone, Serialize)]
struct PtyExitEvent {
    session_id: String,
    code: Option<i32>,
}

#[tauri::command]
pub fn pty_open(
    app: AppHandle,
    cols: u16,
    rows: u16,
    cwd: Option<String>,
    shell: Option<String>,
    state: State<'_, PtyRegistry>,
) -> Result<String, String> {
    let pty_system = native_pty_system();
    let pair = pty_system
        .openpty(PtySize {
            rows: rows.max(1),
            cols: cols.max(1),
            pixel_width: 0,
            pixel_height: 0,
        })
        .map_err(|e| e.to_string())?;

    let shell_cmd = shell.unwrap_or_else(|| {
        if cfg!(windows) {
            std::env::var("COMSPEC").unwrap_or_else(|_| "powershell.exe".into())
        } else {
            std::env::var("SHELL").unwrap_or_else(|_| "/bin/bash".into())
        }
    });
    let mut cmd = CommandBuilder::new(shell_cmd);
    if let Some(dir) = cwd {
        cmd.cwd(dir);
    }
    let mut child = pair.slave.spawn_command(cmd).map_err(|e| e.to_string())?;
    drop(pair.slave);

    let mut reader = pair.master.try_clone_reader().map_err(|e| e.to_string())?;
    let writer = pair.master.take_writer().map_err(|e| e.to_string())?;
    let session_id = Uuid::new_v4().to_string();

    {
        let mut guard = state.0.lock().map_err(|_| "lock")?;
        guard.insert(
            session_id.clone(),
            PtySession {
                master: pair.master,
                writer,
            },
        );
    }

    let sid = session_id.clone();
    let app_out = app.clone();
    thread::spawn(move || {
        let mut buf = [0u8; 4096];
        loop {
            match reader.read(&mut buf) {
                Ok(0) => break,
                Ok(n) => {
                    let data = String::from_utf8_lossy(&buf[..n]).to_string();
                    let _ = app_out.emit(
                        "pty://output",
                        PtyOutputEvent {
                            session_id: sid.clone(),
                            data,
                        },
                    );
                }
                Err(_) => break,
            }
        }
        let code = child.try_wait().ok().flatten().map(|s| s.exit_code() as i32);
        let _ = app_out.emit(
            "pty://exit",
            PtyExitEvent {
                session_id: sid,
                code,
            },
        );
    });

    Ok(session_id)
}

#[tauri::command]
pub fn pty_write(session_id: String, data: String, state: State<'_, PtyRegistry>) -> Result<(), String> {
    let mut guard = state.0.lock().map_err(|_| "lock")?;
    let session = guard.get_mut(&session_id).ok_or("PTY session not found")?;
    session.writer.write_all(data.as_bytes()).map_err(|e| e.to_string())?;
    session.writer.flush().map_err(|e| e.to_string())
}

#[tauri::command]
pub fn pty_resize(session_id: String, cols: u16, rows: u16, state: State<'_, PtyRegistry>) -> Result<(), String> {
    let guard = state.0.lock().map_err(|_| "lock")?;
    let session = guard.get(&session_id).ok_or("PTY session not found")?;
    session
        .master
        .resize(PtySize {
            rows: rows.max(1),
            cols: cols.max(1),
            pixel_width: 0,
            pixel_height: 0,
        })
        .map_err(|e| e.to_string())
}

#[tauri::command]
pub fn pty_close(session_id: String, state: State<'_, PtyRegistry>) -> Result<(), String> {
    let mut guard = state.0.lock().map_err(|_| "lock")?;
    guard.remove(&session_id);
    Ok(())
}
