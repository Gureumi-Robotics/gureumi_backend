CREATE TABLE IF NOT EXISTS robot_permissions (
    user_id    INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    robot_id   INTEGER NOT NULL REFERENCES robot_settings (robot_id),
    permission TEXT NOT NULL CHECK (permission IN ('view', 'control')),
    PRIMARY KEY (user_id, robot_id, permission)
);

-- 배포 전 동작 유지용 기존 사용자 권한 부여 (운영자: 조회·조작, 조회자: 조회, 관리자는 항상 전체 권한이라 제외)
INSERT INTO robot_permissions (user_id, robot_id, permission)
SELECT users.id, robot_settings.robot_id, permissions.permission
FROM users
CROSS JOIN robot_settings
CROSS JOIN (VALUES ('view'), ('control')) AS permissions (permission)
WHERE users.role = 'operator'
   OR (users.role = 'viewer' AND permissions.permission = 'view')
ON CONFLICT DO NOTHING;

GRANT SELECT, INSERT, DELETE ON robot_permissions TO gureumi_app;
-- 권한 조회 API의 등록 호기 목록 조회용
GRANT SELECT ON robot_settings TO gureumi_app;
