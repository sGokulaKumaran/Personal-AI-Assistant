"""Authenticated localhost-only WebSocket server (127.0.0.1:0, role tokens, Origin check)."""

from __future__ import annotations

import asyncio
import json
import logging
import secrets
import time
from typing import Any, Awaitable, Callable

import websockets
from pydantic import ValidationError
from websockets.asyncio.server import ServerConnection, serve

from john_wick.server.event_bus import EventBus
from john_wick.server.protocol import Cmd, Res

log = logging.getLogger("john_wick.ws")

_PROD_ORIGINS = {"http://tauri.localhost", "tauri://localhost", "https://tauri.localhost"}
_DEV_ORIGINS = _PROD_ORIGINS | {"http://localhost:1420", "http://127.0.0.1:1420"}

# Role-based command allowlist
_ROLE_PERMISSIONS: dict[str, set[str]] = {
    "gate": {"gate_respond", "settings.get"},
    "alert": {"reminders.snooze", "reminders.complete", "reminders.list"},
    "hud": {
        "submit_text",
        "trigger_listen",
        "cancel",
        "settings.get",
        "get_preferences",
        "reminders.list",
        "reminders.extend",
        "reminders.cancel",
        "reminders.snooze",
        "reminders.complete",
        "loadouts.list",
        "loadouts.deploy",
        "telemetry.get",
        "weather.get",
        "web.open",
        "audit.list",
        "models.status",
        "security.set_lockdown",
        "security.set_mode",
        "shutdown",
    },
    "workshop": {
        "submit_text",
        "trigger_listen",
        "settings.get",
        "settings.set",
        "get_preferences",
        "set_preferences",
        "vault.status",
        "vault.set",
        "vault.clear",
        "vault.unlock",
        "vault.set_pin",
        "router.validate_automap",
        "models.status",
        "models.download",
        "mic.list",
        "mic.test",
        "calibrate.start",
        "voice.preview",
        "whitelist.list",
        "whitelist.add",
        "whitelist.remove",
        "whitelist.scan",
        "reminders.list",
        "reminders.extend",
        "reminders.cancel",
        "reminders.snooze",
        "reminders.complete",
        "loadouts.list",
        "loadouts.deploy",
        "audit.list",
        "telemetry.get",
        "weather.get",
        "shutdown",
    },
    "boot": {
        "settings.get",
        "settings.set",
        "get_preferences",
        "set_preferences",
        "vault.status",
        "vault.set",
        "vault.unlock",
        "router.validate_automap",
        "models.status",
        "models.download",
        "mic.list",
        "mic.test",
        "calibrate.start",
        "voice.preview",
        "data.import_legacy",
    },
}

CommandHandler = Callable[[Cmd, str], Awaitable[dict[str, Any]] | dict[str, Any]]


class LocalWebSocketServer:
    """Strictly 127.0.0.1 WebSocket server with first-frame role-token auth."""

    def __init__(
        self,
        *,
        tokens: dict[str, str],
        event_bus: EventBus,
        handler: CommandHandler,
        dev_mode: bool = False,
        allow_empty_origin: bool = False,
        on_client_connected: Callable[[str], list[tuple[str, dict[str, Any]]]] | None = None,
    ) -> None:
        self._tokens = dict(tokens)
        self._bus = event_bus
        self._handler = handler
        self._dev_mode = dev_mode
        self._allow_empty_origin = allow_empty_origin
        self._on_client_connected = on_client_connected
        self._server = None
        self.port: int = 0

    def _authenticate_token(self, candidate: str) -> str | None:
        for role, expected in self._tokens.items():
            if expected and secrets.compare_digest(candidate, expected):
                return role
        return None

    def _is_origin_allowed(self, origin: str | None) -> bool:
        if not origin:
            return self._allow_empty_origin or self._dev_mode
        allowed = _DEV_ORIGINS if self._dev_mode else _PROD_ORIGINS
        return origin in allowed

    async def start(self) -> int:
        loop = asyncio.get_running_loop()
        self._bus.bind_loop(loop)
        self._server = await serve(
            self._handle_client,
            host="127.0.0.1",
            port=0,
            max_size=256 * 1024,
        )
        sock = self._server.sockets[0]
        self.port = int(sock.getsockname()[1])
        log.info("Sidecar WS listening on 127.0.0.1:%d", self.port)
        return self.port

    async def stop(self) -> None:
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None

    async def _handle_client(self, ws: ServerConnection) -> None:
        origin = ws.request.headers.get("Origin") if ws.request else None
        if not self._is_origin_allowed(origin):
            await ws.close(4403, "Forbidden origin")
            return

        # Require first-frame auth within 2 seconds
        try:
            raw_auth = await asyncio.wait_for(ws.recv(), timeout=2.0)
            auth_data = json.loads(raw_auth)
            token = str(auth_data.get("auth", "")) if isinstance(auth_data, dict) else ""
        except Exception:
            await ws.close(4401, "Authentication timeout or malformed frame")
            return

        role = self._authenticate_token(token)
        if role is None:
            await ws.close(4401, "Invalid token")
            return

        await ws.send(json.dumps({"v": 1, "auth": "ok", "role": role}))

        if self._on_client_connected is not None:
            from john_wick.server.protocol import Evt

            for evt_name, evt_data in self._on_client_connected(role):
                await ws.send(Evt(evt=evt_name, data=evt_data).model_dump_json())  # type: ignore[arg-type]

        queue = self._bus.subscribe()
        pump_task = asyncio.create_task(self._pump_events(ws, queue))
        rate_window_start = time.monotonic()
        rate_count = 0

        try:
            async for raw_msg in ws:
                now = time.monotonic()
                if now - rate_window_start >= 1.0:
                    rate_window_start = now
                    rate_count = 0
                rate_count += 1
                if rate_count > 50:
                    await ws.send(
                        Res(id="rate_limit", ok=False, error="Rate limit exceeded (50 cmd/s).").model_dump_json()
                    )
                    continue

                try:
                    cmd = Cmd.model_validate_json(raw_msg)
                except ValidationError as exc:
                    await ws.send(
                        Res(id="invalid", ok=False, error=f"Protocol error: {exc.errors()[0]['msg']}").model_dump_json()
                    )
                    continue

                allowed_cmds = _ROLE_PERMISSIONS.get(role, set())
                if cmd.cmd not in allowed_cmds:
                    await ws.send(
                        Res(
                            id=cmd.id,
                            ok=False,
                            error=f"Role '{role}' is not permitted to invoke '{cmd.cmd}'.",
                        ).model_dump_json()
                    )
                    continue

                try:
                    maybe_coro = self._handler(cmd, role)
                    if asyncio.iscoroutine(maybe_coro):
                        result = await maybe_coro
                    else:
                        result = maybe_coro  # type: ignore[assignment]
                    await ws.send(Res(id=cmd.id, ok=True, result=result).model_dump_json())
                except Exception as exc:
                    await ws.send(Res(id=cmd.id, ok=False, error=str(exc)).model_dump_json())
        except websockets.ConnectionClosed:
            pass
        finally:
            pump_task.cancel()
            self._bus.unsubscribe(queue)

    @staticmethod
    async def _pump_events(ws: ServerConnection, queue: asyncio.Queue[str]) -> None:
        try:
            while True:
                frame = await queue.get()
                await ws.send(frame)
        except (asyncio.CancelledError, websockets.ConnectionClosed):
            pass
