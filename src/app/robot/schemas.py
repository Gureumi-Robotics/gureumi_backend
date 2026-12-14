from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field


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


class JetsonHeartbeat(BaseModel):
    jetson_status: int = Field(strict=True, ge=1, le=1)
    mode: Literal[RobotMode.MANUAL, RobotMode.AUTO]


class MotorCommand(BaseModel):
    type: Literal["motor_command"]
    command: MotorAction


class SpeedCommand(BaseModel):
    type: Literal["speed_command"]
    speed_level: Literal["low", "normal", "high"]


class ModeCommand(BaseModel):
    type: Literal["mode_command"]
    mode: Literal[RobotMode.MANUAL, RobotMode.AUTO]
