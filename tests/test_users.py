import secrets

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


@pytest.fixture
def new_username():
    name = f"new_{secrets.token_hex(4)}"
    yield name
    run_sql("DELETE FROM users WHERE username = %s", (name,))


def new_user(username: str, **fields) -> dict:
    return {
        "username": username,
        "name": "New User",
        "role": "operator",
        "password": "new-password",
        **fields,
    }


@pytest.mark.anyio
async def test_create_user(username, new_username):
    set_role(username, "admin")
    async with new_client() as admin:
        await login(admin, username)
        created = await admin.post("/users", json=new_user(new_username))
        duplicate = await admin.post("/users", json=new_user(new_username))

    assert created.status_code == 201
    user = created.json()
    assert user["username"] == new_username
    assert user["name"] == "New User"
    assert user["role"] == "operator"
    assert user["created_by"] == user_id(username)
    assert user["created_by_name"] == username
    assert "password" not in user
    assert "password_hash" not in user

    assert duplicate.status_code == 409

    async with new_client() as client:
        response = await login(client, new_username, "new-password")
        assert response.status_code == 200


@pytest.mark.anyio
async def test_create_user_validation(username, new_username):
    set_role(username, "admin")
    invalid_bodies = [
        new_user("has space"),
        new_user("abc"),
        new_user("a" * 21),
        new_user(new_username, name=""),
        new_user(new_username, password=""),
        new_user(new_username, password="a" * 73),
        new_user(new_username, password="가" * 25),
        new_user(new_username, role="boss"),
    ]

    async with new_client() as admin:
        await login(admin, username)
        for body in invalid_bodies:
            assert (await admin.post("/users", json=body)).status_code == 422


@pytest.mark.anyio
async def test_create_user_with_72_byte_password(username, new_username):
    set_role(username, "admin")
    password = "a" * 72

    async with new_client() as admin:
        await login(admin, username)
        body = new_user(new_username, password=password)
        assert (await admin.post("/users", json=body)).status_code == 201

    async with new_client() as client:
        assert (await login(client, new_username, password)).status_code == 200


@pytest.mark.anyio
async def test_create_user_requires_admin(username, new_username):
    async with new_client() as client:
        await login(client, username)
        response = await client.post("/users", json=new_user(new_username))

    assert response.status_code == 403


@pytest.mark.anyio
async def test_update_user(username, other_username):
    set_role(username, "admin")
    other_id = user_id(other_username)

    async with new_client() as admin:
        await login(admin, username)
        renamed = await admin.patch(f"/users/{other_id}", json={"name": "Renamed"})
        promoted = await admin.patch(f"/users/{other_id}", json={"role": "operator"})
        not_found = await admin.patch("/users/0", json={"name": "Renamed"})

    assert renamed.status_code == 200
    assert renamed.json()["name"] == "Renamed"
    assert renamed.json()["role"] == "viewer"

    assert promoted.status_code == 200
    assert promoted.json()["name"] == "Renamed"
    assert promoted.json()["role"] == "operator"

    assert not_found.status_code == 404


@pytest.mark.anyio
async def test_role_change_applies_without_relogin(username, other_username):
    set_role(username, "admin")
    other_id = user_id(other_username)

    async with new_client() as admin, new_client() as other:
        await login(admin, username)
        await login(other, other_username)
        assert (await other.get("/users")).status_code == 403

        await admin.patch(f"/users/{other_id}", json={"role": "admin"})
        assert (await other.get("/users")).status_code == 200


@pytest.mark.anyio
async def test_admin_cannot_change_own_role(username):
    set_role(username, "admin")
    my_id = user_id(username)

    async with new_client() as admin:
        await login(admin, username)
        demote = await admin.patch(f"/users/{my_id}", json={"role": "viewer"})
        same_role = await admin.patch(f"/users/{my_id}", json={"role": "admin"})
        rename = await admin.patch(f"/users/{my_id}", json={"name": "Me"})

    assert demote.status_code == 400
    assert same_role.status_code == 200
    assert rename.status_code == 200
    assert rename.json()["role"] == "admin"


@pytest.mark.anyio
async def test_update_user_validation(username, other_username):
    set_role(username, "admin")
    other_id = user_id(other_username)

    async with new_client() as admin:
        await login(admin, username)
        for body in [{"name": ""}, {"name": "a" * 31}, {"role": "boss"}]:
            response = await admin.patch(f"/users/{other_id}", json=body)
            assert response.status_code == 422


@pytest.mark.anyio
async def test_update_user_requires_admin(username, other_username):
    other_id = user_id(other_username)

    async with new_client() as client:
        await login(client, username)
        response = await client.patch(f"/users/{other_id}", json={"name": "Renamed"})

    assert response.status_code == 403
