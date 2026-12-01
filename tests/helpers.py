import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

from fastapi import WebSocketDisconnect

from app.robot.service import RobotControlState, RobotModeState
from app.web.router import receive_motor_command


def fake_db(*users):
    cursor = SimpleNamespace(fetchone=AsyncMock(side_effect=users))
    return SimpleNamespace(execute=AsyncMock(return_value=cursor))


def fake_websocket(messages, connection, control, mode=None):
    mode = mode or RobotModeState(switch_timeout_seconds=5.0)

    return SimpleNamespace(
        app=SimpleNamespace(
            state=SimpleNamespace(
                robot_connection=connection,
                robot_control=control,
                robot_mode=mode,
            )
        ),
        accept=AsyncMock(),
        close=AsyncMock(),
        receive_json=AsyncMock(side_effect=[*messages, WebSocketDisconnect()]),
    )


def run_commands(messages, connection, control=None, mode=None):
    control = control or RobotControlState(timeout_seconds=60.0)
    mode = mode or RobotModeState(switch_timeout_seconds=5.0)
    websocket = fake_websocket(messages, connection, control, mode)
    conn = fake_db({"id": 1, "username": "jisoo"})
    asyncio.run(receive_motor_command(websocket, conn=conn, token="session-token"))
    websocket.accept.assert_awaited_once()

    return mode
