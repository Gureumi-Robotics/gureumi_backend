-- 호기 설정 항목 추가 (전체미팅 4회차 설정 항목 표, 기본값은 노션 기본값(안))
-- settings_version: 저장할 때마다 1씩 올라감. Jetson이 device 메시지로 보고한 값과 비교해 적용 여부를 판단
ALTER TABLE robot_settings
    ADD COLUMN IF NOT EXISTS max_speed_m_s                DOUBLE PRECISION NOT NULL DEFAULT 0.2 CHECK (max_speed_m_s > 0),
    ADD COLUMN IF NOT EXISTS gyro_y_offset_rad_s          DOUBLE PRECISION NOT NULL DEFAULT 0.008462,
    ADD COLUMN IF NOT EXISTS lidar_near_distance_cm       DOUBLE PRECISION NOT NULL DEFAULT 50.0 CHECK (lidar_near_distance_cm > 0),
    ADD COLUMN IF NOT EXISTS lrm_near_distance_mm         DOUBLE PRECISION NOT NULL DEFAULT 200.0 CHECK (lrm_near_distance_mm > 0),
    ADD COLUMN IF NOT EXISTS ultrasonic_fm_near_cm        DOUBLE PRECISION NOT NULL DEFAULT 30.0 CHECK (ultrasonic_fm_near_cm > 0),
    ADD COLUMN IF NOT EXISTS ultrasonic_fl_near_cm        DOUBLE PRECISION NOT NULL DEFAULT 30.0 CHECK (ultrasonic_fl_near_cm > 0),
    ADD COLUMN IF NOT EXISTS ultrasonic_fr_near_cm        DOUBLE PRECISION NOT NULL DEFAULT 30.0 CHECK (ultrasonic_fr_near_cm > 0),
    ADD COLUMN IF NOT EXISTS ultrasonic_lm_near_cm        DOUBLE PRECISION NOT NULL DEFAULT 30.0 CHECK (ultrasonic_lm_near_cm > 0),
    ADD COLUMN IF NOT EXISTS ultrasonic_rm_near_cm        DOUBLE PRECISION NOT NULL DEFAULT 30.0 CHECK (ultrasonic_rm_near_cm > 0),
    ADD COLUMN IF NOT EXISTS ultrasonic_bm_near_cm        DOUBLE PRECISION NOT NULL DEFAULT 30.0 CHECK (ultrasonic_bm_near_cm > 0),
    ADD COLUMN IF NOT EXISTS ultrasonic_bl_near_cm        DOUBLE PRECISION NOT NULL DEFAULT 30.0 CHECK (ultrasonic_bl_near_cm > 0),
    ADD COLUMN IF NOT EXISTS ultrasonic_br_near_cm        DOUBLE PRECISION NOT NULL DEFAULT 30.0 CHECK (ultrasonic_br_near_cm > 0),
    ADD COLUMN IF NOT EXISTS battery_low_voltage_v        DOUBLE PRECISION NOT NULL DEFAULT 11.0 CHECK (battery_low_voltage_v > 0),
    ADD COLUMN IF NOT EXISTS auto_return_battery_percent  DOUBLE PRECISION NOT NULL DEFAULT 20.0 CHECK (auto_return_battery_percent BETWEEN 0 AND 100),
    ADD COLUMN IF NOT EXISTS camera_warning_temperature_c DOUBLE PRECISION NOT NULL DEFAULT 60.0 CHECK (camera_warning_temperature_c > 0),
    ADD COLUMN IF NOT EXISTS video_before_seconds         INTEGER NOT NULL DEFAULT 30 CHECK (video_before_seconds >= 0),
    ADD COLUMN IF NOT EXISTS video_after_seconds          INTEGER NOT NULL DEFAULT 30 CHECK (video_after_seconds >= 0),
    ADD COLUMN IF NOT EXISTS settings_version             INTEGER NOT NULL DEFAULT 1 CHECK (settings_version >= 1);

GRANT UPDATE ON robot_settings TO gureumi_app;
