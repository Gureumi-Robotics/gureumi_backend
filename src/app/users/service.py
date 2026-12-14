from psycopg import AsyncConnection
from psycopg.rows import DictRow


async def list_users(conn: AsyncConnection[DictRow]) -> list[DictRow]:
    cur = await conn.execute(
        "SELECT id, username, name, role, last_login_at FROM users ORDER BY id"
    )
    return await cur.fetchall()
