import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

from app.robot.schemas import RobotMode
from app.robot.service import RobotControlState, RobotModeState
from app.web.router import provide_robot_status
from helpers import fake_db

ADMIN = {"id": 1, "username": "jisoo", "role": "admin"}
OPERATOR = {"id": 2, "username": "minsu", "role": "operator"}
GRANTED = {"?column?": 1}
DISCONNECT = {"type": "websocket.disconnect"}


def status_websocket(jetson_status, control, mode=None, received=(DISCONNECT,)):
    return SimpleNamespace(
        app=SimpleNamespace(
            state=SimpleNamespace(
                robot_signal=SimpleNamespace(current_status=lambda: jetson_status),
                robot_control=control,
                robot_mode=mode or RobotModeState(switch_timeout_seconds=5.0),
            )
        ),
        accept=AsyncMock(),
        close=AsyncMock(),
        send_json=AsyncMock(),
        receive=AsyncMock(side_effect=received),
    )


def run_status(jetson_status, control, mode=None):
    websocket = status_websocket(jetson_status, control, mode)
    asyncio.run(provide_robot_status(websocket, conn=fake_db(ADMIN), token="t"))
    websocket.accept.assert_awaited_once()
    return websocket.send_json.await_args.args[0]


def test_status_socket_rejects_without_session():
    websocket = status_websocket(1, RobotControlState(timeout_seconds=60.0))

    asyncio.run(provide_robot_status(websocket, conn=fake_db(None), token=None))

    assert websocket.close.await_args.kwargs["code"] == 1008
    websocket.send_json.assert_not_awaited()


def test_status_socket_rejects_without_view_permission():
    websocket = status_websocket(1, RobotControlState(timeout_seconds=60.0))

    asyncio.run(
        provide_robot_status(websocket, conn=fake_db(OPERATOR, None), token="t")
    )

    assert websocket.close.await_args.kwargs["code"] == 1008
    websocket.send_json.assert_not_awaited()


def test_operator_with_view_permission_receives_status():
    websocket = status_websocket(1, RobotControlState(timeout_seconds=60.0))

    asyncio.run(
        provide_robot_status(websocket, conn=fake_db(OPERATOR, GRANTED), token="t")
    )

    websocket.close.assert_not_awaited()
    websocket.send_json.assert_awaited_once()


def test_revoked_view_permission_closes_status_socket(monkeypatch):
    ticks = iter([0.0, 1.0, 61.0])
    monkeypatch.setattr("app.web.router.monotonic", lambda: next(ticks))
    websocket = status_websocket(
        1, RobotControlState(timeout_seconds=60.0), received=[TimeoutError()]
    )
    conn = fake_db(OPERATOR, GRANTED, OPERATOR, None)

    asyncio.run(provide_robot_status(websocket, conn=conn, token="t"))

    websocket.send_json.assert_awaited_once()
    assert websocket.close.await_args.kwargs["code"] == 1008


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
