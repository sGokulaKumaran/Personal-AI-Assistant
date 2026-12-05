//! Multi-window management, async WebView2 creation, and 3-tier HUD sizing.

use tauri::{
    AppHandle, LogicalPosition, LogicalSize, Manager, PhysicalPosition, PhysicalSize, WebviewUrl,
    WebviewWindow, WebviewWindowBuilder, Window,
};

use crate::sidecar::{shutdown_sidecar, SharedSidecar, WsConfig};

#[tauri::command]
pub fn get_ws_config(window: Window, state: tauri::State<'_, SharedSidecar>) -> Result<WsConfig, String> {
    let role = window.label().to_string();
    let guard = state.lock().map_err(|_| "Sidecar mutex poisoned".to_string())?;
    let token = guard
        .tokens
        .get(&role)
        .cloned()
        .ok_or_else(|| format!("No WS token assigned for window '{role}'"))?;
    Ok(WsConfig {
        port: guard.port,
        token,
        role,
        error: guard.last_error.clone(),
    })
}

#[tauri::command]
pub fn set_hud_tier(app: AppHandle, tier: String) -> Result<(), String> {
    let win = app
        .get_webview_window("hud")
        .ok_or_else(|| "HUD window not found".to_string())?;
    let monitor = win
        .current_monitor()
        .map_err(|e| e.to_string())?
        .ok_or_else(|| "No active monitor".to_string())?;

    let scale = monitor.scale_factor();
    let mon_size = monitor.size();
    let mon_pos = monitor.position();
    let logical_w = (mon_size.width as f64 / scale) as i32;
    let logical_h = (mon_size.height as f64 / scale) as i32;
    let base_x = (mon_pos.x as f64 / scale) as i32;
    let base_y = (mon_pos.y as f64 / scale) as i32;

    match tier.as_str() {
        "idle" => {
            let _ = win.set_ignore_cursor_events(false);
            let _ = win.set_skip_taskbar(true);
            let _ = win.set_size(LogicalSize::new(96.0, 96.0));
            let x = base_x + logical_w - 120;
            let y = base_y + (logical_h / 2) - 48;
            let _ = win.set_position(LogicalPosition::new(x as f64, y as f64));
        }
        "hud" => {
            let _ = win.set_ignore_cursor_events(false);
            let _ = win.set_skip_taskbar(false);
            let w = 740.0;
            let h = 580.0;
            let _ = win.set_size(LogicalSize::new(w, h));
            let x = base_x + (logical_w - w as i32) / 2;
            let y = base_y + 42;
            let _ = win.set_position(LogicalPosition::new(x as f64, y as f64));
            let _ = win.show();
            let _ = win.set_focus();
        }
        "fullhud" => {
            let _ = win.set_ignore_cursor_events(false);
            let _ = win.set_skip_taskbar(false);
            let _ = win.set_position(PhysicalPosition::new(mon_pos.x, mon_pos.y));
            let _ = win.set_size(PhysicalSize::new(mon_size.width, mon_size.height));
            let _ = win.show();
            let _ = win.set_focus();
        }
        _ => return Err(format!("Unknown HUD tier '{tier}'")),
    }
    Ok(())
}

#[tauri::command]
pub fn set_hud_clickthrough(app: AppHandle, ignore: bool) -> Result<(), String> {
    if let Some(win) = app.get_webview_window("hud") {
        win.set_ignore_cursor_events(ignore).map_err(|e| e.to_string())?;
    }
    Ok(())
}

/// Async command so WebView2 COM/STA creation never deadlocks the Windows UI thread.
#[tauri::command]
pub async fn open_window(app: AppHandle, label: String) -> Result<(), String> {
    let win = ensure_window(&app, &label)?;
    let _ = win.show();
    let _ = win.unminimize();
    let _ = win.set_focus();
    Ok(())
}

#[tauri::command]
pub fn close_window(app: AppHandle, label: String) -> Result<(), String> {
    if label == "hud" {
        return set_hud_tier(app, "idle".to_string());
    }
    if let Some(win) = app.get_webview_window(&label) {
        let _ = win.hide();
    }
    Ok(())
}

#[tauri::command]
pub async fn quit_app(app: AppHandle, state: tauri::State<'_, SharedSidecar>) -> Result<(), String> {
    let st = state.inner().clone();
    let _ = tokio::task::spawn_blocking(move || shutdown_sidecar(&st)).await;
    app.exit(0);
    Ok(())
}

pub fn ensure_window(app: &AppHandle, label: &str) -> Result<WebviewWindow, String> {
    if let Some(existing) = app.get_webview_window(label) {
        return Ok(existing);
    }

    let url = WebviewUrl::App(format!("/?window={label}").into());
    let builder = WebviewWindowBuilder::new(app, label, url)
        .decorations(false)
        .transparent(true)
        .shadow(false);

    let win = match label {
        "workshop" => builder
            .title("John Wick // Stark Workshop")
            .inner_size(1180.0, 760.0)
            .center()
            .build(),
        "gate" => builder
            .title("CONTINENTAL SECURITY PROTOCOL")
            .inner_size(560.0, 420.0)
            .always_on_top(true)
            .closable(false)
            .center()
            .build(),
        "alert" => builder
            .title("John Wick // Schedule Alert")
            .inner_size(440.0, 240.0)
            .always_on_top(true)
            .skip_taskbar(true)
            .build(),
        "boot" => builder
            .title("John Wick // System Boot")
            .inner_size(900.0, 620.0)
            .center()
            .build(),
        _ => return Err(format!("Unsupported window label '{label}'")),
    };

    win.map_err(|e| format!("Failed creating window '{label}': {e}"))
}
