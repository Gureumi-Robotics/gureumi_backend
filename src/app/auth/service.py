import asyncio
import hashlib
import secrets

import bcrypt
from psycopg import AsyncConnection
from psycopg.rows import DictRow

from app.auth.config import LOGIN_MAX_FAILURES, SESSION_IDLE_MINUTES

_DUMMY_HASH = bcrypt.hashpw(b"dummy", bcrypt.gensalt())


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def _check_password(password: str, password_hash: bytes) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), password_hash)
    except ValueError:
        return False


async def authenticate(
    conn: AsyncConnection[DictRow], username: str, password: str
) -> tuple[DictRow | None, bool]:
    cur = await conn.execute(
        """
        SELECT id, username, name, role, must_change_password, password_hash, locked_at
        FROM users WHERE username = %s
        """,
        (username,),
    )
    user = await cur.fetchone()

    if user and user["locked_at"] is not None:
        return user, False

    password_hash = user["password_hash"].encode() if user else _DUMMY_HASH
    is_valid = await asyncio.to_thread(_check_password, password, password_hash)

    if user and not is_valid:
        result = await record_failed_login(conn, user["id"])
        if result:
            user.update(result)

    return user, is_valid


async def change_password(
    conn: AsyncConnection[DictRow], user_id: int, current: str, new: str
) -> bool:
    cur = await conn.execute(
        "SELECT password_hash FROM users WHERE id = %s", (user_id,)
    )
    user = await cur.fetchone()
    assert user is not None

    password_hash = user["password_hash"].encode()
    if not await asyncio.to_thread(_check_password, current, password_hash):
        await record_failed_login(conn, user_id)
        return False

    new_hash = await asyncio.to_thread(hash_password, new)
    await conn.execute(
        """
        UPDATE users
        SET password_hash = %s, must_change_password = false, failed_login_count = 0
        WHERE id = %s
        """,
        (new_hash, user_id),
    )
    return True


async def record_failed_login(
    conn: AsyncConnection[DictRow], user_id: int
) -> DictRow | None:
    # 이미 잠긴 계정은 제외 (관리자 잠금 이유 유지)
    cur = await conn.execute(
        """
        UPDATE users
        SET failed_login_count = failed_login_count + 1,
            locked_at = CASE WHEN failed_login_count + 1 >= %(max)s THEN now() END,
            locked_reason =
                CASE WHEN failed_login_count + 1 >= %(max)s THEN 'login_failed' END
        WHERE id = %(id)s AND locked_at IS NULL
        RETURNING failed_login_count, locked_at
        """,
        {"max": LOGIN_MAX_FAILURES, "id": user_id},
    )
    row = await cur.fetchone()
    if row and row["locked_at"] is not None:
        await delete_user_sessions(conn, user_id)

    return row


async def create_session(conn: AsyncConnection[DictRow], user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    await conn.execute(
        """
        INSERT INTO sessions (token_hash, user_id, expires_at)
        VALUES (%s, %s, now() + make_interval(mins => %s))
        ON CONFLICT (user_id) DO UPDATE
        SET token_hash = EXCLUDED.token_hash,
            expires_at = EXCLUDED.expires_at,
            created_at = now()
        """,
        (hash_token(token), user_id, SESSION_IDLE_MINUTES),
    )
    return token


async def record_login(conn: AsyncConnection[DictRow], user_id: int) -> None:
    await conn.execute(
        "UPDATE users SET last_login_at = now(), failed_login_count = 0 WHERE id = %s",
        (user_id,),
    )


async def check_session(conn: AsyncConnection[DictRow], token: str) -> DictRow | None:
    cur = await conn.execute(
        """
        SELECT users.id, users.username, users.name, users.role
        FROM sessions
        JOIN users ON users.id = sessions.user_id
        WHERE sessions.token_hash = %s
          AND sessions.expires_at > now()
        """,
        (hash_token(token),),
    )
    return await cur.fetchone()


async def get_user_by_session(
    conn: AsyncConnection[DictRow], token: str
) -> DictRow | None:
    cur = await conn.execute(
        """
        UPDATE sessions
        SET expires_at = now() + make_interval(mins => %s)
        FROM users
        WHERE sessions.token_hash = %s
          AND sessions.expires_at > now()
          AND users.id = sessions.user_id
        RETURNING users.id, users.username, users.name, users.role,
                  users.must_change_password
        """,
        (SESSION_IDLE_MINUTES, hash_token(token)),
    )
    return await cur.fetchone()


async def delete_session(conn: AsyncConnection[DictRow], token: str) -> None:
    await conn.execute(
        "DELETE FROM sessions WHERE token_hash = %s", (hash_token(token),)
    )


async def delete_user_sessions(conn: AsyncConnection[DictRow], user_id: int) -> None:
    await conn.execute("DELETE FROM sessions WHERE user_id = %s", (user_id,))
