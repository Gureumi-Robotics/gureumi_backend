-- =========================
-- auth: 로그인
-- =========================

-- 사용자 계정
CREATE TABLE IF NOT EXISTS users (
    id            SERIAL PRIMARY KEY,
    username      TEXT NOT NULL UNIQUE,
    name          TEXT NOT NULL,
    role          TEXT NOT NULL DEFAULT 'viewer'
                  CHECK (role IN ('admin', 'operator', 'viewer')),
    password_hash TEXT NOT NULL,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_login_at TIMESTAMPTZ,
    created_by    INTEGER REFERENCES users (id) ON DELETE SET NULL,
    failed_login_count   INTEGER NOT NULL DEFAULT 0,
    locked_at            TIMESTAMPTZ,
    locked_reason        TEXT CHECK (locked_reason IN ('login_failed', 'admin')),
    must_change_password BOOLEAN NOT NULL DEFAULT false
);

-- 로그인 세션
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id    INTEGER NOT NULL UNIQUE REFERENCES users (id) ON DELETE CASCADE,
    expires_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 호기별 세팅 데이터. 기본값은 노션 설정 항목 표의 기본값(안)
-- settings_version: 저장할 때마다 1씩 올라감. Jetson이 보고한 값과 비교해 적용 여부를 판단
CREATE TABLE IF NOT EXISTS robot_settings
(
    robot_id                     INTEGER PRIMARY KEY,
    wheel_radius_cm              DOUBLE PRECISION NOT NULL CHECK ( wheel_radius_cm > 0 ),
    left_encoder_per_revolution  DOUBLE PRECISION NOT NULL CHECK (left_encoder_per_revolution > 0),
    right_encoder_per_revolution DOUBLE PRECISION NOT NULL CHECK (right_encoder_per_revolution > 0),
    max_speed_m_s                DOUBLE PRECISION NOT NULL DEFAULT 0.2 CHECK (max_speed_m_s > 0),
    gyro_y_offset_rad_s          DOUBLE PRECISION NOT NULL DEFAULT 0.008462,
    lidar_near_distance_cm       DOUBLE PRECISION NOT NULL DEFAULT 50.0 CHECK (lidar_near_distance_cm > 0),
    lrm_near_distance_mm         DOUBLE PRECISION NOT NULL DEFAULT 200.0 CHECK (lrm_near_distance_mm > 0),
    ultrasonic_fm_near_cm        DOUBLE PRECISION NOT NULL DEFAULT 30.0 CHECK (ultrasonic_fm_near_cm > 0),
    ultrasonic_fl_near_cm        DOUBLE PRECISION NOT NULL DEFAULT 30.0 CHECK (ultrasonic_fl_near_cm > 0),
    ultrasonic_fr_near_cm        DOUBLE PRECISION NOT NULL DEFAULT 30.0 CHECK (ultrasonic_fr_near_cm > 0),
    ultrasonic_lm_near_cm        DOUBLE PRECISION NOT NULL DEFAULT 30.0 CHECK (ultrasonic_lm_near_cm > 0),
    ultrasonic_rm_near_cm        DOUBLE PRECISION NOT NULL DEFAULT 30.0 CHECK (ultrasonic_rm_near_cm > 0),
    ultrasonic_bm_near_cm        DOUBLE PRECISION NOT NULL DEFAULT 30.0 CHECK (ultrasonic_bm_near_cm > 0),
    ultrasonic_bl_near_cm        DOUBLE PRECISION NOT NULL DEFAULT 30.0 CHECK (ultrasonic_bl_near_cm > 0),
    ultrasonic_br_near_cm        DOUBLE PRECISION NOT NULL DEFAULT 30.0 CHECK (ultrasonic_br_near_cm > 0),
    battery_low_voltage_v        DOUBLE PRECISION NOT NULL DEFAULT 11.0 CHECK (battery_low_voltage_v > 0),
    auto_return_battery_percent  DOUBLE PRECISION NOT NULL DEFAULT 20.0 CHECK (auto_return_battery_percent BETWEEN 0 AND 100),
    camera_warning_temperature_c DOUBLE PRECISION NOT NULL DEFAULT 60.0 CHECK (camera_warning_temperature_c > 0),
    video_before_seconds         INTEGER NOT NULL DEFAULT 30 CHECK (video_before_seconds >= 0),
    video_after_seconds          INTEGER NOT NULL DEFAULT 30 CHECK (video_after_seconds >= 0),
    settings_version             INTEGER NOT NULL DEFAULT 1 CHECK (settings_version >= 1)
);

-- 101호기 초기값
INSERT INTO robot_settings (robot_id,
                            wheel_radius_cm,
                            left_encoder_per_revolution,
                            right_encoder_per_revolution)
VALUES (101, 8.25, 1320.0, 1320.0)
ON CONFLICT (robot_id) DO NOTHING;

CREATE TABLE IF NOT EXISTS deliveries (
    id           SERIAL PRIMARY KEY,
    origin       TEXT NOT NULL,
    destination  TEXT NOT NULL,
    waypoints    TEXT[] NOT NULL DEFAULT '{}',
    item         TEXT,
    memo         TEXT,
    priority     TEXT NOT NULL DEFAULT 'normal'
                 CHECK (priority IN ('normal', 'urgent')),
    status       TEXT NOT NULL DEFAULT 'waiting'
                 CHECK (status IN ('waiting', 'moving', 'arrived', 'completed', 'canceled', 'failed')),
    robot_id     INTEGER,
    requested_by INTEGER NOT NULL REFERENCES users (id),
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    assigned_at  TIMESTAMPTZ
);

CREATE UNIQUE INDEX IF NOT EXISTS deliveries_one_active_per_robot
    ON deliveries (robot_id)
    WHERE status IN ('waiting', 'moving', 'arrived');

-- 사용자별 호기 권한 (view: 조회, control: 조작, settings: 설정 수정)
CREATE TABLE IF NOT EXISTS robot_permissions (
    user_id    INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    robot_id   INTEGER NOT NULL REFERENCES robot_settings (robot_id),
    permission TEXT NOT NULL CHECK (permission IN ('view', 'control', 'settings')),
    PRIMARY KEY (user_id, robot_id, permission)
);

-- 호기별 Jetson 접속 키 (원문 없이 해시만 저장)
CREATE TABLE IF NOT EXISTS robot_keys (
    robot_id   INTEGER PRIMARY KEY REFERENCES robot_settings (robot_id),
    key_hash   TEXT NOT NULL UNIQUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
