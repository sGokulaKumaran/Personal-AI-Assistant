import type { WsConfig } from "./ws";

const isTauriEnv = (): boolean =>
  typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;

export async function getWsConfig(): Promise<WsConfig> {
  if (!isTauriEnv()) {
    return { port: 0, token: "test-token", role: "hud" };
  }
  const { invoke } = await import("@tauri-apps/api/core");
  return invoke<WsConfig>("get_ws_config");
}

export async function setHudTier(tier: "idle" | "hud" | "fullhud"): Promise<void> {
  if (!isTauriEnv()) return;
  const { invoke } = await import("@tauri-apps/api/core");
  await invoke("set_hud_tier", { tier });
}

export async function setHudClickthrough(ignore: boolean): Promise<void> {
  if (!isTauriEnv()) return;
  const { invoke } = await import("@tauri-apps/api/core");
  await invoke("set_hud_clickthrough", { ignore });
}

export async function openWindow(label: "workshop" | "gate" | "alert" | "boot"): Promise<void> {
  if (!isTauriEnv()) return;
  const { invoke } = await import("@tauri-apps/api/core");
  await invoke("open_window", { label });
}

export async function closeWindow(label: string): Promise<void> {
  if (!isTauriEnv()) return;
  const { invoke } = await import("@tauri-apps/api/core");
  await invoke("close_window", { label });
}

export async function quitApp(): Promise<void> {
  if (!isTauriEnv()) return;
  const { invoke } = await import("@tauri-apps/api/core");
  await invoke("quit_app");
}

export async function listenTauriEvent<T = unknown>(
  name: string,
  handler: (payload: T) => void
): Promise<() => void> {
  if (!isTauriEnv()) return () => {};
  const { listen } = await import("@tauri-apps/api/event");
  return listen<T>(name, (ev) => handler(ev.payload));
}
