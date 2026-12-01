from typing import Literal

from pydantic import BaseModel

from app.robot.schemas import MotorAction, RobotMode


class RobotConnectionStatus(BaseModel):
    jetson_status: Literal[0, 1]
    control_holder: str | None = None
    mode: RobotMode


class WebMotorCommand(BaseModel):
    type: Literal["motor_command"]
    command: MotorAction | Literal["stop"]
