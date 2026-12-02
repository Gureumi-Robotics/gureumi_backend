from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field


class JetsonHeartbeat(BaseModel):
    jetson_status: int = Field(strict=True, ge=1, le=1)


class MotorAction(StrEnum):
    FORWARD = "forward"
    FORWARD_LEFT = "forward_left"
    FORWARD_RIGHT = "forward_right"
    BACKWARD = "backward"
    BACKWARD_LEFT = "backward_left"
    BACKWARD_RIGHT = "backward_right"


class RobotMode(StrEnum):
    MANUAL = "manual"
    SWITCHING = "switching"
    AUTO = "auto"


class MotorCommand(BaseModel):
    type: Literal["motor_command"]
    command: MotorAction


class ModeCommand(BaseModel):
    type: Literal["mode_command"]
    mode: Literal[RobotMode.MANUAL, RobotMode.AUTO]


class ModeResult(BaseModel):
    type: Literal["mode_result"]
    mode: Literal[RobotMode.MANUAL, RobotMode.AUTO]
    result: Literal["ok", "fail"]
