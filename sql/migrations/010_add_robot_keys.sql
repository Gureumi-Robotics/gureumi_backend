CREATE TABLE IF NOT EXISTS robot_keys (
    robot_id   INTEGER PRIMARY KEY REFERENCES robot_settings (robot_id),
    key_hash   TEXT NOT NULL UNIQUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 키 발급 스크립트도 앱 계정으로 실행하므로 INSERT, UPDATE 포함
GRANT SELECT, INSERT, UPDATE ON robot_keys TO gureumi_app;
