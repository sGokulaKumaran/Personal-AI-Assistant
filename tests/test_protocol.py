"""Tests for strict Pydantic v2 wire protocol."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from john_wick.server.protocol import Cmd, Evt, Res


def test_protocol_rejects_unknown_cmd_and_extra_fields() -> None:
    good = Cmd.model_validate({"id": "c1", "cmd": "submit_text", "args": {"text": "open downloads"}})
    assert good.v == 1

    with pytest.raises(ValidationError):
        Cmd.model_validate({"id": "c2", "cmd": "exec_shell", "args": {}})

    with pytest.raises(ValidationError):
        Cmd.model_validate({"id": "c3", "cmd": "submit_text", "extra_field": 123})

    evt = Evt(evt="state", data={"state": "listening"})
    assert evt.v == 1
    res = Res(id="c1", ok=True, result={"queued": True})
    assert res.ok is True
