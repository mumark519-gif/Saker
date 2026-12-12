//! Screenshot into a new task: capture the screen the pointer is on, put it on the clipboard,
//! and open a new Saker task so it can be pasted (Ctrl+V) into the message box.

use tauri::AppHandle;

#[cfg(any(windows, target_os = "macos"))]
pub async fn screenshot_to_task(app: &AppHandle) -> Result<(), String> {
    use tauri::Manager;
    // Get Saker's own windows out of the picture first.
    for label in ["quick", "main"] {
        if let Some(w) = app.get_webview_window(label) {
            let _ = w.hide();
        }
    }
    tokio_sleep(350).await;

    let image = tauri::async_runtime::spawn_blocking(|| -> Result<(u32, u32, Vec<u8>), String> {
        let monitors = xcap::Monitor::all().map_err(|e| e.to_string())?;
        let monitor = monitors
            .iter()
            .find(|m| m.is_primary().unwrap_or(false))
            .or_else(|| monitors.first())
            .ok_or("No screen found")?;
        let shot = monitor.capture_image().map_err(|e| e.to_string())?;
        Ok((shot.width(), shot.height(), shot.into_raw()))
    })
    .await
    .map_err(|e| e.to_string())??;

    let (width, height, bytes) = image;
    tauri::async_runtime::spawn_blocking(move || -> Result<(), String> {
        let mut clipboard = arboard::Clipboard::new().map_err(|e| e.to_string())?;
        clipboard
            .set_image(arboard::ImageData {
                width: width as usize,
                height: height as usize,
                bytes: bytes.into(),
            })
            .map_err(|e| e.to_string())
    })
    .await
    .map_err(|e| e.to_string())??;

    crate::shell::new_task(app, "");
    crate::shell::notify(
        app,
        "Screenshot copied",
        "Press Ctrl+V in the message box to add it to your task.",
    );
    Ok(())
}

#[cfg(not(any(windows, target_os = "macos")))]
pub async fn screenshot_to_task(_app: &AppHandle) -> Result<(), String> {
    Err("Screenshots aren't available on Linux yet. Use your system's screenshot tool, then paste it into Saker.".into())
}

#[cfg(any(windows, target_os = "macos"))]
async fn tokio_sleep(ms: u64) {
    let _ = tauri::async_runtime::spawn_blocking(move || {
        std::thread::sleep(std::time::Duration::from_millis(ms))
    })
    .await;
}
