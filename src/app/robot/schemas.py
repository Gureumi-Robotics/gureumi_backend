from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, TypeAdapter


# C1 드라이버가 한 번에 읽는 원본 스캔 버퍼의 점 개수.
MAX_LIDAR_SCAN_POINTS = 8_192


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
    # Jetson이 지금 적용 중인 설정 버전. 보고 전 Jetson과 호환되도록 없어도 받음
    settings_version: int | None = Field(default=None, ge=1)


class DriveTelemetry(TelemetryPayload):
    mode: Literal[RobotMode.MANUAL, RobotMode.AUTO]
    left_encoder_count: int = Field(ge=0, le=65_535)
    right_encoder_count: int = Field(ge=0, le=65_535)
    stm32_timestamp_ms: int = Field(ge=0, le=4_294_967_295)
    left_speed_m_s: FiniteFloat
    right_speed_m_s: FiniteFloat
    total_distance_m: FiniteFloat


class SensorTelemetry(TelemetryPayload):
    device_id: str = Field(min_length=1)


class SensorStamp(TelemetryPayload):
    sec: int
    nanosec: int = Field(ge=0, lt=1_000_000_000)


class Vector3(TelemetryPayload):
    x: FiniteFloat
    y: FiniteFloat
    z: FiniteFloat


class LidarScanTelemetry(SensorTelemetry):
    data_type: Literal["scan"]
    lidar_connected: bool
    lidar_status: int
    stamp: SensorStamp
    angle_min: FiniteFloat
    angle_max: FiniteFloat
    angle_increment: FiniteFloat
    time_increment: FiniteFloat
    scan_time: FiniteFloat
    range_min: FiniteFloat
    range_max: FiniteFloat
    ranges: list[FiniteFloat | None] = Field(max_length=MAX_LIDAR_SCAN_POINTS)
    intensities: list[FiniteFloat | None] = Field(max_length=MAX_LIDAR_SCAN_POINTS)


class ImuTelemetry(SensorTelemetry):
    data_type: Literal["imu"]
    stamp: SensorStamp
    angular_velocity: Vector3
    linear_acceleration: Vector3


class LrmTelemetry(SensorTelemetry):
    data_type: Literal["lrm"]
    distance_mm: int


class UltrasonicTelemetry(SensorTelemetry):
    data_type: Literal["distance"]
    cycle_sequence: int
    # 측정 시간 초과(0)와 범위 밖 거리도 cm 원본값으로 받는다.
    RM: FiniteFloat
    LM: FiniteFloat
    BM: FiniteFloat
    FM: FiniteFloat
    FR: FiniteFloat
    FL: FiniteFloat
    BR: FiniteFloat
    BL: FiniteFloat


class DeviceMessage(BaseModel):
    type: Literal["device"]
    data: DeviceTelemetry


class DriveMessage(BaseModel):
    type: Literal["drive"]
    data: DriveTelemetry


class LidarScanMessage(BaseModel):
    type: Literal["lidar_scan"]
    data: LidarScanTelemetry


class ImuMessage(BaseModel):
    type: Literal["imu"]
    data: ImuTelemetry


class LrmMessage(BaseModel):
    type: Literal["lrm"]
    data: LrmTelemetry


class UltrasonicMessage(BaseModel):
    type: Literal["ultrasonic"]
    data: UltrasonicTelemetry


type JetsonTelemetry = (
    DeviceMessage | DriveMessage | LidarScanMessage | ImuMessage | LrmMessage | UltrasonicMessage
)
jetson_telemetry = TypeAdapter(Annotated[JetsonTelemetry, Field(discriminator="type")])


class MotorCommand(BaseModel):
    type: Literal["motor_command"]
    command: MotorAction


class SpeedCommand(BaseModel):
    type: Literal["speed_command"]
    speed_level: Literal["low", "normal", "high"]


class ModeCommand(BaseModel):
    type: Literal["mode_command"]
    mode: Literal[RobotMode.MANUAL, RobotMode.AUTO]


class SettingsChangedCommand(BaseModel):
    # Jetson은 이 알림을 받으면 설정 조회 API로 최신 값을 다시 읽음
    type: Literal["settings_changed"] = "settings_changed"
    settings_version: int
