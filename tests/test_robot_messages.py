import asyncio
from json import JSONDecodeError
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import WebSocketDisconnect
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.main import app
from app.robot.router import receive_robot_signal
from app.robot.schemas import MAX_LIDAR_SCAN_POINTS, ModeCommand, RobotMode, jetson_telemetry
from app.robot.service import RobotConnection, RobotModeState, RobotSignalState, RobotTelemetryState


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
        "settings_version": 1,
    },
}
DRIVE = {
    "type": "drive",
    "data": {
        "mode": "auto",
        "left_encoder_count": 42,
        "right_encoder_count": 68,
        "stm32_timestamp_ms": 12400,
        "left_speed_m_s": -0.3,
        "right_speed_m_s": 0.4,
        "total_distance_m": 9.1,
    },
}
LIDAR = {
    "type": "lidar_scan",
    "data": {
        "device_id": "lidar_01",
        "data_type": "scan",
        "lidar_connected": True,
        "lidar_status": 0,
        "stamp": {"sec": 12, "nanosec": 100},
        "angle_min": -3.14,
        "angle_max": 3.14,
        "angle_increment": 0.01,
        "time_increment": 0.0001,
        "scan_time": 0.1,
        "range_min": 0.15,
        "range_max": 12.0,
        "ranges": [0.5, None, 1.0],
        "intensities": [],
    },
}
IMU = {
    "type": "imu",
    "data": {
        "device_id": "depth_camera_01",
        "data_type": "imu",
        "stamp": {"sec": 12, "nanosec": 200},
        "angular_velocity": {"x": 0.1, "y": 0.2, "z": 0.3},
        "linear_acceleration": {"x": 0.0, "y": 0.0, "z": 9.81},
    },
}
LRM = {
    "type": "lrm",
    "data": {"device_id": "depth_camera_01", "data_type": "lrm", "distance_mm": 0},
}
ULTRASONIC = {
    "type": "ultrasonic",
    "data": {
        "device_id": "ultrasonic_01",
        "data_type": "distance",
        "cycle_sequence": 12,
        "RM": 86.14,
        "LM": 83.07,
        "BM": 20.69,
        "FM": 0,
        "FR": 492.59,
        "FL": 47.98,
        "BR": 43.57,
        "BL": 20.81,
    },
}


def run_messages(messages, mode, *, signal=None, telemetry=None) -> RobotSignalState:
    if signal is None:
        signal = RobotSignalState(timeout_seconds=5.0)
    if telemetry is None:
        telemetry = RobotTelemetryState()
    websocket = SimpleNamespace(
        app=SimpleNamespace(
            state=SimpleNamespace(
                robot_signal=signal,
                robot_connection=RobotConnection(),
                robot_mode=mode,
                robot_telemetry=telemetry,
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
            {"type": "lidar_scan", "data": {"device_id": "lidar_01"}},
            ["not", "a", "dict"],
            {"jetson_status": 1, "mode": "manual"},
        ],
        mode,
    )

    assert signal.current_status() == 1
    mode.confirm.assert_called_once_with(RobotMode.MANUAL)
    mode.fail.assert_not_called()


def test_rejected_messages_log_fields_with_rate_limit(caplog, monkeypatch):
    ticks = iter([100.0, 100.1, 105.0])
    monkeypatch.setattr("app.robot.router.monotonic", lambda: next(ticks))
    invalid_device = {"type": "device", "data": {"jetson_status": 1, "mode": "raw-payload"}}

    run_messages(
        [invalid_device, invalid_device, JSONDecodeError("invalid JSON", "{", 1), DEVICE],
        MagicMock(),
    )

    warnings = [
        record
        for record in caplog.records
        if record.name == "gureumi.robot" and record.levelname == "WARNING"
    ]
    assert [record.getMessage() for record in warnings] == [
        "Jetson 메시지 거절 type='device' fields=device.data.mode",
        "Jetson 메시지 거절 type=None fields=<json>",
    ]
    assert all(record.robot_id == 101 for record in warnings)


def test_robot_websocket_receives_all_telemetry_and_updates_latest_values(caplog):
    packets = (DEVICE, DRIVE, LIDAR, IMU, LRM, ULTRASONIC)
    new_drive = {**DRIVE, "data": {**DRIVE["data"], "total_distance_m": 10.5}}

    with TestClient(app) as client:
        with client.websocket_connect("/ws/robot?robot_id=101") as websocket:
            for packet in packets:
                websocket.send_json(packet)
            websocket.send_json(new_drive)

        telemetry = app.state.robot_telemetry
        for packet in (DEVICE, new_drive, LIDAR, IMU, LRM, ULTRASONIC):
            actual = telemetry.latest(101, packet["type"], packet["data"].get("device_id"))
            assert actual is not None
            assert actual.message.model_dump(mode="json") == packet
        assert app.state.robot_signal.current_status() == 1

    first_received = [
        record.getMessage()
        for record in caplog.records
        if record.name == "gureumi.robot" and record.getMessage().startswith("Jetson 메시지 첫 수신")
    ]
    assert first_received == [f"Jetson 메시지 첫 수신 type={packet['type']}" for packet in packets]


def test_ultrasonic_replaces_latest_complete_cycle():
    telemetry = RobotTelemetryState()
    mode = MagicMock()
    next_cycle = {
        **ULTRASONIC,
        "data": {**ULTRASONIC["data"], "cycle_sequence": 13, "RM": 90.0},
    }
    incomplete_data = next_cycle["data"].copy()
    del incomplete_data["BL"]
    incomplete_cycle = {**next_cycle, "data": incomplete_data}

    signal = run_messages([ULTRASONIC, incomplete_cycle], mode, telemetry=telemetry)

    latest = telemetry.latest(101, "ultrasonic", "ultrasonic_01")
    assert latest is not None
    assert latest.message.model_dump(mode="json") == ULTRASONIC
    assert signal.current_status() == 0
    mode.confirm.assert_not_called()

    run_messages([next_cycle], mode, telemetry=telemetry)

    latest = telemetry.latest(101, "ultrasonic", "ultrasonic_01")
    assert latest is not None
    assert latest.message.model_dump(mode="json") == next_cycle


def test_only_online_device_updates_heartbeat_and_confirms_mode():
    now = 100.0
    signal = RobotSignalState(timeout_seconds=5.0, clock=lambda: now)
    mode = MagicMock()
    offline_device = {**DEVICE, "data": {**DEVICE["data"], "jetson_status": 0}}
    telemetry = RobotTelemetryState()

    run_messages([DEVICE], mode, signal=signal, telemetry=telemetry)
    now = 104.999
    run_messages([offline_device, DRIVE, LIDAR, IMU, LRM], mode, signal=signal, telemetry=telemetry)

    mode.confirm.assert_called_once_with(RobotMode.AUTO)
    assert signal.current_status() == 1
    assert telemetry.latest(101, "device").message.data.jetson_status == 0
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


def test_sensor_stamps_deduplicate_per_robot_and_device():
    now = 100.0
    telemetry = RobotTelemetryState(clock=lambda: now)

    for packet in (LIDAR, IMU):
        message = jetson_telemetry.validate_python(packet)
        kind = message.type
        device = message.data.device_id
        telemetry.record(101, message)

        original = telemetry.latest(101, kind, device)
        now += 1
        telemetry.record(101, message)
        telemetry.record(102, message)
        other_device = {**packet, "data": {**packet["data"], "device_id": "spare"}}
        telemetry.record(101, jetson_telemetry.validate_python(other_device))
        assert telemetry.latest(101, kind, device) == original
        assert telemetry.latest(102, kind, device).received_at == now
        assert telemetry.latest(101, kind, "spare").received_at == now

        newer = {**packet, "data": {**packet["data"], "stamp": {"sec": 13, "nanosec": 0}}}
        telemetry.record(101, jetson_telemetry.validate_python(newer))
        latest = telemetry.latest(101, kind, device)
        assert latest.received_at == now
        assert latest.message.data.stamp.sec == 13


def test_repeated_lidar_stamp_updates_health_and_connection_only():
    now = 100.0
    telemetry = RobotTelemetryState(clock=lambda: now)
    mode = MagicMock()
    scan_repeated_after_disconnect = {
        **LIDAR,
        "data": {
            **LIDAR["data"],
            "lidar_connected": False,
            "lidar_status": 2,
            "ranges": [9.0],
            "intensities": [42.0],
        },
    }

    run_messages([LIDAR], mode, telemetry=telemetry)
    now = 101.0
    run_messages([scan_repeated_after_disconnect], mode, telemetry=telemetry)

    scan = telemetry.latest(101, "lidar_scan", "lidar_01")
    assert scan is not None
    assert scan.received_at == 100.0
    assert scan.message.model_dump(mode="json") == {
        **LIDAR,
        "data": {**LIDAR["data"], "lidar_connected": False, "lidar_status": 2},
    }


@pytest.mark.parametrize("field", ["ranges", "intensities"])
def test_lidar_scan_limits_each_sample_array(field):
    samples = [1.0] * MAX_LIDAR_SCAN_POINTS
    at_limit = {**LIDAR, "data": {**LIDAR["data"], field: samples}}
    parser_result = jetson_telemetry.validate_python(at_limit)
    assert len(getattr(parser_result.data, field)) == MAX_LIDAR_SCAN_POINTS

    above_limit = {**LIDAR, "data": {**LIDAR["data"], field: [*samples, 1.0]}}
    with pytest.raises(ValidationError) as error:
        jetson_telemetry.validate_python(above_limit)

    details = error.value.errors(include_input=False)
    assert [(item["loc"], item["type"]) for item in details] == [
        (("lidar_scan", "data", field), "too_long"),
    ]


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
