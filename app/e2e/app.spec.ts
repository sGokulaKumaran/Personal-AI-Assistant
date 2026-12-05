import { test, expect } from "@playwright/test";
import { spawn, type ChildProcessWithoutNullStreams } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(__dirname, "..", "..");
const ARTIFACT_DIR = "C:\\Users\\gokul\\.gemini\\antigravity\\brain\\e0a0fd10-0d01-42f3-93e6-db2fc9f9ddb9";

async function startSidecar(): Promise<{
  proc: ChildProcessWithoutNullStreams;
  port: number;
  tokens: Record<string, string>;
  dataDir: string;
}> {
  const dataDir = fs.mkdtempSync(path.join(os.tmpdir(), "jw-e2e-"));
  const py = path.join(ROOT, ".venv", "Scripts", "python.exe");
  const proc = spawn(py, ["-m", "john_wick.sidecar_main", "--dev", "--data-dir", dataDir], {
    cwd: ROOT,
    env: { ...process.env, PYTHONPATH: path.join(ROOT, "src") },
  });

  const tokens = {
    hud: "e2e_hud_tok_12345",
    workshop: "e2e_workshop_tok_12345",
    gate: "e2e_gate_tok_12345",
    alert: "e2e_alert_tok_12345",
    boot: "e2e_boot_tok_12345",
  };

  proc.stdin.write(JSON.stringify({ tokens, parent_pid: process.pid, dev: true }) + "\n");

  const port = await new Promise<number>((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error("Sidecar READY timeout")), 15000);
    proc.stdout.on("data", (chunk) => {
      const text = chunk.toString();
      for (const line of text.split(/\r?\n/)) {
        if (line.startsWith("READY ")) {
          clearTimeout(timer);
          const parsed = JSON.parse(line.slice(6));
          resolve(parsed.port);
        }
      }
    });
  });

  return { proc, port, tokens, dataDir };
}

test.describe("Hermes JARVIS Full Interface E2E", () => {
  let sidecarProc: ChildProcessWithoutNullStreams;
  let previewProc: ChildProcessWithoutNullStreams;
  let port = 0;
  let tokens: Record<string, string> = {};
  let dataDir = "";

  test.beforeAll(async () => {
    const started = await startSidecar();
    sidecarProc = started.proc;
    port = started.port;
    tokens = started.tokens;
    dataDir = started.dataDir;

    previewProc = spawn(
      process.execPath,
      [
        path.join(ROOT, "app", "node_modules", "vite", "bin", "vite.js"),
        "preview",
        "--port",
        "1420",
        "--host",
        "127.0.0.1",
        "--strictPort",
      ],
      { cwd: path.join(ROOT, "app"), shell: false }
    );
    for (let i = 0; i < 30; i++) {
      try {
        const res = await fetch("http://127.0.0.1:1420");
        if (res.ok) break;
      } catch {}
      await new Promise((r) => setTimeout(r, 250));
    }
  });

  test.afterAll(async () => {
    sidecarProc?.kill();
    previewProc?.kill();
    await new Promise((r) => setTimeout(r, 400));
    if (dataDir && fs.existsSync(dataDir)) {
      try {
        fs.rmSync(dataDir, { recursive: true, force: true });
      } catch {}
    }
  });

  test("HUD commands, FullHUD clickable, Workshop all 7 tabs, and Boot steps", async ({ page }) => {
    await page.addInitScript(
      ({ p, tok }) => {
        (window as unknown as Record<string, unknown>).__TAURI_INTERNALS__ = {
          invoke: async (cmd: string) => {
            if (cmd === "get_ws_config") return { port: p, token: tok, role: "hud" };
            return null;
          },
        };
      },
      { p: port, tok: tokens.hud }
    );

    await page.goto("http://127.0.0.1:1420/?window=hud");
    // HUD opens directly in expanded mode
    await expect(page.getByTestId("hud-state-badge")).toBeVisible();

    const input = page.getByPlaceholder(/Type a directive/i);
    await input.fill("set a reminder in 1 minute to stretch");
    await page.getByLabel("Send directive").click();
    await expect(page.getByText("Stretch", { exact: true })).toBeVisible({ timeout: 10000 });
    await expect(page.getByTestId("chrono-countdown")).toBeVisible();
    await page.screenshot({ path: path.join(ARTIFACT_DIR, "jarvis_hud_active.png") });

    // Telemetry command
    await input.fill("check battery");
    await page.getByLabel("Send directive").click();
    await expect(page.getByText(/TELEMETRY \/\/ DIAGNOSTICS/i)).toBeVisible({ timeout: 10000 });

    // Full-Screen Holographic HUD + clickable COLLAPSE
    await page.getByTitle("Full-Screen Holographic HUD").click();
    await expect(page.getByText(/CHRONOMETER \/\/ LOCAL/i)).toBeVisible();
    await expect(page.getByText(/CORE TELEMETRY \/\/ 1HZ/i)).toBeVisible();
    await page.screenshot({ path: path.join(ARTIFACT_DIR, "jarvis_fullhud.png") });
    await page.getByRole("button", { name: /COLLAPSE/i }).click();
    await expect(page.getByLabel("Summon JARVIS HUD")).toBeVisible();

    // Workshop: verify ALL 7 tabs work cleanly
    const workshopPage = await page.context().newPage();
    await workshopPage.addInitScript(
      ({ p, tok }) => {
        (window as unknown as Record<string, unknown>).__TAURI_INTERNALS__ = {
          invoke: async (cmd: string) => (cmd === "get_ws_config" ? { port: p, token: tok, role: "workshop" } : null),
        };
      },
      { p: port, tok: tokens.workshop }
    );
    await workshopPage.goto("http://127.0.0.1:1420/?window=workshop");
    await expect(workshopPage.getByText("gemini", { exact: true })).toBeVisible({ timeout: 5000 });
    await workshopPage.screenshot({ path: path.join(ARTIFACT_DIR, "jarvis_workshop.png") });

    for (const [tabLabel, expectedHeading] of [
      ["ROUTER", /3-TIER NEURAL ROUTER/i],
      ["VOICE LAB", /VOICE LAB & WAKE CALIBRATION/i],
      ["PREFERENCES", /PREFERENCES & PERSONALIZATION/i],
      ["SECURITY", /CRITICAL KILL-SWITCHES/i],
      ["WHITELIST", /WHITELISTED TARGETS/i],
      ["CHRONO", /REMINDERS & TACTICAL LOADOUTS/i],
      ["AUDIT", /SECURITY & ROUTER AUDIT LEDGER/i],
    ] as const) {
      await workshopPage.getByRole("button", { name: tabLabel, exact: true }).click();
      await expect(workshopPage.getByText(expectedHeading)).toBeVisible();
    }
    await workshopPage.close();

    // Boot: verify all 5 steps navigate cleanly
    const bootPage = await page.context().newPage();
    await bootPage.addInitScript(
      ({ p, tok }) => {
        (window as unknown as Record<string, unknown>).__TAURI_INTERNALS__ = {
          invoke: async (cmd: string) => (cmd === "get_ws_config" ? { port: p, token: tok, role: "boot" } : null),
        };
      },
      { p: port, tok: tokens.boot }
    );
    await bootPage.goto("http://127.0.0.1:1420/?window=boot");
    await expect(bootPage.getByText(/Import Existing Vault/i)).toBeVisible();
    await bootPage.screenshot({ path: path.join(ARTIFACT_DIR, "jarvis_boot.png") });
    for (let s = 0; s < 4; s++) {
      await bootPage.getByRole("button", { name: "Continue" }).click();
    }
    await expect(bootPage.getByRole("button", { name: /Ignite JARVIS HUD/i })).toBeVisible();
    await bootPage.close();
  });

  test("GateWindow blocks Enter/Space and accepts physical mouse click after 500ms", async ({ page }) => {
    await page.setViewportSize({ width: 580, height: 440 });
    await page.addInitScript(
      ({ p, tok }) => {
        (window as unknown as Record<string, unknown>).__TAURI_INTERNALS__ = {
          invoke: async (cmd: string) => (cmd === "get_ws_config" ? { port: p, token: tok, role: "gate" } : null),
        };
        const origWS = window.WebSocket;
        (window as unknown as Record<string, unknown>).WebSocket = class extends origWS {
          constructor(url: string | URL, protocols?: string | string[]) {
            super(url, protocols);
            setTimeout(() => {
              this.dispatchEvent(
                new MessageEvent("message", {
                  data: JSON.stringify({
                    v: 1,
                    evt: "gate_request",
                    data: {
                      nonce: "e2e-nonce-1",
                      title: "Move Folder to Recycle Bin",
                      target: "C:\\Users\\gokul\\Documents\\Archive_2025",
                      risk: "CRITICAL",
                      reason: "Destructive action requires physical mouse confirmation.",
                      action_type: "trash_item",
                      arm_delay_ms: 500,
                      timeout_s: 30,
                    },
                  }),
                })
              );
            }, 300);
          }
        };
      },
      { p: port, tok: tokens.gate }
    );

    await page.goto("http://127.0.0.1:1420/?window=gate");
    await expect(page.getByTestId("gate-target-path")).toHaveText(
      "C:\\Users\\gokul\\Documents\\Archive_2025",
      { timeout: 5000 }
    );

    const authBtn = page.getByTestId("gate-authorize-btn");
    await expect(authBtn).toBeEnabled({ timeout: 2000 });
    await page.screenshot({ path: path.join(ARTIFACT_DIR, "jarvis_gate.png") });

    await page.keyboard.press("Enter");
    await page.keyboard.press("Space");
    await expect(page.getByTestId("gate-window")).toBeVisible();

    await authBtn.click();
    await expect(page.getByText(/Awaiting security clearance payload/i)).toBeVisible({ timeout: 3000 });
  });
});
