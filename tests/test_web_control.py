import asyncio
import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.database import get_db
from app.main import app
from app.robot.service import RobotControlState
from app.web.router import receive_motor_command
from helpers import fake_db, fake_websocket, run_commands


def test_command_without_control_is_not_forwarded():
    connection = SimpleNamespace(send_command=AsyncMock())
    control = RobotControlState(timeout_seconds=60.0)
    control.acquire("someone-else")

    run_commands(
        [{"type": "motor_command", "command": "forward"}], connection, control
    )

    connection.send_command.assert_not_awaited()
    assert control.holder() == "someone-else"


def test_stop_without_control_is_not_logged(caplog):
    connection = SimpleNamespace(send_command=AsyncMock())
    control = RobotControlState(timeout_seconds=60.0)
    control.acquire("someone-else")

    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        run_commands(
            [{"type": "motor_command", "command": "stop"}], connection, control
        )

    assert "web.stop_requested" not in caplog.text


def test_control_is_released_when_socket_closes():
    connection = SimpleNamespace(send_command=AsyncMock())
    control = RobotControlState(timeout_seconds=60.0)

    run_commands(
        [{"type": "motor_command", "command": "forward"}], connection, control
    )

    assert control.holder() is None


def test_command_socket_rejects_without_valid_session():
    connection = SimpleNamespace(send_command=AsyncMock())
    control = RobotControlState(timeout_seconds=60.0)
    websocket = fake_websocket([], connection, control)

    asyncio.run(receive_motor_command(websocket, conn=fake_db(None), token="expired"))

    websocket.accept.assert_awaited_once()
    websocket.close.assert_awaited_once()
    assert websocket.close.await_args.kwargs["code"] == 1008
    assert control.holder() is None


def test_session_is_rechecked_once_a_minute(monkeypatch):
    ticks = iter([0.0, 61.0, 62.0, 63.0])
    monkeypatch.setattr("app.web.router.monotonic", lambda: next(ticks))
    user = {"id": 1, "username": "jisoo", "role": "admin"}
    conn = fake_db(user, user)
    connection = SimpleNamespace(send_command=AsyncMock())
    forward = {"type": "motor_command", "command": "forward"}
    websocket = fake_websocket([forward, forward], connection, RobotControlState(60.0))

    asyncio.run(receive_motor_command(websocket, conn=conn, token="session-token"))

    assert conn.execute.await_count == 2
    assert connection.send_command.await_count == 2


def test_expired_session_closes_command_socket(monkeypatch):
    ticks = iter([0.0, 61.0])
    monkeypatch.setattr("app.web.router.monotonic", lambda: next(ticks))
    conn = fake_db({"id": 1, "username": "jisoo", "role": "admin"}, None)
    connection = SimpleNamespace(send_command=AsyncMock())
    control = RobotControlState(timeout_seconds=60.0)
    forward = {"type": "motor_command", "command": "forward"}
    websocket = fake_websocket([forward], connection, control)

    asyncio.run(receive_motor_command(websocket, conn=conn, token="session-token"))

    connection.send_command.assert_not_awaited()
    websocket.close.assert_awaited_once()
    assert control.holder() is None


def test_command_socket_reads_session_cookie():
    async def db_with_jisoo():
        yield fake_db({"id": 1, "username": "jisoo", "role": "admin"})

    app.dependency_overrides[get_db] = db_with_jisoo
    try:
        with TestClient(app) as client:
            with client.websocket_connect(
                "/ws/robot-command", headers={"cookie": "session=abc"}
            ):
                assert app.state.robot_control.holder() == "jisoo"

            with pytest.raises(WebSocketDisconnect) as rejected:
                with client.websocket_connect("/ws/robot-command") as socket:
                    socket.receive_text()
            assert rejected.value.code == 1008
    finally:
        app.dependency_overrides.clear()


OPERATOR = {"id": 2, "username": "minsu", "role": "operator"}
GRANTED = {"?column?": 1}
FORWARD = {"type": "motor_command", "command": "forward"}
SPEED = {"type": "speed_command", "speed_level": "normal"}


@pytest.mark.parametrize("message", [FORWARD, SPEED])
def test_command_socket_rejects_without_control_permission(message):
    connection = SimpleNamespace(send_command=AsyncMock())
    control = RobotControlState(timeout_seconds=60.0)
    websocket = fake_websocket([message], connection, control)

    asyncio.run(
        receive_motor_command(websocket, conn=fake_db(OPERATOR, None), token="t")
    )

    assert websocket.close.await_args.kwargs["code"] == 1008
    connection.send_command.assert_not_awaited()
    assert control.holder() is None


@pytest.mark.parametrize("message", [FORWARD, SPEED])
def test_operator_with_control_permission_can_send_commands(message):
    connection = SimpleNamespace(send_command=AsyncMock())
    websocket = fake_websocket([message], connection, RobotControlState(60.0))

    asyncio.run(
        receive_motor_command(websocket, conn=fake_db(OPERATOR, GRANTED), token="t")
    )

    websocket.close.assert_not_awaited()
    connection.send_command.assert_awaited_once()


@pytest.mark.parametrize("message", [FORWARD, SPEED])
def test_revoked_permission_closes_command_socket(monkeypatch, message):
    ticks = iter([0.0, 61.0])
    monkeypatch.setattr("app.web.router.monotonic", lambda: next(ticks))
    conn = fake_db(OPERATOR, GRANTED, OPERATOR, None)
    connection = SimpleNamespace(send_command=AsyncMock())
    control = RobotControlState(timeout_seconds=60.0)
    websocket = fake_websocket([message], connection, control)

    asyncio.run(receive_motor_command(websocket, conn=conn, token="t"))

    assert websocket.close.await_args.kwargs["code"] == 1008
    connection.send_command.assert_not_awaited()
    assert control.holder() is None
