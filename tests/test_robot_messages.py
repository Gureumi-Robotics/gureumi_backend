import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from fastapi import WebSocketDisconnect

from app.robot.router import receive_robot_signal
from app.robot.schemas import ModeCommand, RobotMode
from app.robot.service import RobotConnection, RobotModeState, RobotSignalState


def run_messages(messages, mode) -> RobotSignalState:
    signal = RobotSignalState(timeout_seconds=5.0)
    websocket = SimpleNamespace(
        app=SimpleNamespace(
            state=SimpleNamespace(
                robot_signal=signal,
                robot_connection=RobotConnection(),
                robot_mode=mode,
            )
        ),
        accept=AsyncMock(),
        close=AsyncMock(),
        receive_json=AsyncMock(side_effect=[*messages, WebSocketDisconnect()]),
    )
    asyncio.run(receive_robot_signal(websocket, robot_id=101))

    return signal


def test_mode_result_ok_confirms_the_mode():
    mode = MagicMock()

    run_messages([{"type": "mode_result", "mode": "auto", "result": "ok"}], mode)

    mode.confirm.assert_called_once_with(RobotMode.AUTO)
    mode.fail.assert_not_called()


def test_mode_result_fail_keeps_the_previous_mode():
    mode = MagicMock()

    run_messages([{"type": "mode_result", "mode": "auto", "result": "fail"}], mode)

    mode.fail.assert_called_once()
    mode.confirm.assert_not_called()


def test_heartbeat_is_still_recorded():
    mode = MagicMock()

    signal = run_messages([{"jetson_status": 1}], mode)

    assert signal.current_status() == 1
    mode.confirm.assert_not_called()
    mode.fail.assert_not_called()


def test_broken_messages_are_ignored_and_connection_stays_open():
    mode = MagicMock()

    signal = run_messages(
        [
            {"type": "mode_result", "mode": "auto"},
            {"type": "unknown"},
            ["not", "a", "dict"],
            {"jetson_status": 1},
        ],
        mode,
    )

    assert signal.current_status() == 1
    mode.confirm.assert_not_called()
    mode.fail.assert_not_called()


def test_disconnect_resets_mode_to_manual():
    mode = RobotModeState(switch_timeout_seconds=5.0)
    mode.start_switch(RobotMode.AUTO)
    mode.confirm(RobotMode.AUTO)

    run_messages([], mode)

    assert mode.is_manual()


def test_mode_command_is_sent_as_plain_json():
    command = ModeCommand(type="mode_command", mode=RobotMode.AUTO)

    assert command.model_dump(mode="json") == {
        "type": "mode_command",
        "mode": "auto",
    }
