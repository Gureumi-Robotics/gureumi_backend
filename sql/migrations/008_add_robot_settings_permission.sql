-- 호기 권한 종류에 설정 수정(settings) 추가. 기존 사용자에게는 부여하지 않음 (관리자가 직접 부여)
ALTER TABLE robot_permissions
    DROP CONSTRAINT robot_permissions_permission_check,
    ADD CONSTRAINT robot_permissions_permission_check
        CHECK (permission IN ('view', 'control', 'settings'));
