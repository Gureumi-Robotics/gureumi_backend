import asyncio
from json import JSONDecodeError
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from fastapi import WebSocketDisconnect

from app.robot.router import receive_robot_signal
from app.robot.schemas import ModeCommand, RobotMode
from app.robot.service import RobotConnection, RobotModeState, RobotSignalState


DEVICE = {
    "type": "device",
    "data": {
        "jetson_status": 1,
        "stm32_status": 1,
        "mode": "auto",
        "lidar_connected": True,
        "lidar_status": 0,
        "lidar_error_code": -1,
        "camera_connected": True,
        "camera_temperature_status": 3,
    },
}


def run_messages(messages, mode, *, signal=None) -> RobotSignalState:
    if signal is None:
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


def test_heartbeat_records_status_and_reports_mode():
    mode = MagicMock()

    signal = run_messages([{"jetson_status": 1, "mode": "auto"}], mode)

    assert signal.current_status() == 1
    mode.confirm.assert_called_once_with(RobotMode.AUTO)
    mode.fail.assert_not_called()


def test_heartbeat_without_mode_is_ignored():
    mode = MagicMock()

    signal = run_messages([{"jetson_status": 1}], mode)

    assert signal.current_status() == 0
    mode.confirm.assert_not_called()


def test_broken_messages_are_ignored_and_connection_stays_open():
    mode = MagicMock()

    signal = run_messages(
        [
            JSONDecodeError("invalid JSON", "{", 1),
            {"jetson_status": 1, "mode": "switching"},
            {"type": "unknown"},
            {"type": "device", "data": {"jetson_status": True, "mode": "auto"}},
            ["not", "a", "dict"],
            {"jetson_status": 1, "mode": "manual"},
        ],
        mode,
    )

    assert signal.current_status() == 1
    mode.confirm.assert_called_once_with(RobotMode.MANUAL)
    mode.fail.assert_not_called()


def test_only_online_device_updates_heartbeat_and_confirms_mode():
    now = 100.0
    signal = RobotSignalState(timeout_seconds=5.0, clock=lambda: now)
    mode = MagicMock()
    offline_device = {**DEVICE, "data": {**DEVICE["data"], "jetson_status": 0}}

    run_messages([DEVICE], mode, signal=signal)
    now = 104.999
    run_messages([offline_device], mode, signal=signal)

    mode.confirm.assert_called_once_with(RobotMode.AUTO)
    assert signal.current_status() == 1
    now = 105.0
    assert signal.current_status() == 0


def test_device_confirms_an_in_progress_mode_switch():
    mode = RobotModeState(switch_timeout_seconds=5.0)
    assert mode.start_switch(RobotMode.AUTO)
    seen_modes = []

    def record_mode_before_reset():
        seen_modes.append(mode.current())
        mode.reset()

    run_messages(
        [DEVICE],
        mode=SimpleNamespace(confirm=mode.confirm, reset=record_mode_before_reset),
    )

    assert seen_modes == [RobotMode.AUTO]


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
