from typing import Literal

from pydantic import BaseModel

from app.robot.schemas import MotorAction, RobotMode


class RobotSettings(BaseModel):
    robot_id: int
    wheel_radius_cm: float
    left_encoder_per_revolution: float
    right_encoder_per_revolution: float


class RobotConnectionStatus(BaseModel):
    jetson_status: Literal[0, 1]
    control_holder: str | None = None
    mode: RobotMode


class WebMotorCommand(BaseModel):
    type: Literal["motor_command"]
    command: MotorAction | Literal["stop"]
