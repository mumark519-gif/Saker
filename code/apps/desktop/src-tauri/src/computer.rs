//! Computer use: Saker uses this computer's screen, mouse and keyboard in any app, like Claude's computer use.
//!
//! - Linking: Saker Work's Settings → Your computer opens saker://computer-link?code=…; `link` trades the code at
//!   /api/v1/chrome/pair for a device token (kept in the app's data folder) and turns computer use on.
//! - Working: a background thread long-polls /api/v1/chrome/next (the same queue as Saker for Chrome), runs each
//!   step here (screenshot, click, type, key, scroll, open an app…) and posts the result to /api/v1/chrome/result.
//! - Control: the person turns it on and off in the tray, a "Saker is using your computer · Stop" bar shows while
//!   it works, and Ctrl+Alt+Esc (or the bar's Stop) stops it at once. Saker also asks in the chat before its
//!   first step in each task.
//!
//! The parts that touch the app (tray, bar, notifications) come in as a `Host`, so this file has no Tauri code.

use std::path::PathBuf;
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use serde_json::{json, Value};

const API: &str = "https://work.saker.llc/api/v1/chrome";
/// Screenshots are scaled to at most this width, so they're quick to send and easy for the model to read.
const SHOT_WIDTH: u32 = 1280;

/// What the app does for us: the stop bar, a notification, and where to keep the device token.
pub trait Host: Send + Sync + 'static {
    fn show_bar(&self, text: &str);
    fn hide_bar(&self);
    fn notify(&self, title: &str, body: &str);
    fn data_dir(&self) -> PathBuf;
    fn changed(&self, _on: bool) {}
}

#[derive(Default)]
struct Screen {
    /// The last screenshot's size, and the monitor it came from (in input coordinates).
    shot_w: u32,
    shot_h: u32,
    mon_x: i32,
    mon_y: i32,
    mon_w: u32,
    mon_h: u32,
}

pub struct Computer {
    host: Arc<dyn Host>,
    token: Mutex<Option<String>>,
    on: AtomicBool,
    /// Set by Stop / Ctrl+Alt+Esc: steps fail until the person turns it on again.
    stopped: AtomicBool,
    started: AtomicBool,
    last_step: AtomicU64,
    screen: Mutex<Screen>,
}

impl Computer {
    pub fn new(host: Arc<dyn Host>) -> Arc<Self> {
        let me = Arc::new(Self {
            host,
            token: Mutex::new(None),
            on: AtomicBool::new(false),
            stopped: AtomicBool::new(false),
            started: AtomicBool::new(false),
            last_step: AtomicU64::new(0),
            screen: Mutex::new(Screen::default()),
        });
        let saved = me.load();
        if let Some(token) = saved.get("token").and_then(Value::as_str) {
            *me.token.lock().unwrap() = Some(token.to_string());
            me.on.store(saved.get("on").and_then(Value::as_bool).unwrap_or(true), Ordering::SeqCst);
        }
        me
    }

    pub fn is_linked(&self) -> bool {
        self.token.lock().unwrap().is_some()
    }

    pub fn is_on(&self) -> bool {
        self.on.load(Ordering::SeqCst) && self.is_linked()
    }

    /// Start the background worker (once). It idles while computer use is off.
    pub fn start(self: &Arc<Self>) {
        if self.started.swap(true, Ordering::SeqCst) {
            return;
        }
        let me = self.clone();
        std::thread::spawn(move || me.work());
        let me = self.clone();
        // Hide the bar a few seconds after the last step.
        std::thread::spawn(move || loop {
            std::thread::sleep(Duration::from_millis(1000));
            let last = me.last_step.load(Ordering::SeqCst);
            if last != 0 && now_ms().saturating_sub(last) > 6000 {
                me.last_step.store(0, Ordering::SeqCst);
                me.host.hide_bar();
            }
        });
    }

    pub fn set_on(&self, on: bool) {
        self.on.store(on, Ordering::SeqCst);
        if on {
            self.stopped.store(false, Ordering::SeqCst);
        } else {
            self.host.hide_bar();
        }
        self.save();
        self.host.changed(self.is_on());
    }

    /// Stop now (Ctrl+Alt+Esc, the bar's Stop, or the tray).
    pub fn stop(&self) {
        let was = self.is_on();
        self.stopped.store(true, Ordering::SeqCst);
        self.set_on(false);
        if was {
            self.host.notify("Saker stopped", "Saker won't use your computer until you turn it on again in the tray.");
        }
    }

    /// Forget the link on this computer (tray → Unlink this computer), whichever account it belongs to.
    pub fn unlink(&self) {
        let had = self.token.lock().unwrap().take().is_some();
        self.set_on(false);
        if had {
            self.host.notify("This computer was unlinked", "Saker can't use it until you link it again in Settings.");
        }
    }

    /// Trade a one-time code from Saker's settings for this computer's own key.
    pub fn link(self: &Arc<Self>, code: &str) {
        let code: String = code.chars().filter(|c| c.is_ascii_alphanumeric() || *c == '-').take(40).collect();
        let me = self.clone();
        std::thread::spawn(move || {
            let res = ureq::post(&format!("{API}/pair"))
                .timeout(Duration::from_secs(20))
                .send_json(json!({ "code": code, "name": device_name() }));
            match res.ok().and_then(|r| r.into_json::<Value>().ok()) {
                Some(body) if body.get("token").and_then(Value::as_str).is_some() => {
                    let token = body["token"].as_str().unwrap_or_default().to_string();
                    let account = body.get("account").and_then(Value::as_str).unwrap_or_default().to_string();
                    *me.token.lock().unwrap() = Some(token);
                    me.stopped.store(false, Ordering::SeqCst);
                    me.set_on(true);
                    me.start();
                    let whose = if account.is_empty() { String::new() } else { format!(" to {account}") };
                    me.host.notify(
                        &format!("This computer is linked{whose}"),
                        "Saker can use it in tasks after you say yes. Not yours? Unlink it in the tray. Stop any time with Ctrl+Alt+Esc.",
                    );
                }
                _ => me.host.notify("Couldn't link this computer", "The code may have expired. Try Link this computer again in Settings."),
            }
        });
    }

    fn work(&self) {
        loop {
            let token = self.token.lock().unwrap().clone();
            let Some(token) = token.filter(|_| self.on.load(Ordering::SeqCst)) else {
                std::thread::sleep(Duration::from_secs(2));
                continue;
            };
            let res = ureq::get(&format!("{API}/next")).set("X-Saker-Chrome", &token).timeout(Duration::from_secs(40)).call();
            match res {
                Ok(r) => {
                    let body: Value = r.into_json().unwrap_or(Value::Null);
                    let Some(cmd) = body.get("command").filter(|c| !c.is_null()) else { continue };
                    let id = cmd.get("id").and_then(Value::as_str).unwrap_or_default().to_string();
                    let action = cmd.get("action").and_then(Value::as_str).unwrap_or_default().to_string();
                    let args = cmd.get("args").cloned().unwrap_or(Value::Null);
                    let (ok, result) = if self.stopped.load(Ordering::SeqCst) || !self.on.load(Ordering::SeqCst) {
                        (false, json!({ "error": "The person stopped Saker from using their computer. Ask them before trying again." }))
                    } else {
                        self.last_step.store(now_ms(), Ordering::SeqCst);
                        self.host.show_bar(&bar_text(&action));
                        match self.step(&action, &args) {
                            Ok(v) => (true, v),
                            Err(e) => (false, json!({ "error": e })),
                        }
                    };
                    let _ = ureq::post(&format!("{API}/result"))
                        .set("X-Saker-Chrome", &token)
                        .timeout(Duration::from_secs(30))
                        .send_json(json!({ "id": id, "ok": ok, "result": result }));
                }
                Err(ureq::Error::Status(401, _)) => {
                    // Unlinked in Settings (or the key was revoked): forget it.
                    *self.token.lock().unwrap() = None;
                    self.set_on(false);
                    self.host.notify("This computer was unlinked", "Link it again in Saker → Settings → Your computer.");
                }
                Err(_) => std::thread::sleep(Duration::from_secs(5)),
            }
        }
    }

    fn step(&self, action: &str, args: &Value) -> Result<Value, String> {
        let int = |k: &str| args.get(k).and_then(Value::as_i64).map(|v| v as i32);
        match action {
            "screenshot" => self.screenshot(),
            "click" | "double_click" | "right_click" | "move" => {
                let (x, y) = self.to_screen(int("x").ok_or("Give x and y.")?, int("y").ok_or("Give x and y.")?);
                input::click(action, x, y)?;
                Ok(json!({}))
            }
            "drag" => {
                let from = self.to_screen(int("x").ok_or("Give x and y.")?, int("y").ok_or("Give x and y.")?);
                let to = self.to_screen(int("to_x").ok_or("Give to_x and to_y.")?, int("to_y").ok_or("Give to_x and to_y.")?);
                input::drag(from, to)?;
                Ok(json!({}))
            }
            "type" => {
                input::type_text(args.get("text").and_then(Value::as_str).unwrap_or_default())?;
                Ok(json!({}))
            }
            "key" => {
                input::keys(args.get("keys").and_then(Value::as_str).unwrap_or_default())?;
                Ok(json!({}))
            }
            "scroll" => {
                let (x, y) = self.to_screen(int("x").unwrap_or(0), int("y").unwrap_or(0));
                let dir = args.get("direction").and_then(Value::as_str).unwrap_or("down");
                input::scroll(x, y, dir, int("amount").unwrap_or(3))?;
                Ok(json!({}))
            }
            "open_app" => {
                open_app(args.get("name").and_then(Value::as_str).unwrap_or_default())?;
                std::thread::sleep(Duration::from_millis(1500));
                Ok(json!({ "note": "Opened. Apps can take a few seconds to appear." }))
            }
            "wait" => {
                let s = args.get("seconds").and_then(Value::as_u64).unwrap_or(2).clamp(1, 10);
                std::thread::sleep(Duration::from_secs(s));
                Ok(json!({}))
            }
            _ => Err("Saker for desktop doesn't know that step. Update the app.".into()),
        }
    }

    /// A point in the last screenshot, in the screen's input coordinates.
    fn to_screen(&self, x: i32, y: i32) -> (i32, i32) {
        let s = self.screen.lock().unwrap();
        if s.shot_w == 0 || s.shot_h == 0 {
            return (x, y);
        }
        let sx = s.mon_x + ((x.max(0) as f64) * s.mon_w as f64 / s.shot_w as f64).round() as i32;
        let sy = s.mon_y + ((y.max(0) as f64) * s.mon_h as f64 / s.shot_h as f64).round() as i32;
        (sx.min(s.mon_x + s.mon_w as i32 - 1), sy.min(s.mon_y + s.mon_h as i32 - 1))
    }

    fn screenshot(&self) -> Result<Value, String> {
        // The stop bar stays out of the picture.
        self.host.hide_bar();
        std::thread::sleep(Duration::from_millis(120));
        let shot = shot::capture(SHOT_WIDTH);
        self.host.show_bar(&bar_text("screenshot"));
        let shot = shot?;
        *self.screen.lock().unwrap() = Screen {
            shot_w: shot.width,
            shot_h: shot.height,
            mon_x: shot.mon_x,
            mon_y: shot.mon_y,
            mon_w: shot.mon_w,
            mon_h: shot.mon_h,
        };
        Ok(json!({ "image": shot.data_url, "width": shot.width, "height": shot.height }))
    }

    fn file(&self) -> PathBuf {
        self.host.data_dir().join("computer.json")
    }

    fn load(&self) -> Value {
        std::fs::read_to_string(self.file()).ok().and_then(|t| serde_json::from_str(&t).ok()).unwrap_or(Value::Null)
    }

    fn save(&self) {
        let token = self.token.lock().unwrap().clone();
        let body = json!({ "token": token, "on": self.on.load(Ordering::SeqCst) });
        let _ = std::fs::create_dir_all(self.host.data_dir());
        let _ = std::fs::write(self.file(), body.to_string());
    }
}

fn bar_text(action: &str) -> String {
    let doing = match action {
        "screenshot" => "looking at your screen",
        "type" => "typing",
        "key" => "pressing keys",
        "scroll" => "scrolling",
        "open_app" => "opening an app",
        "wait" => "waiting",
        _ => "using the mouse",
    };
    format!("Saker is using your computer: {doing}")
}

fn now_ms() -> u64 {
    static START: std::sync::OnceLock<Instant> = std::sync::OnceLock::new();
    START.get_or_init(Instant::now).elapsed().as_millis() as u64 + 1
}

fn device_name() -> String {
    let host = std::env::var("COMPUTERNAME").or_else(|_| std::env::var("HOSTNAME")).unwrap_or_default();
    let os = match std::env::consts::OS {
        "windows" => "Windows",
        "macos" => "Mac",
        _ => "Linux",
    };
    if host.trim().is_empty() {
        format!("{os} computer")
    } else {
        format!("{} ({os})", host.trim().chars().take(60).collect::<String>())
    }
}

/// Opens an app by name. Common names map to the system's own programs.
fn open_app(name: &str) -> Result<(), String> {
    let name: String = name.chars().filter(|c| c.is_alphanumeric() || " .&+-_".contains(*c)).take(60).collect();
    let name = name.trim();
    if name.is_empty() {
        return Err("Give the app's name.".into());
    }
    let lower = name.to_lowercase();
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        let exe = match lower.as_str() {
            "file explorer" | "explorer" | "files" => "explorer",
            "calculator" => "calc",
            "notepad" => "notepad",
            "paint" => "mspaint",
            "settings" => "ms-settings:",
            "excel" => "excel",
            "word" => "winword",
            "powerpoint" => "powerpnt",
            "outlook" => "outlook",
            "chrome" | "google chrome" => "chrome",
            "edge" | "microsoft edge" => "msedge",
            _ => name,
        };
        std::process::Command::new("cmd")
            .args(["/C", "start", "", exe])
            .creation_flags(0x0800_0000) // no console window
            .spawn()
            .map_err(|_| format!("Couldn't open {name}."))?;
        return Ok(());
    }
    #[cfg(target_os = "macos")]
    {
        let app = match lower.as_str() {
            "file explorer" | "explorer" | "files" | "finder" => "Finder",
            "excel" => "Microsoft Excel",
            "word" => "Microsoft Word",
            "powerpoint" => "Microsoft PowerPoint",
            "chrome" | "google chrome" => "Google Chrome",
            "settings" | "system settings" => "System Settings",
            _ => name,
        };
        let ok = std::process::Command::new("open").args(["-a", app]).status().map(|s| s.success()).unwrap_or(false);
        return if ok { Ok(()) } else { Err(format!("{name} isn't installed, or has another name.")) };
    }
    #[allow(unreachable_code)]
    {
        let _ = lower;
        std::process::Command::new("xdg-open").arg(name).spawn().map(|_| ()).map_err(|_| format!("Couldn't open {name}."))
    }
}

mod input {
    use enigo::{Axis, Button, Coordinate, Direction, Enigo, Key, Keyboard, Mouse, Settings};
    use std::time::Duration;

    fn enigo() -> Result<Enigo, String> {
        Enigo::new(&Settings::default()).map_err(|_| {
            if cfg!(target_os = "macos") {
                "Saker needs permission to control this Mac: System Settings → Privacy & Security → Accessibility → turn on Saker.".to_string()
            } else {
                "Saker couldn't use the mouse and keyboard on this computer.".to_string()
            }
        })
    }

    fn err<E>(_: E) -> String {
        "That didn't work. Take a screenshot and try again.".into()
    }

    pub fn click(kind: &str, x: i32, y: i32) -> Result<(), String> {
        let mut e = enigo()?;
        e.move_mouse(x, y, Coordinate::Abs).map_err(err)?;
        std::thread::sleep(Duration::from_millis(60));
        match kind {
            "move" => Ok(()),
            "right_click" => e.button(Button::Right, Direction::Click).map_err(err),
            "double_click" => {
                e.button(Button::Left, Direction::Click).map_err(err)?;
                std::thread::sleep(Duration::from_millis(70));
                e.button(Button::Left, Direction::Click).map_err(err)
            }
            _ => e.button(Button::Left, Direction::Click).map_err(err),
        }
    }

    pub fn drag(from: (i32, i32), to: (i32, i32)) -> Result<(), String> {
        let mut e = enigo()?;
        e.move_mouse(from.0, from.1, Coordinate::Abs).map_err(err)?;
        e.button(Button::Left, Direction::Press).map_err(err)?;
        for i in 1..=10 {
            let x = from.0 + (to.0 - from.0) * i / 10;
            let y = from.1 + (to.1 - from.1) * i / 10;
            e.move_mouse(x, y, Coordinate::Abs).map_err(err)?;
            std::thread::sleep(Duration::from_millis(25));
        }
        e.button(Button::Left, Direction::Release).map_err(err)
    }

    pub fn type_text(text: &str) -> Result<(), String> {
        if text.is_empty() {
            return Err("Give the text to type.".into());
        }
        enigo()?.text(text).map_err(err)
    }

    pub fn scroll(x: i32, y: i32, dir: &str, amount: i32) -> Result<(), String> {
        let mut e = enigo()?;
        if x > 0 || y > 0 {
            e.move_mouse(x, y, Coordinate::Abs).map_err(err)?;
        }
        let n = amount.clamp(1, 10) * 3;
        match dir {
            "up" => e.scroll(-n, Axis::Vertical),
            "left" => e.scroll(-n, Axis::Horizontal),
            "right" => e.scroll(n, Axis::Horizontal),
            _ => e.scroll(n, Axis::Vertical),
        }
        .map_err(err)
    }

    fn key_of(name: &str) -> Option<Key> {
        Some(match name {
            "ctrl" | "control" => Key::Control,
            "alt" | "option" => Key::Alt,
            "shift" => Key::Shift,
            "cmd" | "command" | "meta" | "win" | "windows" | "super" => Key::Meta,
            "enter" | "return" => Key::Return,
            "tab" => Key::Tab,
            "esc" | "escape" => Key::Escape,
            "backspace" => Key::Backspace,
            "delete" | "del" => Key::Delete,
            "space" => Key::Space,
            "up" => Key::UpArrow,
            "down" => Key::DownArrow,
            "left" => Key::LeftArrow,
            "right" => Key::RightArrow,
            "home" => Key::Home,
            "end" => Key::End,
            "pageup" => Key::PageUp,
            "pagedown" => Key::PageDown,
            "f1" => Key::F1,
            "f2" => Key::F2,
            "f3" => Key::F3,
            "f4" => Key::F4,
            "f5" => Key::F5,
            "f6" => Key::F6,
            "f7" => Key::F7,
            "f8" => Key::F8,
            "f9" => Key::F9,
            "f10" => Key::F10,
            "f11" => Key::F11,
            "f12" => Key::F12,
            other => {
                let mut chars = other.chars();
                let c = chars.next()?;
                if chars.next().is_some() {
                    return None;
                }
                Key::Unicode(c)
            }
        })
    }

    /// "ctrl+s", "alt+tab", "enter": hold the modifiers, tap the last key.
    pub fn keys(combo: &str) -> Result<(), String> {
        let parts: Vec<&str> = combo.split('+').map(str::trim).filter(|p| !p.is_empty()).collect();
        if parts.is_empty() {
            return Err("Give a key, like enter or ctrl+s.".into());
        }
        let keys: Vec<Key> = parts
            .iter()
            .map(|p| key_of(p).ok_or_else(|| format!("Saker doesn't know the key \"{p}\".")))
            .collect::<Result<_, _>>()?;
        let mut e = enigo()?;
        let (last, mods) = keys.split_last().expect("not empty");
        for k in mods {
            e.key(*k, Direction::Press).map_err(err)?;
        }
        let tapped = e.key(*last, Direction::Click).map_err(err);
        for k in mods.iter().rev() {
            let _ = e.key(*k, Direction::Release);
        }
        tapped
    }
}

pub struct Shot {
    pub data_url: String,
    pub width: u32,
    pub height: u32,
    pub mon_x: i32,
    pub mon_y: i32,
    pub mon_w: u32,
    pub mon_h: u32,
}

#[cfg(any(windows, target_os = "macos"))]
mod shot {
    use super::Shot;
    use base64::Engine;

    pub fn capture(max_width: u32) -> Result<Shot, String> {
        let monitors = xcap::Monitor::all().map_err(|_| "Couldn't see the screen.".to_string())?;
        let monitor = monitors
            .iter()
            .find(|m| m.is_primary().unwrap_or(false))
            .or_else(|| monitors.first())
            .ok_or("No screen found.")?;
        let raw = monitor.capture_image().map_err(|_| {
            if cfg!(target_os = "macos") {
                "Saker needs permission to see the screen: System Settings → Privacy & Security → Screen Recording → turn on Saker.".to_string()
            } else {
                "Couldn't take a screenshot.".to_string()
            }
        })?;
        let (w, h) = (raw.width(), raw.height());
        let rgb = image::DynamicImage::ImageRgba8(
            image::RgbaImage::from_raw(w, h, raw.into_raw()).ok_or("Couldn't read the screenshot.")?,
        );
        let scaled = if w > max_width {
            rgb.resize(max_width, (h as u64 * max_width as u64 / w as u64) as u32, image::imageops::FilterType::Triangle)
        } else {
            rgb
        };
        let mut jpeg = Vec::new();
        image::codecs::jpeg::JpegEncoder::new_with_quality(&mut jpeg, 72)
            .encode_image(&scaled.to_rgb8())
            .map_err(|_| "Couldn't save the screenshot.".to_string())?;
        Ok(Shot {
            data_url: format!("data:image/jpeg;base64,{}", base64::engine::general_purpose::STANDARD.encode(&jpeg)),
            width: scaled.width(),
            height: scaled.height(),
            mon_x: monitor.x().unwrap_or(0),
            mon_y: monitor.y().unwrap_or(0),
            mon_w: monitor.width().unwrap_or(w),
            mon_h: monitor.height().unwrap_or(h),
        })
    }
}

#[cfg(not(any(windows, target_os = "macos")))]
mod shot {
    use super::Shot;

    pub fn capture(_max_width: u32) -> Result<Shot, String> {
        Err("Saker can't see the screen on Linux yet. Use Windows or a Mac for computer use.".into())
    }
}
