import pytest

from app.robot.schemas import RobotMode
from app.robot.service import RobotModeState


class FakeClock:
    def __init__(self, now: float = 0.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def make_state(timeout: float = 5.0) -> tuple[RobotModeState, FakeClock]:
    clock = FakeClock()

    return RobotModeState(switch_timeout_seconds=timeout, clock=clock), clock


@pytest.mark.parametrize("timeout", [0, -1, float("nan"), float("inf")])
def test_timeout_must_be_positive_and_finite(timeout):
    with pytest.raises(ValueError):
        RobotModeState(switch_timeout_seconds=timeout)


def test_starts_in_manual():
    state, _ = make_state()

    assert state.current() is RobotMode.MANUAL
    assert state.is_manual()


def test_switch_goes_through_switching_before_confirm():
    state, _ = make_state()

    assert state.start_switch(RobotMode.AUTO)
    assert state.current() is RobotMode.SWITCHING
    assert not state.is_manual()

    assert state.confirm(RobotMode.AUTO)
    assert state.current() is RobotMode.AUTO
    assert not state.is_manual()


def test_switch_back_to_manual():
    state, _ = make_state()
    state.start_switch(RobotMode.AUTO)
    state.confirm(RobotMode.AUTO)

    assert state.start_switch(RobotMode.MANUAL)
    assert state.confirm(RobotMode.MANUAL)
    assert state.current() is RobotMode.MANUAL


def test_second_request_while_switching_is_rejected():
    state, _ = make_state()
    state.start_switch(RobotMode.AUTO)

    assert not state.start_switch(RobotMode.AUTO)
    assert not state.start_switch(RobotMode.MANUAL)
    assert state.current() is RobotMode.SWITCHING


def test_switch_to_current_mode_is_rejected():
    state, _ = make_state()

    assert not state.start_switch(RobotMode.MANUAL)
    assert state.current() is RobotMode.MANUAL


def test_switching_is_not_a_valid_target():
    state, _ = make_state()

    assert not state.start_switch(RobotMode.SWITCHING)
    assert state.current() is RobotMode.MANUAL


def test_timeout_returns_to_previous_mode():
    state, clock = make_state(timeout=5.0)
    state.start_switch(RobotMode.AUTO)

    clock.advance(4.9)
    assert state.current() is RobotMode.SWITCHING

    clock.advance(0.1)
    assert state.current() is RobotMode.MANUAL


def test_switch_can_start_again_after_timeout():
    state, clock = make_state(timeout=5.0)
    state.start_switch(RobotMode.AUTO)
    clock.advance(5.0)

    assert state.start_switch(RobotMode.AUTO)
    assert state.current() is RobotMode.SWITCHING


def test_confirm_after_timeout_is_rejected():
    state, clock = make_state(timeout=5.0)
    state.start_switch(RobotMode.AUTO)
    clock.advance(5.0)

    assert not state.confirm(RobotMode.AUTO)
    assert state.current() is RobotMode.MANUAL


def test_confirm_with_other_mode_keeps_switching():
    state, _ = make_state()
    state.start_switch(RobotMode.AUTO)

    assert not state.confirm(RobotMode.MANUAL)
    assert state.current() is RobotMode.SWITCHING


def test_confirm_without_switch_is_rejected():
    state, _ = make_state()

    assert not state.confirm(RobotMode.AUTO)
    assert state.current() is RobotMode.MANUAL


def test_fail_keeps_previous_mode():
    state, _ = make_state()
    state.start_switch(RobotMode.AUTO)
    state.confirm(RobotMode.AUTO)
    state.start_switch(RobotMode.MANUAL)

    assert state.fail()
    assert state.current() is RobotMode.AUTO


def test_fail_without_switch_does_nothing():
    state, _ = make_state()

    assert not state.fail()
    assert state.current() is RobotMode.MANUAL


def test_reset_cancels_switch_and_returns_to_manual():
    state, _ = make_state()
    state.start_switch(RobotMode.AUTO)
    state.confirm(RobotMode.AUTO)
    state.start_switch(RobotMode.MANUAL)

    state.reset()

    assert state.current() is RobotMode.MANUAL
    assert state.is_manual()


def test_reset_from_auto_returns_to_manual():
    state, _ = make_state()
    state.start_switch(RobotMode.AUTO)
    state.confirm(RobotMode.AUTO)

    state.reset()

    assert state.current() is RobotMode.MANUAL
