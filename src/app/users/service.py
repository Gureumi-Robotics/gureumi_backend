import asyncio

from psycopg import AsyncConnection
from psycopg.errors import UniqueViolation
from psycopg.rows import DictRow

from app.auth.service import delete_user_sessions, hash_password
from app.users.schemas import RobotPermission, UserCreate, UserUpdate


async def list_users(conn: AsyncConnection[DictRow]) -> list[DictRow]:
    cur = await conn.execute(
        """
        SELECT id, username, name, role, must_change_password, last_login_at, locked_at
        FROM users ORDER BY id
        """
    )
    return await cur.fetchall()


async def get_user(conn: AsyncConnection[DictRow], user_id: int) -> DictRow | None:
    cur = await conn.execute(
        """
        SELECT users.id, users.username, users.name, users.role,
               users.last_login_at, users.created_at, users.created_by,
               creator.name AS created_by_name,
               users.must_change_password, users.locked_at, users.locked_reason
        FROM users
        LEFT JOIN users AS creator ON creator.id = users.created_by
        WHERE users.id = %s
        """,
        (user_id,),
    )
    return await cur.fetchone()


async def create_user(
    conn: AsyncConnection[DictRow], body: UserCreate, created_by: int
) -> int | None:
    password_hash = await asyncio.to_thread(hash_password, body.password)
    try:
        # 사용자 생성과 기본 권한 부여를 함께 처리. 하나라도 실패하면 모두 취소
        async with conn.transaction():
            cur = await conn.execute(
                """
                INSERT INTO users
                    (username, name, role, password_hash, created_by, must_change_password)
                VALUES (%s, %s, %s, %s, %s, true)
                RETURNING id
                """,
                (body.username, body.name, body.role, password_hash, created_by),
            )
            row = await cur.fetchone()
            assert row is not None
            user_id = row["id"]

            # 관리자는 항상 전체 권한이라 제외. 나머지는 등록된 모든 호기 조회 권한 부여
            if body.role != "admin":
                await conn.execute(
                    """
                    INSERT INTO robot_permissions (user_id, robot_id, permission)
                    SELECT %s, robot_id, 'view' FROM robot_settings
                    """,
                    (user_id,),
                )
    except UniqueViolation:
        return None

    return user_id


async def update_user(
    conn: AsyncConnection[DictRow], user_id: int, body: UserUpdate
) -> bool:
    async with conn.transaction():
        cur = await conn.execute(
            """
            UPDATE users
            SET name = COALESCE(%s, name),
                role = COALESCE(%s, role)
            WHERE id = %s
            RETURNING id
            """,
            (body.name, body.role, user_id),
        )
        if await cur.fetchone() is None:
            return False

        if body.role == "viewer":
            await conn.execute(
                """
                DELETE FROM robot_permissions
                WHERE user_id = %s AND permission IN ('control', 'settings')
                """,
                (user_id,),
            )

    return True


async def lock_user(conn: AsyncConnection[DictRow], user_id: int) -> bool:
    # 이미 잠긴 계정은 기존 시각·이유 유지
    cur = await conn.execute(
        """
        UPDATE users
        SET locked_at = COALESCE(locked_at, now()),
            locked_reason = COALESCE(locked_reason, 'admin')
        WHERE id = %s
        RETURNING id
        """,
        (user_id,),
    )
    if await cur.fetchone() is None:
        return False

    await delete_user_sessions(conn, user_id)
    return True


async def unlock_user(conn: AsyncConnection[DictRow], user_id: int) -> bool:
    cur = await conn.execute(
        """
        UPDATE users
        SET locked_at = NULL, locked_reason = NULL, failed_login_count = 0
        WHERE id = %s
        RETURNING id
        """,
        (user_id,),
    )
    return await cur.fetchone() is not None


async def reset_password(
    conn: AsyncConnection[DictRow], user_id: int, password: str
) -> bool:
    password_hash = await asyncio.to_thread(hash_password, password)
    cur = await conn.execute(
        """
        UPDATE users
        SET password_hash = %s, must_change_password = true, failed_login_count = 0
        WHERE id = %s
        RETURNING id
        """,
        (password_hash, user_id),
    )
    if await cur.fetchone() is None:
        return False

    await delete_user_sessions(conn, user_id)
    return True


async def get_user_role(conn: AsyncConnection[DictRow], user_id: int) -> str | None:
    cur = await conn.execute("SELECT role FROM users WHERE id = %s", (user_id,))
    row = await cur.fetchone()
    return row["role"] if row else None


async def list_robot_permissions(
    conn: AsyncConnection[DictRow], user_id: int
) -> list[DictRow]:
    cur = await conn.execute(
        """
        SELECT robot_settings.robot_id,
               users.role = 'admin'
                   OR COALESCE(bool_or(permissions.permission = 'view'), false) AS view,
               users.role = 'admin'
                   OR COALESCE(bool_or(permissions.permission = 'control'), false) AS control,
               users.role = 'admin'
                   OR COALESCE(bool_or(permissions.permission = 'settings'), false) AS settings
        FROM users
        CROSS JOIN robot_settings
        LEFT JOIN robot_permissions AS permissions
               ON permissions.user_id = users.id
              AND permissions.robot_id = robot_settings.robot_id
        WHERE users.id = %s
        GROUP BY robot_settings.robot_id, users.role
        ORDER BY robot_settings.robot_id
        """,
        (user_id,),
    )
    return await cur.fetchall()


async def robots_exist(conn: AsyncConnection[DictRow], robot_ids: list[int]) -> bool:
    cur = await conn.execute(
        "SELECT count(*) AS count FROM robot_settings WHERE robot_id = ANY(%s)",
        (robot_ids,),
    )
    row = await cur.fetchone()
    assert row is not None
    return row["count"] == len(set(robot_ids))


async def replace_robot_permissions(
    conn: AsyncConnection[DictRow], user_id: int, permissions: list[RobotPermission]
) -> None:
    rows = [
        (user_id, permission.robot_id, name)
        for permission in permissions
        for name, granted in (
            ("view", permission.view),
            ("control", permission.control),
            ("settings", permission.settings),
        )
        if granted
    ]
    async with conn.transaction():
        await conn.execute(
            "DELETE FROM robot_permissions WHERE user_id = %s AND robot_id = ANY(%s)",
            (user_id, [permission.robot_id for permission in permissions]),
        )
        async with conn.cursor() as cur:
            await cur.executemany(
                """
                INSERT INTO robot_permissions (user_id, robot_id, permission)
                VALUES (%s, %s, %s)
                """,
                rows,
            )


async def has_robot_permission(
    conn: AsyncConnection[DictRow], user: DictRow, robot_id: int, permission: str
) -> bool:
    if user["role"] == "admin":
        return True

    cur = await conn.execute(
        """
        SELECT 1 FROM robot_permissions
        WHERE user_id = %s AND robot_id = %s AND permission = %s
        """,
        (user["id"], robot_id, permission),
    )
    return await cur.fetchone() is not None
