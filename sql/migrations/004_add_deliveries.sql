BEGIN;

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

GRANT SELECT, INSERT, UPDATE ON TABLE public.deliveries TO gureumi_app;
GRANT USAGE ON SEQUENCE public.deliveries_id_seq TO gureumi_app;

COMMIT;
