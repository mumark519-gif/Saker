//! The Saker desktop shell: one app for Saker Work and Saker Code, like Claude's desktop app.
//!
//! - The main window opens Saker Work (https://work.saker.llc). Saker Code opens from
//!   https://code.saker.llc in the same window, like Claude's desktop app loads claude.ai: the pages are
//!   always the newest version without reinstalling. Only Saker Code's site may call the app's commands
//!   (open folders on this computer, the terminal), see capabilities/code.json.
//! - Quick Entry: a small box over any app (Ctrl+Alt+Space, or Option+Space on macOS).
//! - Tray icon with New task, Quick Entry and Start at sign-in; closing the window
//!   keeps Saker running in the tray.
//! - saker:// links (saker://new?q=..., saker://code, saker://run/<id>), one instance only.
//! - Screenshots straight into a new task (Windows and macOS).

use std::sync::atomic::{AtomicBool, Ordering};
use tauri::{
    menu::{CheckMenuItem, Menu, MenuItem, PredefinedMenuItem},
    tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent},
    webview::NewWindowResponse,
    AppHandle, Emitter, Manager, Url, WebviewUrl, WebviewWindow, WebviewWindowBuilder, WindowEvent, Wry,
};

pub const WORK_HOME: &str = "https://work.saker.llc/#/";
#[cfg(target_os = "macos")]
pub const QUICK_SHORTCUT: &str = "alt+space";
#[cfg(not(target_os = "macos"))]
pub const QUICK_SHORTCUT: &str = "ctrl+alt+space";
#[cfg(target_os = "macos")]
const QUICK_SHORTCUT_LABEL: &str = "⌥Space";
#[cfg(not(target_os = "macos"))]
const QUICK_SHORTCUT_LABEL: &str = "Ctrl+Alt+Space";

static TOLD_ABOUT_TRAY: AtomicBool = AtomicBool::new(false);
/// Browser sign-ins in progress: each one's random state and when it started (10 minutes to finish).
/// More than one, because "Open the browser again" leaves the first tab open and either may be finished.
static SIGN_IN: std::sync::Mutex<Vec<(String, std::time::Instant)>> = std::sync::Mutex::new(Vec::new());
const SIGN_IN_TIME: std::time::Duration = std::time::Duration::from_secs(600);

/// Like Claude's desktop app: sign in (or sign up and confirm the account) in the browser, then come back.
fn start_browser_sign_in(app: &AppHandle) {
    let state = uuid::Uuid::new_v4().simple().to_string();
    if let Ok(mut g) = SIGN_IN.lock() {
        g.retain(|(_, at)| at.elapsed() < SIGN_IN_TIME);
        if g.len() >= 5 {
            g.remove(0);
        }
        g.push((state.clone(), std::time::Instant::now()));
    }
    open_in_browser(app, &format!("https://work.saker.llc/#/desktop-signin?state={state}"));
}

/// The browser handed back a one-time sign-in for this app (saker://auth?token=…&state=…).
fn finish_browser_sign_in(app: &AppHandle, token: &str, state: &str) {
    let ok = SIGN_IN
        .lock()
        .ok()
        .map(|mut g| {
            let known = g.iter().any(|(s, at)| s == state && at.elapsed() < SIGN_IN_TIME);
            if known {
                g.clear();
            }
            known
        })
        .unwrap_or(false);
    let clean = token.len() <= 4000 && token.chars().all(|c| c.is_ascii_alphanumeric() || "._-".contains(c));
    if !ok || !clean {
        show_main(app);
        notify(app, "Sign-in didn't finish", "Start again from Saker: Continue with your browser.");
        return;
    }
    open_page(app, Page::Work(format!("handoff?token={token}")));
}

pub const CODE_HOME: &str = "https://code.saker.llc";

fn code_url(path_and_query: &str) -> Option<Url> {
    let rest = if path_and_query.starts_with('/') { path_and_query.to_string() } else { format!("/{path_and_query}") };
    Url::parse(&format!("{CODE_HOME}{rest}")).ok()
}

/// Percent-encode text for a URL query value.
pub fn encode(text: &str) -> String {
    let mut out = String::with_capacity(text.len() * 3);
    for b in text.bytes() {
        match b {
            b'A'..=b'Z' | b'a'..=b'z' | b'0'..=b'9' | b'-' | b'_' | b'.' | b'~' => {
                out.push(b as char)
            }
            _ => out.push_str(&format!("%{b:02X}")),
        }
    }
    out
}

fn is_saker_host(host: &str) -> bool {
    host == "saker.llc"
        || host.ends_with(".saker.llc")
        || host == "tauri.localhost"
        || host == "localhost"
}

/// Sign-in and "connect your account" pop-ups stay inside the app, so they can finish and close.
fn looks_like_sign_in(url: &Url) -> bool {
    let host = url.host_str().unwrap_or("");
    let path = url.path().to_ascii_lowercase();
    let known = [
        "accounts.google.com",
        "github.com",
        "login.microsoftonline.com",
        "login.live.com",
        "appleid.apple.com",
    ];
    known
        .iter()
        .any(|h| host == *h || host.ends_with(&format!(".{h}")))
        || host.contains("paddle.com")
        || [
            "oauth",
            "authorize",
            "login",
            "signin",
            "sign-in",
            "consent",
            "auth",
        ]
        .iter()
        .any(|w| path.contains(w) || host.starts_with(&format!("{w}.")))
}

fn open_in_browser(app: &AppHandle, url: &str) {
    use tauri_plugin_opener::OpenerExt;
    let _ = app.opener().open_url(url, None::<&str>);
}

pub fn main_window(app: &AppHandle) -> Option<WebviewWindow> {
    app.get_webview_window("main")
}

pub fn show_main(app: &AppHandle) {
    if let Some(w) = main_window(app) {
        let _ = w.unminimize();
        let _ = w.show();
        let _ = w.set_focus();
    }
}

/// Show the main window at a page: a Saker Work address, or a Saker Code path (starting with "/").
pub fn open_page(app: &AppHandle, page: Page) {
    let url = match page {
        Page::Work(fragment) => Url::parse(&format!("https://work.saker.llc/#/{fragment}")).ok(),
        Page::Code(path) => code_url(&path),
    };
    if let (Some(w), Some(url)) = (main_window(app), url) {
        let _ = w.navigate(url);
    }
    show_main(app);
}

pub enum Page {
    /// The part after `#/` on work.saker.llc, e.g. "" (new task), "run/<id>", "?q=...".
    Work(String),
    /// A path on Saker Code, e.g. "/app".
    Code(String),
}

pub fn new_task(app: &AppHandle, text: &str) {
    let fragment = if text.trim().is_empty() {
        String::new()
    } else {
        format!("?q={}", encode(text.trim()))
    };
    open_page(app, Page::Work(fragment));
}

pub fn build_main_window(app: &AppHandle, start_hidden: bool) -> tauri::Result<WebviewWindow> {
    let nav_app = app.clone();
    let popup_app = app.clone();
    let home = Url::parse(WORK_HOME).expect("valid home url");
    let window = WebviewWindowBuilder::new(app, "main", WebviewUrl::External(home))
        .title("Saker")
        .inner_size(1360.0, 880.0)
        .min_inner_size(900.0, 620.0)
        .visible(!start_hidden)
        // Let the pages handle dropped files themselves (drag files into the message box).
        .disable_drag_drop_handler()
        .initialization_script(format!(
            "window.__SAKER_DESKTOP__ = {{ version: {:?}, platform: {:?} }};",
            app.package_info().version.to_string(),
            std::env::consts::OS
        ))
        .on_navigation(move |url| {
            // saker:// links from Saker Work's pages (e.g. Settings → Your computer → Link this computer).
            if url.scheme() == "saker" {
                let app = nav_app.clone();
                let link = url.to_string();
                tauri::async_runtime::spawn(async move { handle_link(&app, &link) });
                return false;
            }
            true
        })
        .on_new_window(move |url, _features| {
            let host = url.host_str().unwrap_or("").to_string();
            if is_saker_host(&host) || looks_like_sign_in(&url) {
                NewWindowResponse::Allow
            } else {
                // Ordinary links (docs, sources, sites Saker built) open in the default browser.
                open_in_browser(&popup_app, url.as_str());
                NewWindowResponse::Deny
            }
        })
        .build()?;

    let close_app = app.clone();
    window.on_window_event(move |event| {
        if let WindowEvent::CloseRequested { api, .. } = event {
            // Like Claude: closing the window keeps Saker ready in the tray.
            api.prevent_close();
            if let Some(w) = main_window(&close_app) {
                let _ = w.hide();
            }
            if !TOLD_ABOUT_TRAY.swap(true, Ordering::SeqCst)
                && first_time(&close_app, "told-about-tray")
            {
                notify(
                    &close_app,
                    "Saker is still running",
                    &format!("Open it from the tray, or press {QUICK_SHORTCUT_LABEL} in any app."),
                );
            }
        }
    });
    Ok(window)
}

pub fn build_quick_window(app: &AppHandle) -> tauri::Result<WebviewWindow> {
    let window =
        WebviewWindowBuilder::new(app, "quick", WebviewUrl::App("quick-entry.html".into()))
            .title("Saker Quick Entry")
            .inner_size(720.0, 116.0)
            .resizable(false)
            .decorations(false)
            .shadow(true)
            .always_on_top(true)
            .skip_taskbar(true)
            .visible(false)
            .center()
            .build()?;
    let quick = window.clone();
    window.on_window_event(move |event| {
        if let WindowEvent::Focused(false) = event {
            let _ = quick.hide();
        }
    });
    Ok(window)
}

pub fn toggle_quick(app: &AppHandle) {
    if let Some(q) = app.get_webview_window("quick") {
        if q.is_visible().unwrap_or(false) {
            let _ = q.hide();
        } else {
            let _ = q.center();
            let _ = q.show();
            let _ = q.set_focus();
            let _ = q.eval("window.sakerQuickOpened && window.sakerQuickOpened()");
        }
    }
}

/// True the first time this is asked for `key` on this computer.
fn first_time(app: &AppHandle, key: &str) -> bool {
    let Ok(dir) = app.path().app_config_dir() else {
        return true;
    };
    let marker = dir.join(format!("{key}.flag"));
    if marker.exists() {
        return false;
    }
    let _ = std::fs::create_dir_all(&dir);
    let _ = std::fs::write(marker, b"1");
    true
}

pub fn notify(app: &AppHandle, title: &str, body: &str) {
    use tauri_plugin_notification::NotificationExt;
    let _ = app.notification().builder().title(title).body(body).show();
}

/// Inside the Microsoft Store package, Windows manages "start at sign-in" in Settings → Apps → Startup.
fn is_store_package() -> bool {
    std::env::current_exe()
        .map(|p| {
            p.to_string_lossy()
                .to_ascii_lowercase()
                .contains("\\windowsapps\\")
        })
        .unwrap_or(false)
}

fn autostart_enabled(app: &AppHandle) -> bool {
    use tauri_plugin_autostart::ManagerExt;
    !is_store_package() && app.autolaunch().is_enabled().unwrap_or(false)
}

fn toggle_autostart(app: &AppHandle) -> bool {
    use tauri_plugin_autostart::ManagerExt;
    if is_store_package() {
        open_in_browser(app, "ms-settings:startupapps");
        return false;
    }
    let launcher = app.autolaunch();
    if launcher.is_enabled().unwrap_or(false) {
        let _ = launcher.disable();
    } else {
        let _ = launcher.enable();
    }
    launcher.is_enabled().unwrap_or(false)
}

pub fn build_tray(app: &AppHandle) -> tauri::Result<()> {
    let open = MenuItem::with_id(app, "open", "Open Saker", true, None::<&str>)?;
    let new = MenuItem::with_id(app, "new", "New task", true, None::<&str>)?;
    let quick = MenuItem::with_id(
        app,
        "quick",
        format!("Quick Entry ({QUICK_SHORTCUT_LABEL})"),
        true,
        None::<&str>,
    )?;
    let screenshot = MenuItem::with_id(
        app,
        "screenshot",
        "Screenshot into a new task",
        cfg!(not(target_os = "linux")),
        None::<&str>,
    )?;
    let autostart = CheckMenuItem::with_id(
        app,
        "autostart",
        if is_store_package() {
            "Start at sign-in…"
        } else {
            "Start Saker when you sign in"
        },
        true,
        autostart_enabled(app),
        None::<&str>,
    )?;
    let computer = CheckMenuItem::with_id(
        app,
        "computer",
        "Let Saker use this computer",
        cfg!(not(target_os = "linux")),
        crate::pc(app).is_on(),
        None::<&str>,
    )?;
    let computer_stop = MenuItem::with_id(app, "computer-stop", "Stop Saker now (Ctrl+Alt+Esc)", true, None::<&str>)?;
    let computer_unlink = MenuItem::with_id(app, "computer-unlink", "Unlink this computer", true, None::<&str>)?;
    let check = MenuItem::with_id(app, "check-update", "Check for updates…", true, None::<&str>)?;
    let quit = MenuItem::with_id(app, "quit", "Quit Saker", true, None::<&str>)?;
    let menu = Menu::with_items(
        app,
        &[
            &open,
            &new,
            &quick,
            &screenshot,
            &PredefinedMenuItem::separator(app)?,
            &computer,
            &computer_stop,
            &computer_unlink,
            &PredefinedMenuItem::separator(app)?,
            &autostart,
            &check,
            &PredefinedMenuItem::separator(app)?,
            &quit,
        ],
    )?;

    let autostart_item = autostart.clone();
    let computer_item = computer.clone();
    {
        // Keep the check mark right when computer use is stopped or linked from elsewhere.
        let item = computer.clone();
        app.manage(ComputerMenuItem(item));
    }
    let mut tray = TrayIconBuilder::<Wry>::with_id("saker")
        .tooltip("Saker")
        .menu(&menu)
        .show_menu_on_left_click(false)
        .on_menu_event(move |app, event| match event.id().as_ref() {
            "open" => show_main(app),
            "new" => new_task(app, ""),
            "quick" => toggle_quick(app),
            "screenshot" => {
                let app = app.clone();
                tauri::async_runtime::spawn(async move {
                    if let Err(e) = crate::capture::screenshot_to_task(&app).await {
                        notify(&app, "Couldn't take a screenshot", &e);
                    }
                });
            }
            "autostart" => {
                let on = toggle_autostart(app);
                let _ = autostart_item.set_checked(on);
            }
            "computer" => {
                let pc = crate::pc(app);
                if pc.is_linked() {
                    pc.set_on(!pc.is_on());
                } else {
                    // Not linked yet: Settings → Your computer links it in one click.
                    open_page(app, Page::Work("settings/computer".into()));
                }
                let _ = computer_item.set_checked(pc.is_on());
            }
            "computer-stop" => crate::pc(app).stop(),
            "computer-unlink" => crate::pc(app).unlink(),
            "check-update" => crate::update::check_now(app),
            "quit" => app.exit(0),
            _ => {}
        })
        .on_tray_icon_event(|tray, event| {
            if let TrayIconEvent::Click {
                button: MouseButton::Left,
                button_state: MouseButtonState::Up,
                ..
            } = event
            {
                show_main(tray.app_handle());
            }
        });
    if let Some(icon) = app.default_window_icon() {
        tray = tray.icon(icon.clone());
    }
    tray.build(app)?;
    Ok(())
}

/// saker://new?q=..., saker://task?q=..., saker://code[/path], saker://run/<id>, saker://open
pub fn handle_link(app: &AppHandle, link: &str) {
    let Ok(url) = Url::parse(link) else { return };
    if url.scheme() != "saker" {
        return;
    }
    let host = url.host_str().unwrap_or("");
    let q = url
        .query_pairs()
        .find(|(k, _)| k == "q")
        .map(|(_, v)| v.into_owned())
        .unwrap_or_default();
    match host {
        "new" | "task" => new_task(app, &q),
        "code" => open_page(
            app,
            Page::Code(if url.path().is_empty() || url.path() == "/" {
                "/app".into()
            } else {
                url.path().into()
            }),
        ),
        "run" => {
            let id: String = url
                .path()
                .trim_matches('/')
                .chars()
                .filter(|c| c.is_ascii_hexdigit())
                .take(32)
                .collect();
            open_page(
                app,
                Page::Work(if id.len() == 32 {
                    format!("run/{id}")
                } else {
                    String::new()
                }),
            );
        }
        "quick" => toggle_quick(app),
        "signin" => start_browser_sign_in(app),
        "auth" => {
            let get = |name: &str| url.query_pairs().find(|(k, _)| k == name).map(|(_, v)| v.into_owned()).unwrap_or_default();
            finish_browser_sign_in(app, &get("token"), &get("state"));
        }
        "computer-link" => {
            if let Some(code) = url.query_pairs().find(|(k, _)| k == "code").map(|(_, v)| v.into_owned()) {
                confirm_computer_link(app, code);
            }
        }
        "app" => {
            let get = |name: &str| url.query_pairs().find(|(k, _)| k == name).map(|(_, v)| v.into_owned());
            if let Some(page) = get("url") {
                open_app_window(app, &page, &get("title").unwrap_or_default());
            }
        }
        _ => show_main(app),
    }
}

/// A computer-link can come from any web page or message, so the person says yes in the app before this computer
/// is linked to an account that can see the screen and use the mouse and keyboard.
fn confirm_computer_link(app: &AppHandle, code: String) {
    use tauri_plugin_dialog::{DialogExt, MessageDialogButtons, MessageDialogKind};
    show_main(app);
    let handle = app.clone();
    app.dialog()
        .message(
            "Only link it if you just chose \"Link this computer\" in your own Saker settings.\n\n\
             Once linked, that Saker account can see this screen and use the mouse and keyboard in tasks. \
             You can stop it any time with Ctrl+Alt+Esc or from the tray.",
        )
        .title("Link this computer to Saker?")
        .kind(MessageDialogKind::Warning)
        .buttons(MessageDialogButtons::OkCancelCustom("Link this computer".into(), "Cancel".into()))
        .show(move |yes| {
            if yes {
                crate::pc(&handle).link(&code);
            }
        });
}

/// The address of a shared Saker page's app shell, if `link` is one (https://work.saker.llc/api/v1/public/pages/<token>/app).
pub fn app_page_token(link: &str) -> Option<String> {
    let url = Url::parse(link).ok()?;
    if url.scheme() != "https" || url.host_str() != Url::parse(WORK_HOME).ok()?.host_str() {
        return None;
    }
    let token = url.path().strip_prefix("/api/v1/public/pages/")?.strip_suffix("/app")?;
    let ok = !token.is_empty()
        && token.len() <= 128
        && token.chars().all(|c| c.is_ascii_alphanumeric() || "._~-".contains(c));
    ok.then(|| token.to_string())
}

/// Opens a shared page as its own app window (Saker Work → a page → Install as app). One window per page.
pub fn open_app_window(app: &AppHandle, link: &str, title: &str) {
    let Some(token) = app_page_token(link) else { return };
    let label = format!("app-{}", token.chars().filter(|c| c.is_ascii_alphanumeric()).take(40).collect::<String>());
    if let Some(w) = app.get_webview_window(&label) {
        let _ = w.unminimize();
        let _ = w.show();
        let _ = w.set_focus();
        return;
    }
    let Ok(url) = Url::parse(link) else { return };
    let popup_app = app.clone();
    let _ = WebviewWindowBuilder::new(app, &label, WebviewUrl::External(url))
        .title(match title.trim() {
            "" => "Saker page".to_string(),
            t => t.chars().take(80).collect(),
        })
        .inner_size(1180.0, 800.0)
        .min_inner_size(420.0, 360.0)
        .on_new_window(move |url, _features| {
            open_in_browser(&popup_app, url.as_str());
            NewWindowResponse::Deny
        })
        .build();
}

#[tauri::command]
pub fn quick_submit(app: AppHandle, text: String, target: Option<String>) {
    if let Some(q) = app.get_webview_window("quick") {
        let _ = q.hide();
    }
    if target.as_deref() == Some("code") {
        let q = text.trim();
        let path = if q.is_empty() { "/app/chat".to_string() } else { format!("/app/chat?q={}", encode(q)) };
        open_page(&app, Page::Code(path));
    } else {
        new_task(&app, &text);
    }
}

#[tauri::command]
pub fn quick_hide(app: AppHandle) {
    if let Some(q) = app.get_webview_window("quick") {
        let _ = q.hide();
    }
}

#[tauri::command]
pub async fn quick_screenshot(app: AppHandle) -> Result<(), String> {
    crate::capture::screenshot_to_task(&app).await
}

/// The tray's "Let Saker use this computer" check mark, so computer use can keep it up to date.
pub struct ComputerMenuItem(pub CheckMenuItem<Wry>);

/// The small always-on-top bar shown while Saker uses the computer, with a Stop button.
pub fn build_computer_bar(app: &AppHandle) -> tauri::Result<WebviewWindow> {
    WebviewWindowBuilder::new(app, "pcbar", WebviewUrl::App("pc-bar.html".into()))
        .title("Saker is using your computer")
        .inner_size(440.0, 44.0)
        .resizable(false)
        .decorations(false)
        .transparent(true)
        .always_on_top(true)
        .skip_taskbar(true)
        .focused(false)
        .shadow(false)
        .visible(false)
        .build()
}

/// Shows the bar at the top centre of the main screen, without taking focus from the app Saker is using.
pub fn show_computer_bar(app: &AppHandle, text: &str) {
    if let Some(bar) = app.get_webview_window("pcbar") {
        if !bar.is_visible().unwrap_or(false) {
            if let Ok(Some(m)) = bar.primary_monitor() {
                let scale = m.scale_factor();
                let width = (m.size().width as f64 / scale) as i32;
                let x = m.position().x as f64 / scale + ((width - 440) / 2) as f64;
                let _ = bar.set_position(tauri::LogicalPosition::new(x, m.position().y as f64 / scale + 12.0));
            }
            let _ = bar.show();
        }
        let _ = bar.emit("pc-status", text.to_string());
    }
}

pub fn hide_computer_bar(app: &AppHandle) {
    if let Some(bar) = app.get_webview_window("pcbar") {
        let _ = bar.hide();
    }
}

#[tauri::command]
pub fn pc_stop(app: AppHandle) {
    crate::pc(&app).stop();
}

#[cfg(test)]
mod app_window_tests {
    use super::app_page_token;

    #[test]
    fn only_shared_page_shells_open_as_apps() {
        assert_eq!(app_page_token("https://work.saker.llc/api/v1/public/pages/abcDEF123_-xyz456/app").as_deref(), Some("abcDEF123_-xyz456"));
        assert_eq!(app_page_token("https://evil.example/api/v1/public/pages/abc/app"), None);
        assert_eq!(app_page_token("http://work.saker.llc/api/v1/public/pages/abc/app"), None);
        assert_eq!(app_page_token("https://work.saker.llc/api/v1/runs/abc"), None);
        assert_eq!(app_page_token("https://work.saker.llc/api/v1/public/pages/a%2Fb/app"), None);
    }
}
