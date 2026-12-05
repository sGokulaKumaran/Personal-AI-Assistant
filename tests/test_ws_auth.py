"""Tests for authenticated localhost WebSocket server: token auth, Origin check, role isolation."""

from __future__ import annotations

import asyncio
import json

import pytest
import websockets

from john_wick.server.event_bus import EventBus
from john_wick.server.protocol import Cmd
from john_wick.server.ws_server import LocalWebSocketServer


@pytest.mark.asyncio
async def test_ws_rejects_bad_token_and_bad_origin() -> None:
    bus = EventBus()

    async def _handler(cmd: Cmd, role: str):
        return {"echo": cmd.cmd, "role": role}

    srv = LocalWebSocketServer(
        tokens={"hud": "secret_hud_tok", "gate": "secret_gate_tok"},
        event_bus=bus,
        handler=_handler,
        dev_mode=False,
        allow_empty_origin=True,
    )
    port = await srv.start()
    try:
        # 1. Wrong token -> 4401
        async with websockets.connect(f"ws://127.0.0.1:{port}") as ws:
            await ws.send(json.dumps({"auth": "wrong_token"}))
            with pytest.raises(websockets.ConnectionClosed) as exc_info:
                await ws.recv()
            assert exc_info.value.code == 4401

        # 2. Bad Origin -> 4403
        async with websockets.connect(
            f"ws://127.0.0.1:{port}", origin="https://evil.example.com"
        ) as ws:
            with pytest.raises(websockets.ConnectionClosed) as exc_info:
                await ws.recv()
            assert exc_info.value.code == 4403

        # 3. Valid HUD token succeeds, but HUD cannot call gate_respond or vault.set
        async with websockets.connect(f"ws://127.0.0.1:{port}") as ws:
            await ws.send(json.dumps({"auth": "secret_hud_tok"}))
            ack = json.loads(await ws.recv())
            assert ack["auth"] == "ok" and ack["role"] == "hud"

            await ws.send(json.dumps({"id": "1", "cmd": "gate_respond", "args": {"nonce": "x", "approve": True}}))
            res = json.loads(await ws.recv())
            assert res["ok"] is False
            assert "not permitted" in res["error"]

            await ws.send(json.dumps({"id": "2", "cmd": "telemetry.get", "args": {}}))
            res2 = json.loads(await ws.recv())
            assert res2["ok"] is True
            assert res2["result"]["role"] == "hud"
    finally:
        await srv.stop()
