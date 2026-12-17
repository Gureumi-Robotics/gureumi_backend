import asyncio

from psycopg import AsyncConnection
from psycopg.errors import UniqueViolation
from psycopg.rows import DictRow

from app.auth.service import delete_user_sessions, hash_password
from app.users.schemas import UserCreate, UserUpdate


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
        cur = await conn.execute(
            """
            INSERT INTO users
                (username, name, role, password_hash, created_by, must_change_password)
            VALUES (%s, %s, %s, %s, %s, true)
            RETURNING id
            """,
            (body.username, body.name, body.role, password_hash, created_by),
        )
    except UniqueViolation:
        return None

    row = await cur.fetchone()
    assert row is not None
    return row["id"]


async def update_user(
    conn: AsyncConnection[DictRow], user_id: int, body: UserUpdate
) -> bool:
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
    return await cur.fetchone() is not None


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
