from typing import Literal

from pydantic import BaseModel

from app.robot.schemas import MotorAction, RobotMode


class RobotSettings(BaseModel):
    robot_id: int
    wheel_radius_cm: float
    left_encoder_per_revolution: float
    right_encoder_per_revolution: float
    max_speed_m_s: float
    gyro_y_offset_rad_s: float
    lidar_near_distance_cm: float
    lrm_near_distance_mm: float
    ultrasonic_fm_near_cm: float
    ultrasonic_fl_near_cm: float
    ultrasonic_fr_near_cm: float
    ultrasonic_lm_near_cm: float
    ultrasonic_rm_near_cm: float
    ultrasonic_bm_near_cm: float
    ultrasonic_bl_near_cm: float
    ultrasonic_br_near_cm: float
    battery_low_voltage_v: float
    auto_return_battery_percent: float
    camera_warning_temperature_c: float
    video_before_seconds: int
    video_after_seconds: int
    settings_version: int
    # 로봇이 마지막으로 보고한 설정 버전. 보고가 없으면 None
    applied_settings_version: int | None
    # 현재 사용자가 이 호기의 설정 수정 권한이 있는지
    can_edit: bool


class RobotConnectionStatus(BaseModel):
    jetson_status: Literal[0, 1]
    control_holder: str | None = None
    mode: RobotMode


class WebMotorCommand(BaseModel):
    type: Literal["motor_command"]
    command: MotorAction | Literal["stop"]
