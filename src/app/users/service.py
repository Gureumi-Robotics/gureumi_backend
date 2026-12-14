from psycopg import AsyncConnection
from psycopg.rows import DictRow


async def list_users(conn: AsyncConnection[DictRow]) -> list[DictRow]:
    cur = await conn.execute(
        "SELECT id, username, name, role, last_login_at FROM users ORDER BY id"
    )
    return await cur.fetchall()


async def get_user(conn: AsyncConnection[DictRow], user_id: int) -> DictRow | None:
    cur = await conn.execute(
        """
        SELECT users.id, users.username, users.name, users.role,
               users.last_login_at, users.created_at, users.created_by,
               creator.name AS created_by_name
        FROM users
        LEFT JOIN users AS creator ON creator.id = users.created_by
        WHERE users.id = %s
        """,
        (user_id,),
    )
    return await cur.fetchone()
