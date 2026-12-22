/// Every command in src/lib.rs's `generate_handler!`. Naming them here gives each one a permission
/// (`allow-connect-folder`, …) that a capability file must grant. Without that, Saker Code, which loads
/// from https://code.saker.llc, is refused all of them. src/permissions_test.rs checks the grants.
const COMMANDS: &[&str] = &[
    "set_workspace_root",
    "list_workspace",
    "read_workspace_file",
    "write_workspace_file",
    "pty_open",
    "pty_write",
    "pty_resize",
    "pty_close",
    "connect_folder",
    "connected_folders",
    "disconnect_folder",
    "tool_find",
    "tool_start",
    "tool_send",
    "tool_stop",
    "tool_stop_all",
    "watch_folder",
    "unwatch_folder",
    "update_status",
    "open_update",
    "quick_submit",
    "quick_hide",
    "quick_screenshot",
    "pc_stop",
];

fn main() {
    tauri_build::try_build(
        tauri_build::Attributes::new().app_manifest(tauri_build::AppManifest::new().commands(COMMANDS)),
    )
    .expect("failed to run tauri-build");
}
