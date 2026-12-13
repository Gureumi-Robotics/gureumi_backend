from psycopg import AsyncConnection
from psycopg.rows import DictRow

from app.delivery.schemas import DeliveryCreate, RobotAvailability
from app.robot.schemas import RobotMode
from app.robot.service import RobotControlState, RobotModeState, RobotSignalState

CONTROL_WARNING = "수동 조작 중 · 배정 시 조작 해제 필요"


def robot_blocked_reason(signal: RobotSignalState, mode: RobotModeState) -> str | None:
    if signal.current_status() == 0:
        return "연결 끊김"

    if mode.current() is RobotMode.SWITCHING:
        return "모드 전환 중"

    return None


async def has_active_delivery(conn: AsyncConnection[DictRow], robot_id: int) -> bool:
    cur = await conn.execute(
        """
        SELECT EXISTS (
            SELECT 1 FROM deliveries
            WHERE robot_id = %s AND status IN ('waiting', 'moving', 'arrived')
        ) AS active
        """,
        (robot_id,),
    )
    row = await cur.fetchone()

    return bool(row and row["active"])


async def get_availability(
    conn: AsyncConnection[DictRow],
    robot_id: int,
    signal: RobotSignalState,
    mode: RobotModeState,
    control: RobotControlState,
) -> RobotAvailability:
    reason = robot_blocked_reason(signal, mode)
    if reason is None and await has_active_delivery(conn, robot_id):
        reason = "작업 중"

    assignable = reason is None
    warning = CONTROL_WARNING if assignable and control.holder() is not None else None

    return RobotAvailability(
        robot_id=robot_id, assignable=assignable, reason=reason, warning=warning
    )


async def create_delivery(
    conn: AsyncConnection[DictRow], body: DeliveryCreate, user_id: int
) -> int:
    cur = await conn.execute(
        """
        INSERT INTO deliveries (origin, destination, waypoints, item, memo, priority, requested_by)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        RETURNING id
        """,
        (
            body.origin,
            body.destination,
            body.waypoints,
            body.item,
            body.memo,
            body.priority,
            user_id,
        ),
    )
    row = await cur.fetchone()
    assert row is not None

    return row["id"]


async def assign_next_delivery(
    conn: AsyncConnection[DictRow],
    robot_id: int,
    signal: RobotSignalState,
    mode: RobotModeState,
) -> int | None:
    if robot_blocked_reason(signal, mode) is not None:
        return None

    async with conn.transaction():
        await conn.execute("SELECT pg_advisory_xact_lock(%s)", (robot_id,))

        if await has_active_delivery(conn, robot_id):
            return None

        cur = await conn.execute(
            """
            UPDATE deliveries
            SET robot_id = %s, assigned_at = now()
            WHERE id = (
                SELECT id FROM deliveries
                WHERE status = 'waiting' AND robot_id IS NULL
                ORDER BY priority = 'urgent' DESC, created_at, id
                LIMIT 1
            )
            RETURNING id
            """,
            (robot_id,),
        )
        row = await cur.fetchone()

    return row["id"] if row else None


async def get_delivery(conn: AsyncConnection[DictRow], delivery_id: int) -> DictRow | None:
    cur = await conn.execute("SELECT * FROM deliveries WHERE id = %s", (delivery_id,))

    return await cur.fetchone()
