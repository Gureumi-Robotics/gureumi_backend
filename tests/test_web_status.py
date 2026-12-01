import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

from app.robot.schemas import RobotMode
from app.robot.service import RobotControlState, RobotModeState
from app.web.router import provide_robot_status


def run_status(jetson_status, control, mode=None):
    mode = mode or RobotModeState(switch_timeout_seconds=5.0)
    websocket = SimpleNamespace(
        app=SimpleNamespace(
            state=SimpleNamespace(
                robot_signal=SimpleNamespace(current_status=lambda: jetson_status),
                robot_control=control,
                robot_mode=mode,
            )
        ),
        accept=AsyncMock(),
        send_json=AsyncMock(),
        receive=AsyncMock(return_value={"type": "websocket.disconnect"}),
    )
    asyncio.run(provide_robot_status(websocket))
    websocket.accept.assert_awaited_once()
    return websocket.send_json.await_args.args[0]


def test_status_includes_control_holder():
    control = RobotControlState(timeout_seconds=60.0)
    control.acquire("jisoo")

    message = run_status(1, control)

    assert message == {
        "jetson_status": 1,
        "control_holder": "jisoo",
        "mode": "manual",
    }


def test_control_holder_is_none_when_nobody_holds_it():
    control = RobotControlState(timeout_seconds=60.0)

    message = run_status(0, control)

    assert message == {
        "jetson_status": 0,
        "control_holder": None,
        "mode": "manual",
    }


def test_control_holder_is_none_after_expiry():
    now = [0.0]
    control = RobotControlState(timeout_seconds=60.0, clock=lambda: now[0])
    control.acquire("jisoo")
    now[0] = 61.0

    message = run_status(1, control)

    assert message == {
        "jetson_status": 1,
        "control_holder": None,
        "mode": "manual",
    }


def test_status_shows_switching_while_waiting_for_the_robot():
    control = RobotControlState(timeout_seconds=60.0)
    mode = RobotModeState(switch_timeout_seconds=5.0)
    mode.start_switch(RobotMode.AUTO)

    message = run_status(1, control, mode)

    assert message["mode"] == "switching"


def test_status_shows_auto_after_the_robot_confirms():
    control = RobotControlState(timeout_seconds=60.0)
    mode = RobotModeState(switch_timeout_seconds=5.0)
    mode.start_switch(RobotMode.AUTO)
    mode.confirm(RobotMode.AUTO)

    message = run_status(1, control, mode)

    assert message["mode"] == "auto"
