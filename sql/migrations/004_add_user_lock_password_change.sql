ALTER TABLE users
    ADD COLUMN IF NOT EXISTS failed_login_count INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS locked_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS locked_reason TEXT
        CHECK (locked_reason IN ('login_failed', 'admin')),
    ADD COLUMN IF NOT EXISTS must_change_password BOOLEAN NOT NULL DEFAULT false;

GRANT UPDATE (
    failed_login_count, locked_at, locked_reason, must_change_password, password_hash
) ON TABLE public.users TO gureumi_app;
