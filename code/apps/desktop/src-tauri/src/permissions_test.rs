//! Runs each app command through Tauri's own permission check, with the app's real capability files.
//! Saker Code loads from the web, so a missing grant only shows up in the installed app.

use tauri::ipc::{CallbackFn, InvokeBody};
use tauri::test::{get_ipc_response, mock_builder, MockRuntime, INVOKE_KEY};
use tauri::webview::InvokeRequest;
use tauri::{App, WebviewWindowBuilder};

const CODE: &str = "https://code.saker.llc/app/ide/abc?file=src%2Fa.ts#L3";
const WORK: &str = "https://work.saker.llc/";
const OTHER: &str = "https://code.saker.llc.example.com/app";
#[cfg(not(windows))]
const BUNDLED: &str = "tauri://localhost/index.html";
#[cfg(windows)]
const BUNDLED: &str = "http://tauri.localhost/index.html";

/// The commands registered in lib.rs.
fn registered() -> Vec<String> {
    let src = include_str!("lib.rs");
    let list = src.split("generate_handler![").nth(1).unwrap().split(']').next().unwrap();
    list.split(',').map(|c| c.trim().rsplit("::").next().unwrap().to_string()).filter(|c| !c.is_empty()).collect()
}

fn app() -> App<MockRuntime> {
    mock_builder()
        // Stands in for every command: reaching it means the permission check let the call through.
        .invoke_handler(|invoke| {
            invoke.resolver.resolve("reached");
            true
        })
        .build(tauri::generate_context!())
        .unwrap()
}

fn allowed(app: &App<MockRuntime>, window: &str, url: &str) -> Vec<String> {
    let w = WebviewWindowBuilder::new(app, window, Default::default()).build().unwrap();
    registered()
        .into_iter()
        .filter(|cmd| {
            get_ipc_response(
                &w,
                InvokeRequest {
                    cmd: cmd.clone(),
                    callback: CallbackFn(0),
                    error: CallbackFn(1),
                    url: url.parse().unwrap(),
                    body: InvokeBody::default(),
                    headers: Default::default(),
                    invoke_key: INVOKE_KEY.to_string(),
                },
            )
            .is_ok()
        })
        .collect()
}

#[test]
fn saker_code_may_use_what_the_editor_needs() {
    let not_for_the_web = ["set_workspace_root", "list_workspace", "read_workspace_file", "write_workspace_file",
        "quick_submit", "quick_hide", "quick_screenshot", "pc_stop"];
    let want: Vec<String> = registered().into_iter().filter(|c| !not_for_the_web.contains(&c.as_str())).collect();
    assert!(want.contains(&"connect_folder".to_string()));
    assert_eq!(allowed(&app(), "main", CODE), want);
}

#[test]
fn other_sites_get_no_commands() {
    assert_eq!(allowed(&app(), "main", WORK), Vec::<String>::new());
    assert_eq!(allowed(&app(), "main", OTHER), Vec::<String>::new());
    assert_eq!(allowed(&app(), "popup", CODE), Vec::<String>::new());
}

#[test]
fn small_windows_get_only_their_own() {
    assert_eq!(allowed(&app(), "quick", BUNDLED), ["quick_submit", "quick_hide", "quick_screenshot"]);
    assert_eq!(allowed(&app(), "pcbar", BUNDLED), ["pc_stop"]);
}
