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
