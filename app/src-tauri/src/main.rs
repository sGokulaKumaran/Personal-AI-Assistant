#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod sidecar;
mod tray;
mod windows;

use std::sync::{Arc, Mutex};

use tauri::{Emitter, Manager, RunEvent, WindowEvent};
use tauri_plugin_autostart::MacosLauncher;
use tauri_plugin_global_shortcut::{Code, GlobalShortcutExt, Modifiers, Shortcut, ShortcutState};

use crate::sidecar::{shutdown_sidecar, spawn_sidecar, SharedSidecar, SidecarState};
use crate::tray::setup_tray;
use crate::windows::{close_window, get_ws_config, open_window, quit_app, set_hud_clickthrough, set_hud_tier};

fn main() {
    let sidecar_state: SharedSidecar = Arc::new(Mutex::new(SidecarState::new()));

    let state_for_setup = sidecar_state.clone();
    let state_for_exit = sidecar_state.clone();

    let app = tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            let _ = set_hud_tier(app.clone(), "hud".to_string());
            let _ = app.emit("hud-tier", "hud");
        }))
        .plugin(tauri_plugin_autostart::init(
            MacosLauncher::LaunchAgent,
            None,
        ))
        .plugin(
            tauri_plugin_global_shortcut::Builder::new()
                .with_handler(|app, _shortcut, event| {
                    if event.state() == ShortcutState::Pressed {
                        let _ = set_hud_tier(app.clone(), "hud".to_string());
                        let _ = app.emit("hud-summon-listen", ());
                    }
                })
                .build(),
        )
        .manage(sidecar_state)
        .invoke_handler(tauri::generate_handler![
            get_ws_config,
            set_hud_tier,
            set_hud_clickthrough,
            open_window,
            close_window,
            quit_app
        ])
        .setup(move |app| {
            let handle = app.handle().clone();
            let st_bg = state_for_setup.clone();
            // Spawn sidecar on a background thread so the UI never freezes during boot
            std::thread::spawn(move || {
                let _ = spawn_sidecar(&handle, &st_bg);
            });

            let handle_tray = app.handle().clone();
            let _ = setup_tray(&handle_tray, state_for_setup.clone());
            // Start visibly in HUD mode so first launch is immediately clear
            let _ = set_hud_tier(handle_tray.clone(), "hud".to_string());

            let shortcut = Shortcut::new(Some(Modifiers::CONTROL | Modifiers::ALT), Code::KeyW);
            let _ = app.global_shortcut().register(shortcut);

            Ok(())
        })
        .on_window_event(|window, event| {
            if let WindowEvent::CloseRequested { api, .. } = event {
                let label = window.label().to_string();
                api.prevent_close();
                if label == "hud" {
                    let _ = set_hud_tier(window.app_handle().clone(), "idle".to_string());
                    let _ = window.app_handle().emit("hud-tier", "idle");
                } else if label != "gate" {
                    let _ = window.hide();
                }
            }
        })
        .build(tauri::generate_context!())
        .expect("Failed building John Wick Tauri application");

    app.run(move |_app_handle, event| {
        if let RunEvent::Exit = event {
            shutdown_sidecar(&state_for_exit);
        }
    });
}
