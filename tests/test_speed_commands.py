import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from app.robot.schemas import SpeedCommand
from app.robot.service import RobotConnection, RobotControlState, RobotUnavailableError
from app.web.router import receive_motor_command
from helpers import fake_db, fake_websocket, run_commands


@pytest.mark.parametrize("level", ["low", "normal", "high"])
def test_speed_command_reaches_robot_as_specified(level):
    socket = SimpleNamespace(send_json=AsyncMock())
    connection = RobotConnection()
    connection.register(socket, 101)
    message = {"type": "speed_command", "speed_level": level}

    run_commands([message], connection)

    socket.send_json.assert_awaited_once_with(message)


@pytest.mark.parametrize(
    "invalid",
    [
        {},
        {"speed_level": "medium"},
        {"speed_level": "LOW"},
        {"speed_level": ""},
        {"speed_level": None},
        {"speed_level": True},
        {"speed_level": 1},
        {"speed_level": 0.5},
        {"speed_level": []},
        {"speed_level": {}},
        {"data": {"speed_level": "normal"}},
    ],
)
def test_invalid_speed_does_not_interrupt_later_commands(invalid):
    invalid = {"type": "speed_command", **invalid}
    with pytest.raises(ValidationError):
        SpeedCommand.model_validate(invalid)
    connection = SimpleNamespace(send_command=AsyncMock())
    valid = {"type": "speed_command", "speed_level": "normal"}

    run_commands([invalid, valid], connection)

    connection.send_command.assert_awaited_once()
    assert connection.send_command.await_args.args[0].model_dump(mode="json") == valid


def test_speed_without_control_is_not_forwarded():
    control = RobotControlState(timeout_seconds=60)
    control.acquire("someone-else")
    connection = SimpleNamespace(send_command=AsyncMock())

    run_commands(
        [{"type": "speed_command", "speed_level": "high"}], connection, control
    )

    connection.send_command.assert_not_awaited()
    assert control.holder() == "someone-else"


def test_speed_command_requires_valid_session():
    connection = SimpleNamespace(send_command=AsyncMock())
    control = RobotControlState(timeout_seconds=60)
    websocket = fake_websocket(
        [{"type": "speed_command", "speed_level": "high"}],
        connection,
        control,
    )

    asyncio.run(receive_motor_command(websocket, conn=fake_db(None), token="expired"))

    websocket.close.assert_awaited_once_with(code=1008)
    connection.send_command.assert_not_awaited()
    assert control.holder() is None


def test_unavailable_robot_does_not_replay_speed_after_reconnecting():
    socket = SimpleNamespace(send_json=AsyncMock())
    connection = RobotConnection()
    real_send = connection.send_command

    async def send_and_connect(command):
        try:
            await real_send(command)
        except RobotUnavailableError:
            connection.register(socket, 101)
            raise

    connection.send_command = send_and_connect
    run_commands(
        [
            {"type": "speed_command", "speed_level": "high"},
            {"type": "speed_command", "speed_level": "low"},
            {"type": "motor_command", "command": "stop"},
            {"type": "motor_command", "command": "forward"},
        ],
        connection,
    )

    assert [call.args[0] for call in socket.send_json.await_args_list] == [
        {"type": "speed_command", "speed_level": "low"},
        {"type": "motor_command", "command": "forward"},
    ]
