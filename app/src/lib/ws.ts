import type { WindowRole } from "./protocol";

export interface WsConfig {
  port: number;
  token: string;
  role: WindowRole;
  error?: string | null;
}

type EventListener = (evt: string, data: Record<string, unknown>) => void;

export class SidecarClient {
  private ws: WebSocket | null = null;
  private config: WsConfig | null = null;
  private seq = 0;
  private pending = new Map<
    string,
    { resolve: (val: Record<string, unknown>) => void; reject: (err: Error) => void }
  >();
  private listeners = new Set<EventListener>();
  private reconnectTimer: number | null = null;
  private closed = false;

  onEvent(cb: EventListener): () => void {
    this.listeners.add(cb);
    return () => this.listeners.delete(cb);
  }

  async connect(config: WsConfig): Promise<void> {
    this.config = config;
    this.closed = false;
    return this._openSocket(config);
  }

  private _openSocket(config: WsConfig): Promise<void> {
    return new Promise((resolve, reject) => {
      const ws = new WebSocket(`ws://127.0.0.1:${config.port}`);
      let authed = false;

      ws.onopen = () => {
        ws.send(JSON.stringify({ auth: config.token }));
      };

      ws.onmessage = (msg) => {
        try {
          const payload = JSON.parse(String(msg.data));
          if (!authed && payload.auth === "ok") {
            authed = true;
            this.ws = ws;
            resolve();
            return;
          }
          if ("id" in payload && typeof payload.id === "string") {
            const entry = this.pending.get(payload.id);
            if (entry) {
              this.pending.delete(payload.id);
              if (payload.ok) {
                entry.resolve(payload.result ?? {});
              } else {
                entry.reject(new Error(payload.error || "Command failed"));
              }
            }
            return;
          }
          if ("evt" in payload && typeof payload.evt === "string") {
            for (const cb of this.listeners) {
              cb(payload.evt, payload.data ?? {});
            }
          }
        } catch {
          // Ignore malformed frame
        }
      };

      ws.onerror = () => {
        if (!authed) reject(new Error("WebSocket connection failed"));
      };

      ws.onclose = () => {
        this.ws = null;
        for (const [, p] of this.pending) {
          p.reject(new Error("Sidecar connection closed"));
        }
        this.pending.clear();
        if (!this.closed && this.config) {
          this.reconnectTimer = window.setTimeout(() => {
            if (this.config && !this.closed) {
              void this._openSocket(this.config).catch(() => {});
            }
          }, 1000);
        }
      };
    });
  }

  async call<T = Record<string, unknown>>(
    cmd: string,
    args: Record<string, unknown> = {}
  ): Promise<T> {
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN) {
      throw new Error("Sidecar not connected");
    }
    const id = `c_${++this.seq}_${Date.now()}`;
    return new Promise<T>((resolve, reject) => {
      this.pending.set(id, {
        resolve: resolve as (v: Record<string, unknown>) => void,
        reject,
      });
      this.ws!.send(JSON.stringify({ v: 1, id, cmd, args }));
      window.setTimeout(() => {
        if (this.pending.has(id)) {
          this.pending.delete(id);
          reject(new Error(`Timeout waiting for ${cmd}`));
        }
      }, 30000);
    });
  }

  disconnect(): void {
    this.closed = true;
    if (this.reconnectTimer !== null) {
      window.clearTimeout(this.reconnectTimer);
    }
    this.ws?.close();
    this.ws = null;
  }
}

export const sidecar = new SidecarClient();
