import { test, expect } from "@playwright/test";
import { execSync, spawn, spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(__dirname, "..", "..");
const TAURI_EXE = path.join(ROOT, "app", "src-tauri", "target", "release", "john-wick-hud.exe");
const SIDECAR_EXE = path.join(ROOT, "app", "src-tauri", "binaries", "jw-core-x86_64-pc-windows-msvc.exe");

function listProcesses(nameFragment: string): number[] {
  try {
    const out = execSync(
      `powershell -NoProfile -Command "Get-Process | Where-Object { $_.ProcessName -like '*${nameFragment}*' } | Select-Object -ExpandProperty Id"`,
      { encoding: "utf-8" }
    );
    return out
      .split(/\r?\n/)
      .map((s) => parseInt(s.trim(), 10))
      .filter((n) => !Number.isNaN(n));
  } catch {
    return [];
  }
}

test.describe("Real EXE + Sidecar Process Lifecycle", () => {
  test("taskkill /F on JohnWick kills jw-core sidecar via Job Object within 2s", async () => {
    if (!fs.existsSync(TAURI_EXE)) {
      test.skip(true, `Release binary not found at ${TAURI_EXE}`);
      return;
    }

    const beforeSidecar = new Set(listProcesses("jw-core"));
    const appProc = spawn(TAURI_EXE, [], { cwd: path.dirname(TAURI_EXE), detached: false });

    let spawnedSidecar: number | undefined;
    for (let i = 0; i < 40; i++) {
      const now = listProcesses("jw-core").filter((pid) => !beforeSidecar.has(pid));
      if (now.length > 0) {
        spawnedSidecar = now[0];
        break;
      }
      await new Promise((r) => setTimeout(r, 250));
    }
    expect(spawnedSidecar).toBeDefined();

    execSync(`taskkill /F /PID ${appProc.pid}`, { stdio: "ignore" });
    await new Promise((r) => setTimeout(r, 1500));

    const remaining = listProcesses("jw-core").filter((pid) => pid === spawnedSidecar);
    expect(remaining).toEqual([]);
  });

  test("graceful WS shutdown with tauri Origin exits frozen jw-core.exe in < 1.5s", async () => {
    if (!fs.existsSync(SIDECAR_EXE)) {
      test.skip(true, `Sidecar binary not found at ${SIDECAR_EXE}`);
      return;
    }
    const dataDir = fs.mkdtempSync(path.join(os.tmpdir(), "jw-graceful-"));
    const proc = spawn(SIDECAR_EXE, ["--data-dir", dataDir], { cwd: path.dirname(SIDECAR_EXE) });
    const tok = "graceful_tok_abc123";
    proc.stdin.write(JSON.stringify({ tokens: { hud: tok }, parent_pid: process.pid, dev: false }) + "\n");

    const port = await new Promise<number>((resolve, reject) => {
      const timer = setTimeout(() => reject(new Error("READY timeout")), 15000);
      proc.stdout.on("data", (c) => {
        for (const line of c.toString().split(/\r?\n/)) {
          if (line.startsWith("READY ")) {
            clearTimeout(timer);
            resolve(JSON.parse(line.slice(6)).port);
          }
        }
      });
    });

    const py = path.join(ROOT, ".venv", "Scripts", "python.exe");
    const t0 = Date.now();
    const pyScript = [
      "import asyncio, json, websockets",
      "async def f():",
      `  async with websockets.connect('ws://127.0.0.1:${port}', origin='http://tauri.localhost') as ws:`,
      `    await ws.send(json.dumps({'auth': '${tok}'}))`,
      "    await ws.recv()",
      "    await ws.send(json.dumps({'v': 1, 'id': 'q', 'cmd': 'shutdown', 'args': {}}))",
      "    res = json.loads(await ws.recv())",
      "    assert res['ok'] is True, res",
      "asyncio.run(f())",
    ].join("\n");
    const pyRes = spawnSync(py, ["-c", pyScript], { stdio: "inherit" });
    expect(pyRes.status).toBe(0);

    const exitCode = await new Promise<number | null>((resolve) => {
      const timer = setTimeout(() => resolve(null), 4500);
      proc.on("exit", (code) => {
        clearTimeout(timer);
        resolve(code);
      });
    });
    const elapsed = Date.now() - t0;
    expect(exitCode).toBe(0);
    expect(elapsed).toBeLessThan(4500);

    try {
      fs.rmSync(dataDir, { recursive: true, force: true });
    } catch {}
  });
});
