from typing import Literal

from pydantic import BaseModel

from app.robot.schemas import MotorAction


class RobotConnectionStatus(BaseModel):
    jetson_status: Literal[0, 1]


class WebMotorCommand(BaseModel):
    type: Literal["motor_command"]
    command: MotorAction | Literal["stop"]
