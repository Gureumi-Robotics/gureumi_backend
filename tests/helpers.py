import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

from fastapi import WebSocketDisconnect

from app.robot.service import RobotControlState
from app.web.router import receive_motor_command


def fake_db(*users):
    cursor = SimpleNamespace(fetchone=AsyncMock(side_effect=users))
    return SimpleNamespace(execute=AsyncMock(return_value=cursor))


def fake_websocket(messages, connection, control):
    return SimpleNamespace(
        app=SimpleNamespace(
            state=SimpleNamespace(
                robot_connection=connection,
                robot_control=control,
            )
        ),
        accept=AsyncMock(),
        close=AsyncMock(),
        receive_json=AsyncMock(side_effect=[*messages, WebSocketDisconnect()]),
    )


def run_commands(messages, connection, control=None):
    control = control or RobotControlState(timeout_seconds=60.0)
    websocket = fake_websocket(messages, connection, control)
    conn = fake_db({"id": 1, "username": "jisoo"})
    asyncio.run(receive_motor_command(websocket, conn=conn, token="session-token"))
    websocket.accept.assert_awaited_once()
