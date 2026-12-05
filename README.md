<div align="center">

![](docs/assets/jarvis-hero.svg)

![](docs/assets/tech-bar.svg)

</div>

> **Hello! Welcome to my new project — Hermes**, a personal **JARVIS-inspired AI assistant** I built to handle my day-to-day Windows desktop tasks by voice, powered by a 3D WebGL holographic HUD, local speech engines, and hardware-backed security.

### What It Handles Day-to-Day
- **Hands-Free Voice Wake:** Say `"Hey Hermes"` anytime (or rename the assistant & wake word in Preferences) — runs silently in the system tray with **0 MB idle VRAM**.
- **Apps, Folders & Loadouts:** Open whitelisted apps, directories, or coordinated multi-app workspaces in one command.
- **Persistent Reminders & Weather:** Schedule relative, recurring, or departure-math reminders in SQLite WAL (survives restarts & sleep), plus zero-key live weather and web intel.
- **Personalization & Preferences:** Customize the assistant's name, your callsign (`"Sir"` / custom), response style (`Concise` / `Detailed` / `Tactical`), HUD accent theme (`Cyan` / `Gold` / `Emerald` / `Crimson`), and Windows auto-start right inside Workshop.
- **Hardware-Locked Security:** Encrypted `DPAPI + AES-256-GCM` API vault and a **Crimson Mouse-Only Gate** that blocks keyboard shortcuts on sensitive actions.

![](docs/assets/holo-divider.svg)

## Live Demos

<table>
  <tr>
    <td width="50%" align="center">
      <b>HUD Directives &amp; Full-Screen Command Center</b><br/><br/>
      <img src="docs/assets/demo-hud.gif" alt="Hermes HUD and FullHUD Live Demo" width="100%"/>
      <br/><sub>Chrono reminders, live telemetry diagnostics, and one-click expansion into the Full-Screen Holographic HUD.</sub>
    </td>
    <td width="50%" align="center">
      <b>7-Module Workshop &amp; Crimson Security Gate</b><br/><br/>
      <img src="docs/assets/demo-workshop-gate.gif" alt="Workshop Console and Mouse-Only Security Gate Demo" width="100%"/>
      <br/><sub>Navigating Router, Voice Lab, Security, Whitelist, and Audit tabs before triggering the armed Mouse-Only Gate.</sub>
    </td>
  </tr>
</table>

![](docs/assets/holo-divider.svg)

## Core Highlights

| Pillar | How It Works |
| :--- | :--- |
| **Two-Stage Local Voice** | `Vosk` listens phonetically for `"Hey Hermes"` (auto-synced with your custom Assistant Name); `faster-whisper` (`CPU int8`) verifies and transcribes; `Piper TTS` (`en_GB-alan-medium` default) speaks back with 30 Hz RMS lip-sync. |
| **3-Tier Model Router** | Routes automatically between **Reflex** (greetings/launches), **Balanced** (reminders/diagnostics), and **High-Table** (web intel/reasoning) — with `"quick"` / `"deep"` voice overrides and automatic failover. |
| **Native Tauri v2 Shell** | Rust host manages a Windows **Job Object** (`KILL_ON_JOB_CLOSE`), tray hide/summon, and instant exit with zero orphan Python processes. |
| **Zero Destructive Primitives** | `os.remove`, `shutil.rmtree`, and `shell=True` are banned in execution code (AST-verified) and gated behind physical mouse clicks. |

<details>
<summary><b>Architecture Diagram (4-Layer Decoupled Design)</b></summary>

```mermaid
flowchart LR
    subgraph L1["Layer 1: Local Audio & Wake-Word"]
        MIC["Microphone Stream"] --> VOSK["Stage 1: Vosk Phonetic Wake\n'Hey Hermes'"]
        VOSK --> WISP["Stage 2: Faster-Whisper\nCPU int8 Verification & STT"]
        PIPER["Piper TTS\n30 Hz RMS + Word Sync"] --> SPK["Audio Output"]
    end

    subgraph L2["Layer 2: Tauri v2 + React/WebGL HUD"]
        RUST["Tauri v2 Rust Shell\nJob Object + Tray + IPC"] <-->|"127.0.0.1 WS\nRole-Scoped Tokens"| UI["5-Window React 19 HUD\nWebGL Arc Reactor + Holo Panels"]
    end

    subgraph L3["Layer 3: 3-Tier Router & Agentic Core"]
        CLS["Intent Classifier\nReflex / Balanced / High-Table"] --> RTR["Model Router\nValidate & Auto-Map + Failover"]
        RTR --> PROV["Providers\nGemini / Groq / OpenRouter"]
        PROV --> SCH["Strict Pydantic v2\nTool Schemas (extra='forbid')"]
    end

    subgraph L4["Layer 4: Safe OS Execution & Security"]
        SCH --> GUARD["PathGuard & PolicyGate\nAST-Verified No Destructive Calls"]
        GUARD -->|"Safe Whitelisted"| EXEC["App Launcher / Loadouts\nWeb Intel / Weather / SQLite WAL"]
        GUARD -->|"Non-Whitelisted / Risky"| GATE["Crimson Mouse-Only Gate\n500ms Arm + Single-Use Nonce"]
        VAULT["DPAPI + HKDF-SHA256\nAES-256-GCM Vault"] -.-> RTR
    end

    WISP --> CLS
    SCH --> PIPER
    L3 <-->|"EventBus"| RUST
```

</details>

<details>
<summary><b>Security Architecture &amp; Anti-Hallucination Locks</b></summary>

- **Crimson Mouse-Only Confirmation Gate:** Any risky or non-whitelisted target routes to `GateBroker`, which issues a **single-use nonce**, enforces a **500 ms server-side arming delay**, locks the WebSocket to the `gate` role, renders the exact path in crimson, and disables `Enter` / `Space` approval.
- **Encrypted API Vault:** API keys are entered inside the Workshop UI and encrypted at rest in `data/vault.enc` using **Windows DPAPI** + **HKDF-SHA256** + **AES-256-GCM**.
- **Localhost Isolation:** The Python sidecar binds strictly to `127.0.0.1:0` (ephemeral port), validates `Origin` headers (`http://tauri.localhost`, `http://localhost:1420`), and requires per-window role-scoped bearer tokens passed over stdin.
- **Path Traversal Protection:** `PathGuard` resolves and canonicalizes all requested targets against user-approved whitelist directories before execution.

</details>

<details>
<summary><b>Voice Pipeline &amp; 3-Tier Router Details</b></summary>

| Component | Engine / Strategy | Notes |
| :--- | :--- | :--- |
| **Wake-Word** | `Vosk` + `faster-whisper` verify | Rejects false triggers while keeping idle VRAM at `0 MB` |
| **Speech-to-Text** | `faster-whisper` (`CPU int8`) | Runs on-demand after wake-word confirmation |
| **Text-to-Speech** | `Piper TTS` (`jarvis_butler` default) | Curated Male/Female voices + 30 Hz RMS amplitude telemetry |
| **Validate &amp; Auto-Map** | `router.py` | Probes configured keys, tracks `404` deprecations, and fails over cleanly within the provider |

</details>

![](docs/assets/holo-divider.svg)

## Interface Gallery

<table>
  <tr>
    <td width="50%" align="center">
      <b>HUD Overlay (Active Holo Panel)</b><br/><br/>
      <img src="docs/assets/jarvis_hud_active.png" alt="HUD Overlay" width="100%"/>
    </td>
    <td width="50%" align="center">
      <b>Full-Screen Holographic Command Center</b><br/><br/>
      <img src="docs/assets/jarvis_fullhud.png" alt="FullHUD" width="100%"/>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <b>Continental Workshop (7-Module Settings &amp; Vault)</b><br/><br/>
      <img src="docs/assets/jarvis_workshop.png" alt="Workshop" width="100%"/>
    </td>
    <td width="50%" align="center">
      <b>Crimson Mouse-Only Security Gate</b><br/><br/>
      <img src="docs/assets/jarvis_gate.png" alt="Security Gate" width="100%"/>
    </td>
  </tr>
  <tr>
    <td colspan="2" align="center">
      <b>5-Step First-Run Boot &amp; Calibration Wizard</b><br/><br/>
      <img src="docs/assets/jarvis_boot.png" alt="Boot Wizard" width="60%"/>
    </td>
  </tr>
</table>

![](docs/assets/holo-divider.svg)

## Quick Start &amp; Build

### Windows Installer (End Users)
Run `app/src-tauri/target/release/bundle/nsis/Hermes_2.0.0_x64-setup.exe` (or build via `scripts/build.ps1`), launch **Hermes**, and complete the 5-step Boot Wizard.

### Developer Setup
**Prerequisites:** Windows 10/11, Python 3.11+, Node.js 20+, Rust (`cargo` + `rustc`), and WebView2 Runtime.

```powershell
# 1. Python backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"

# 2. Frontend & Tauri dev mode
cd app
npm install
npm run tauri dev
```

### Production Build &amp; Verification Suite

```powershell
# Build PyInstaller sidecar, frontend bundle, Tauri binary & NSIS installer
powershell -ExecutionPolicy Bypass -File scripts/build.ps1

# Run full automated test suites
.\.venv\Scripts\pytest.exe
cd app; npm test
cd app; npx playwright test
```

<details>
<summary><b>Project Structure</b></summary>

```text
├── src/john_wick/
│   ├── audio/          # Vosk + Whisper two-stage wake, faster-whisper STT, Piper TTS
│   ├── core/           # Intent classifier, 3-tier router, providers, Pydantic schemas
│   ├── execution/      # Whitelist launcher, loadouts, web intel, weather, scheduler
│   ├── security/       # DPAPI + AES-256-GCM vault, PathGuard, PolicyGate
│   ├── server/         # 127.0.0.1 WS server, EventBus, GateBroker, sidecar_main
│   └── storage/        # SQLite WAL database, reminder store, audit ledger
├── app/
│   ├── src/            # React 19 + WebGL ArcReactorCore, Holo Panels, 5 Windows
│   ├── src-tauri/      # Tauri v2 Rust shell, Windows Job Object, tray & window IPC
│   └── e2e/            # Playwright E2E + real packaged .exe lifecycle tests
├── scripts/            # build.ps1 & PyInstaller spec
├── tests/              # Python automated security & functional test suite
└── docs/assets/        # Animated SVGs, live GIF demos, and window screenshots
```

</details>

---

<div align="center">
  <sub>Hermes v2.0 • Built for Windows Desktop Automation • Released under the <b>MIT License</b></sub>
</div>
