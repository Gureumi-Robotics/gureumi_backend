-- 기존 DB의 users 테이블에 이름과 역할 추가
-- 실행: psql "$DATABASE_URL" -f sql/migrations/001_add_user_name_role.sql

BEGIN;

-- 기존 계정의 이름은 아이디로 채움
ALTER TABLE users ADD COLUMN name TEXT;
UPDATE users SET name = username;
ALTER TABLE users ALTER COLUMN name SET NOT NULL;

ALTER TABLE users
    ADD COLUMN role TEXT NOT NULL DEFAULT 'viewer'
    CHECK (role IN ('admin', 'operator', 'viewer'));

COMMIT;
