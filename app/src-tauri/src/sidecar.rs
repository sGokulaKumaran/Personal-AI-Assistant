//! Windows Job Object supervised Python sidecar manager.

use std::collections::HashMap;
use std::io::{BufRead, BufReader, Read, Write};
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use futures_util::{SinkExt, StreamExt};
use rand::RngCore;
use serde::{Deserialize, Serialize};
use tauri::{AppHandle, Emitter, Manager};
use tokio_tungstenite::tungstenite::client::IntoClientRequest;
use tokio_tungstenite::tungstenite::http::HeaderValue;
use tokio_tungstenite::tungstenite::Message;

#[cfg(windows)]
use std::os::windows::io::AsRawHandle;
#[cfg(windows)]
use std::os::windows::process::CommandExt;
#[cfg(windows)]
use windows::Win32::Foundation::{CloseHandle, HANDLE};
#[cfg(windows)]
use windows::Win32::System::JobObjects::{
    AssignProcessToJobObject, CreateJobObjectW, JobObjectExtendedLimitInformation,
    SetInformationJobObject, JOBOBJECT_EXTENDED_LIMIT_INFORMATION,
    JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
};

#[cfg(windows)]
const CREATE_NO_WINDOW: u32 = 0x0800_0000;

#[derive(Clone, Serialize, Deserialize)]
pub struct WsConfig {
    pub port: u16,
    pub token: String,
    pub role: String,
    pub error: Option<String>,
}

#[cfg(windows)]
struct JobGuard(HANDLE);

#[cfg(windows)]
unsafe impl Send for JobGuard {}
#[cfg(windows)]
unsafe impl Sync for JobGuard {}

#[cfg(windows)]
impl Drop for JobGuard {
    fn drop(&mut self) {
        unsafe {
            let _ = CloseHandle(self.0);
        }
    }
}

pub struct SidecarState {
    pub port: u16,
    pub tokens: HashMap<String, String>,
    pub child: Option<Child>,
    pub shutting_down: bool,
    pub restart_attempts: u32,
    pub last_error: Option<String>,
    #[cfg(windows)]
    _job: Option<JobGuard>,
}

pub type SharedSidecar = Arc<Mutex<SidecarState>>;

impl SidecarState {
    pub fn new() -> Self {
        Self {
            port: 0,
            tokens: generate_role_tokens(),
            child: None,
            shutting_down: false,
            restart_attempts: 0,
            last_error: None,
            #[cfg(windows)]
            _job: None,
        }
    }
}

fn random_hex_token() -> String {
    let mut bytes = [0u8; 32];
    rand::thread_rng().fill_bytes(&mut bytes);
    bytes.iter().map(|b| format!("{:02x}", b)).collect()
}

pub fn generate_role_tokens() -> HashMap<String, String> {
    let mut map = HashMap::new();
    for role in ["hud", "workshop", "gate", "alert", "boot"] {
        map.insert(role.to_string(), random_hex_token());
    }
    map
}

fn find_dev_root() -> Option<PathBuf> {
    let mut cur = std::env::current_dir().ok()?;
    for _ in 0..5 {
        if cur.join(".venv").join("Scripts").join("python.exe").exists()
            && cur.join("src").join("john_wick").join("sidecar_main.py").exists()
        {
            return Some(cur);
        }
        if !cur.pop() {
            break;
        }
    }
    None
}

fn build_sidecar_command(app: &AppHandle) -> Result<(Command, bool), String> {
    if !cfg!(debug_assertions) {
        if let Ok(exe_dir) = std::env::current_exe() {
            if let Some(parent) = exe_dir.parent() {
                let bundled = parent.join("jw-core.exe");
                if bundled.exists() {
                    let data_dir = app
                        .path()
                        .app_local_data_dir()
                        .unwrap_or_else(|_| parent.join("data"));
                    let mut cmd = Command::new(bundled);
                    cmd.arg("--data-dir").arg(data_dir);
                    return Ok((cmd, false));
                }
            }
        }
    }

    if let Some(root) = find_dev_root() {
        let py = root.join(".venv").join("Scripts").join("python.exe");
        let mut cmd = Command::new(py);
        cmd.arg("-m")
            .arg("john_wick.sidecar_main")
            .arg("--dev")
            .current_dir(&root)
            .env("PYTHONPATH", root.join("src"));
        return Ok((cmd, true));
    }

    Err("Could not locate jw-core.exe or .venv Python sidecar.".to_string())
}

#[cfg(windows)]
fn create_kill_on_close_job() -> Result<JobGuard, String> {
    unsafe {
        let job = CreateJobObjectW(None, None).map_err(|e| format!("CreateJobObjectW failed: {e}"))?;
        let mut info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION::default();
        info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
        SetInformationJobObject(
            job,
            JobObjectExtendedLimitInformation,
            &info as *const _ as *const _,
            std::mem::size_of::<JOBOBJECT_EXTENDED_LIMIT_INFORMATION>() as u32,
        )
        .map_err(|e| format!("SetInformationJobObject failed: {e}"))?;
        Ok(JobGuard(job))
    }
}

fn spawn_pipe_drainer<R: Read + Send + 'static>(mut reader: R) {
    std::thread::spawn(move || {
        let mut buf = [0u8; 4096];
        while let Ok(n) = reader.read(&mut buf) {
            if n == 0 {
                break;
            }
        }
    });
}

pub fn spawn_sidecar(app: &AppHandle, state: &SharedSidecar) -> Result<u16, String> {
    let (mut cmd, dev_mode) = build_sidecar_command(app)?;
    cmd.stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());

    #[cfg(windows)]
    cmd.creation_flags(CREATE_NO_WINDOW);

    #[cfg(windows)]
    let job_guard = create_kill_on_close_job()?;

    let mut child = cmd
        .spawn()
        .map_err(|e| format!("Failed spawning sidecar: {e}"))?;

    #[cfg(windows)]
    unsafe {
        let proc_handle = HANDLE(child.as_raw_handle() as _);
        AssignProcessToJobObject(job_guard.0, proc_handle)
            .map_err(|e| format!("AssignProcessToJobObject failed: {e}"))?;
    }

    if let Some(stderr) = child.stderr.take() {
        spawn_pipe_drainer(stderr);
    }

    let tokens = {
        let guard = state.lock().map_err(|_| "Sidecar mutex poisoned".to_string())?;
        guard.tokens.clone()
    };

    let hs = serde_json::json!({
        "tokens": tokens,
        "parent_pid": std::process::id(),
        "dev": dev_mode
    });

    if let Some(mut stdin) = child.stdin.take() {
        let line = format!("{hs}\n");
        stdin
            .write_all(line.as_bytes())
            .map_err(|e| format!("Failed writing sidecar handshake: {e}"))?;
        let _ = stdin.flush();
    }

    let stdout = child
        .stdout
        .take()
        .ok_or_else(|| "Sidecar stdout unavailable".to_string())?;
    let mut reader = BufReader::new(stdout);
    let mut line = String::new();
    let deadline = Instant::now() + Duration::from_secs(20);
    let mut port: Option<u16> = None;

    while Instant::now() < deadline {
        line.clear();
        match reader.read_line(&mut line) {
            Ok(0) => break,
            Ok(_) => {
                let trimmed = line.trim();
                if let Some(rest) = trimmed.strip_prefix("READY ") {
                    if let Ok(v) = serde_json::from_str::<serde_json::Value>(rest) {
                        if let Some(p) = v.get("port").and_then(|x| x.as_u64()) {
                            port = Some(p as u16);
                            break;
                        }
                    }
                }
            }
            Err(e) => return Err(format!("Error reading sidecar stdout: {e}")),
        }
    }

    // Keep draining stdout so Python print/log calls never hit the 4 KB pipe limit
    spawn_pipe_drainer(reader);

    let ready_port = match port {
        Some(p) => p,
        None => {
            let _ = child.kill();
            let err = "Sidecar did not emit READY port within 20s.".to_string();
            if let Ok(mut guard) = state.lock() {
                guard.last_error = Some(err.clone());
            }
            let _ = app.emit("sidecar-crashed", &err);
            return Err(err);
        }
    };

    {
        let mut guard = state.lock().map_err(|_| "Sidecar mutex poisoned".to_string())?;
        guard.port = ready_port;
        guard.last_error = None;
        guard.child = Some(child);
        #[cfg(windows)]
        {
            guard._job = Some(job_guard);
        }
    }

    let _ = app.emit("sidecar-ready", ready_port);
    start_supervisor_monitor(app.clone(), state.clone());
    Ok(ready_port)
}

fn start_supervisor_monitor(app: AppHandle, state: SharedSidecar) {
    std::thread::spawn(move || loop {
        std::thread::sleep(Duration::from_millis(750));
        let (exited, shutting_down, attempts) = {
            let mut guard = match state.lock() {
                Ok(g) => g,
                Err(_) => break,
            };
            if guard.shutting_down {
                break;
            }
            let done = match guard.child.as_mut() {
                Some(ch) => matches!(ch.try_wait(), Ok(Some(_))),
                None => false,
            };
            (done, guard.shutting_down, guard.restart_attempts)
        };

        if shutting_down || !exited {
            continue;
        }

        if attempts >= 3 {
            let msg = "Sidecar stopped after 3 restart attempts.".to_string();
            if let Ok(mut guard) = state.lock() {
                guard.last_error = Some(msg.clone());
            }
            let _ = app.emit("sidecar-crashed", msg);
            break;
        }

        let backoff_secs = [1u64, 2, 5][attempts as usize];
        std::thread::sleep(Duration::from_secs(backoff_secs));

        if let Ok(mut guard) = state.lock() {
            if guard.shutting_down {
                break;
            }
            guard.restart_attempts += 1;
        }

        match spawn_sidecar(&app, &state) {
            Ok(new_port) => {
                let _ = app.emit("sidecar-restarted", new_port);
                break;
            }
            Err(err) => {
                let _ = app.emit("sidecar-crashed", err);
            }
        }
    });
}

pub fn shutdown_sidecar(state: &SharedSidecar) {
    let (port, token) = {
        let mut guard = match state.lock() {
            Ok(g) => g,
            Err(_) => return,
        };
        if guard.shutting_down && guard.child.is_none() {
            return;
        }
        guard.shutting_down = true;
        let p = guard.port;
        guard.port = 0; // Idempotent: prevent repeated WS attempts
        (
            p,
            guard.tokens.get("hud").cloned().unwrap_or_default(),
        )
    };

    if port > 0 && !token.is_empty() {
        if let Ok(rt) = tokio::runtime::Builder::new_current_thread().enable_all().build() {
            rt.block_on(async {
                let url = format!("ws://127.0.0.1:{port}");
                if let Ok(mut req) = url.into_client_request() {
                    req.headers_mut()
                        .insert("Origin", HeaderValue::from_static("http://tauri.localhost"));
                    let _ = tokio::time::timeout(Duration::from_millis(450), async {
                        if let Ok((mut ws, _)) = tokio_tungstenite::connect_async(req).await {
                            let _ = ws
                                .send(Message::Text(serde_json::json!({ "auth": token }).to_string()))
                                .await;
                            let _ = ws.next().await;
                            let _ = ws
                                .send(Message::Text(
                                    serde_json::json!({ "v": 1, "id": "quit", "cmd": "shutdown", "args": {} })
                                        .to_string(),
                                ))
                                .await;
                            let _ = ws.close(None).await;
                        }
                    })
                    .await;
                }
            });
        }
    }

    let deadline = Instant::now() + Duration::from_millis(800);
    loop {
        let still_running = {
            let mut guard = match state.lock() {
                Ok(g) => g,
                Err(_) => return,
            };
            match guard.child.as_mut() {
                Some(ch) => match ch.try_wait() {
                    Ok(Some(_)) => {
                        guard.child = None;
                        false
                    }
                    _ => true,
                },
                None => false,
            }
        };

        if !still_running {
            break;
        }
        if Instant::now() >= deadline {
            if let Ok(mut guard) = state.lock() {
                if let Some(mut ch) = guard.child.take() {
                    let _ = ch.kill();
                    let _ = ch.wait();
                }
            }
            break;
        }
        std::thread::sleep(Duration::from_millis(40));
    }
}
