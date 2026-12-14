import pytest

from helpers import login, new_client, run_sql


def set_role(username: str, role: str) -> None:
    run_sql("UPDATE users SET role = %s WHERE username = %s", (role, username))


@pytest.mark.anyio
async def test_users_api_is_admin_only(username):
    async with new_client() as client:
        assert (await client.get("/users")).status_code == 401

        await login(client, username)
        assert (await client.get("/users")).status_code == 403

        set_role(username, "admin")
        assert (await client.get("/users")).status_code == 200

        set_role(username, "viewer")
        assert (await client.get("/users")).status_code == 403


@pytest.mark.anyio
async def test_list_users(username, other_username):
    set_role(username, "admin")
    async with new_client() as client:
        await login(client, username)
        response = await client.get("/users")

    users = {user["username"]: user for user in response.json()}
    me = users[username]
    other = users[other_username]

    assert set(me) == {"id", "username", "name", "role", "last_login_at"}
    assert me["role"] == "admin"
    assert me["last_login_at"] is not None
    assert other["last_login_at"] is None

    ids = [user["id"] for user in response.json()]
    assert ids == sorted(ids)


def user_id(username: str) -> int:
    row = run_sql("SELECT id FROM users WHERE username = %s", (username,))
    assert row is not None
    return row[0]


@pytest.mark.anyio
async def test_get_user(username, other_username):
    set_role(username, "admin")
    admin_id = user_id(username)
    other_id = user_id(other_username)
    run_sql("UPDATE users SET created_by = %s WHERE id = %s", (admin_id, other_id))

    async with new_client() as client:
        await login(client, username)
        other = (await client.get(f"/users/{other_id}")).json()
        me = (await client.get(f"/users/{admin_id}")).json()
        not_found = await client.get("/users/0")

    assert other["username"] == other_username
    assert other["created_at"] is not None
    assert other["created_by"] == admin_id
    assert other["created_by_name"] == username
    assert "password_hash" not in other

    assert me["created_by"] is None
    assert me["created_by_name"] is None

    assert not_found.status_code == 404


def test_deleting_creator_keeps_created_user(username, other_username):
    admin_id = user_id(username)
    other_id = user_id(other_username)
    run_sql("UPDATE users SET created_by = %s WHERE id = %s", (admin_id, other_id))

    run_sql("DELETE FROM users WHERE id = %s", (admin_id,))

    row = run_sql("SELECT created_by FROM users WHERE id = %s", (other_id,))
    assert row == (None,)
