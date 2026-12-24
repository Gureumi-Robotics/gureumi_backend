from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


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


class TelemetryPayload(BaseModel):
    model_config = ConfigDict(strict=True)


class DeviceTelemetry(TelemetryPayload):
    jetson_status: int = Field(ge=0, le=1)
    mode: Literal[RobotMode.MANUAL, RobotMode.AUTO]
    stm32_status: int | None = Field(default=None, ge=0, le=1)
    lidar_connected: bool | None = None
    lidar_status: int | None = None
    lidar_error_code: int | None = None
    camera_connected: bool | None = None
    camera_temperature_status: int | None = None


class DeviceMessage(BaseModel):
    type: Literal["device"]
    data: DeviceTelemetry


class MotorCommand(BaseModel):
    type: Literal["motor_command"]
    command: MotorAction


class SpeedCommand(BaseModel):
    type: Literal["speed_command"]
    speed_level: Literal["low", "normal", "high"]


class ModeCommand(BaseModel):
    type: Literal["mode_command"]
    mode: Literal[RobotMode.MANUAL, RobotMode.AUTO]
