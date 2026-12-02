from types import SimpleNamespace
from unittest.mock import AsyncMock

from app.robot.schemas import RobotMode
from app.robot.service import RobotControlState, RobotModeState, RobotUnavailableError
from helpers import run_commands

TO_AUTO = {"type": "mode_command", "mode": "auto"}


def test_mode_command_reaches_the_robot_and_waits_for_the_answer():
    connection = SimpleNamespace(send_command=AsyncMock())

    mode = run_commands([TO_AUTO], connection)

    assert connection.send_command.await_args.args[0].model_dump(mode="json") == {
        "type": "mode_command",
        "mode": "auto",
    }
    assert mode.current() is RobotMode.SWITCHING


def test_switch_is_cancelled_when_the_robot_is_gone():
    connection = SimpleNamespace(
        send_command=AsyncMock(side_effect=RobotUnavailableError())
    )

    mode = run_commands([TO_AUTO], connection)

    assert mode.current() is RobotMode.MANUAL


def test_switch_is_rejected_without_the_control_lease():
    connection = SimpleNamespace(send_command=AsyncMock())
    control = RobotControlState(timeout_seconds=60.0)
    control.acquire("semi")

    mode = run_commands([TO_AUTO], connection, control=control)

    connection.send_command.assert_not_awaited()
    assert mode.current() is RobotMode.MANUAL


def test_repeated_requests_reach_the_robot_once():
    connection = SimpleNamespace(send_command=AsyncMock())

    mode = run_commands([TO_AUTO, TO_AUTO, TO_AUTO], connection)

    connection.send_command.assert_awaited_once()
    assert mode.current() is RobotMode.SWITCHING


def test_unknown_mode_is_ignored():
    connection = SimpleNamespace(send_command=AsyncMock())

    mode = run_commands([{"type": "mode_command", "mode": "switching"}], connection)

    connection.send_command.assert_not_awaited()
    assert mode.current() is RobotMode.MANUAL


def test_motor_commands_still_work_alongside_mode_commands():
    connection = SimpleNamespace(send_command=AsyncMock())
    mode = RobotModeState(switch_timeout_seconds=5.0)

    run_commands(
        [TO_AUTO, {"type": "motor_command", "command": "forward"}],
        connection,
        mode=mode,
    )

    sent = [
        call.args[0].model_dump(mode="json")
        for call in connection.send_command.await_args_list
    ]
    assert sent == [
        {"type": "mode_command", "mode": "auto"},
        {"type": "motor_command", "command": "forward"},
    ]
