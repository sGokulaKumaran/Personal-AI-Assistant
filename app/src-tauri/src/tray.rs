//! System tray menu & async-dispatched actions for John Wick v2.

use tauri::menu::{Menu, MenuItem, PredefinedMenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::{AppHandle, Emitter};

use crate::sidecar::{shutdown_sidecar, SharedSidecar};
use crate::windows::{ensure_window, set_hud_tier};

pub fn setup_tray(app: &AppHandle, state: SharedSidecar) -> Result<(), String> {
    let summon = MenuItem::with_id(app, "summon", "Summon JARVIS HUD", true, None::<&str>)
        .map_err(|e| e.to_string())?;
    let fullhud = MenuItem::with_id(app, "fullhud", "Full-Screen Holographic HUD", true, None::<&str>)
        .map_err(|e| e.to_string())?;
    let bg_mode = MenuItem::with_id(app, "bg_mode", "Toggle Sentinel / Stealth Mode", true, None::<&str>)
        .map_err(|e| e.to_string())?;
    let workshop = MenuItem::with_id(app, "workshop", "Stark Workshop (Settings)", true, None::<&str>)
        .map_err(|e| e.to_string())?;
    let boot = MenuItem::with_id(app, "boot", "System Boot & Calibration", true, None::<&str>)
        .map_err(|e| e.to_string())?;
    let lockdown = MenuItem::with_id(app, "lockdown", "Toggle Excommunicado Lockdown", true, None::<&str>)
        .map_err(|e| e.to_string())?;
    let quit = MenuItem::with_id(app, "quit", "Quit John Wick", true, None::<&str>)
        .map_err(|e| e.to_string())?;

    let sep1 = PredefinedMenuItem::separator(app).map_err(|e| e.to_string())?;
    let sep2 = PredefinedMenuItem::separator(app).map_err(|e| e.to_string())?;

    let menu = Menu::with_items(
        app,
        &[&summon, &fullhud, &bg_mode, &sep1, &workshop, &boot, &lockdown, &sep2, &quit],
    )
    .map_err(|e| e.to_string())?;

    let icon = app
        .default_window_icon()
        .cloned()
        .ok_or_else(|| "Missing default icon".to_string())?;

    TrayIconBuilder::new()
        .icon(icon)
        .tooltip("John Wick — JARVIS HUD")
        .menu(&menu)
        .on_menu_event(move |app_handle, event| match event.id.as_ref() {
            "summon" => {
                let _ = set_hud_tier(app_handle.clone(), "hud".to_string());
                let _ = app_handle.emit("hud-tier", "hud");
            }
            "fullhud" => {
                let _ = set_hud_tier(app_handle.clone(), "fullhud".to_string());
                let _ = app_handle.emit("hud-tier", "fullhud");
            }
            "bg_mode" => {
                let _ = app_handle.emit("toggle-bg-mode", ());
            }
            "workshop" => {
                let ah = app_handle.clone();
                tauri::async_runtime::spawn(async move {
                    if let Ok(w) = ensure_window(&ah, "workshop") {
                        let _ = w.show();
                        let _ = w.unminimize();
                        let _ = w.set_focus();
                    }
                });
            }
            "boot" => {
                let ah = app_handle.clone();
                tauri::async_runtime::spawn(async move {
                    if let Ok(w) = ensure_window(&ah, "boot") {
                        let _ = w.show();
                        let _ = w.unminimize();
                        let _ = w.set_focus();
                    }
                });
            }
            "lockdown" => {
                let _ = app_handle.emit("toggle-lockdown", ());
            }
            "quit" => {
                let st = state.clone();
                let ah = app_handle.clone();
                std::thread::spawn(move || {
                    shutdown_sidecar(&st);
                    ah.exit(0);
                });
            }
            _ => {}
        })
        .on_tray_icon_event(|tray, event| {
            if let TrayIconEvent::Click {
                button: MouseButton::Left,
                button_state: MouseButtonState::Up,
                ..
            } = event
            {
                let app = tray.app_handle();
                let _ = set_hud_tier(app.clone(), "hud".to_string());
                let _ = app.emit("hud-tier", "hud");
            }
        })
        .build(app)
        .map_err(|e| e.to_string())?;

    Ok(())
}
