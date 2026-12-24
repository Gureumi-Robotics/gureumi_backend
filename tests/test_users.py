import secrets

import psycopg
import pytest
from psycopg.rows import dict_row

from app.auth.config import LOGIN_MAX_FAILURES, SESSION_COOKIE_NAME
from app.config import settings
from app.web.router import can_view_robot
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

    assert set(me) == {
        "id",
        "username",
        "name",
        "role",
        "must_change_password",
        "last_login_at",
        "locked_at",
    }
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

    assert other["locked_at"] is None
    assert other["locked_reason"] is None
    assert other["must_change_password"] is False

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
    assert user["must_change_password"] is True
    assert "password" not in user
    assert "password_hash" not in user

    assert duplicate.status_code == 409

    async with new_client() as client:
        response = await login(client, new_username, "new-password")
        assert response.status_code == 200
        assert response.json()["must_change_password"] is True
        me = await client.get("/auth/me")
        assert me.json()["must_change_password"] is True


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


@pytest.mark.anyio
async def test_lock_user(username, other_username):
    set_role(username, "admin")
    other_id = user_id(other_username)

    async with new_client() as admin, new_client() as other:
        await login(admin, username)
        await login(other, other_username)

        locked = await admin.post(f"/users/{other_id}/lock")
        assert locked.status_code == 200
        assert locked.json()["locked_at"] is not None
        assert locked.json()["locked_reason"] == "admin"

        assert (await other.get("/auth/me")).status_code == 401
        assert (await login(other, other_username)).status_code == 403

        listed = {user["id"]: user for user in (await admin.get("/users")).json()}
        assert listed[other_id]["locked_at"] is not None


@pytest.mark.anyio
async def test_lock_already_locked_user_keeps_state(username, other_username):
    set_role(username, "admin")
    other_id = user_id(other_username)

    async with new_client() as admin, new_client() as other:
        for _ in range(LOGIN_MAX_FAILURES):
            await login(other, other_username, "wrong")
        await login(admin, username)
        before = (await admin.get(f"/users/{other_id}")).json()

        locked = await admin.post(f"/users/{other_id}/lock")

    assert locked.status_code == 200
    assert locked.json()["locked_at"] == before["locked_at"]
    assert locked.json()["locked_reason"] == "login_failed"


@pytest.mark.anyio
async def test_unlock_user(username, other_username):
    set_role(username, "admin")
    other_id = user_id(other_username)

    async with new_client() as admin, new_client() as other:
        for _ in range(LOGIN_MAX_FAILURES):
            await login(other, other_username, "wrong")
        await login(admin, username)

        unlocked = await admin.post(f"/users/{other_id}/unlock")
        active = await admin.post(f"/users/{other_id}/unlock")

        assert (await login(other, other_username)).status_code == 200

    assert unlocked.status_code == 200
    assert unlocked.json()["locked_at"] is None
    assert unlocked.json()["locked_reason"] is None
    assert active.status_code == 200

    row = run_sql("SELECT failed_login_count FROM users WHERE id = %s", (other_id,))
    assert row == (0,)


@pytest.mark.anyio
async def test_lock_errors(username):
    set_role(username, "admin")
    my_id = user_id(username)

    async with new_client() as admin:
        await login(admin, username)
        lock_self = await admin.post(f"/users/{my_id}/lock")
        lock_missing = await admin.post("/users/0/lock")
        unlock_missing = await admin.post("/users/0/unlock")

        assert (await admin.get("/auth/me")).status_code == 200

    assert lock_self.status_code == 400
    assert lock_missing.status_code == 404
    assert unlock_missing.status_code == 404


@pytest.mark.anyio
async def test_lock_requires_admin(username, other_username):
    other_id = user_id(other_username)

    async with new_client() as client:
        await login(client, username)
        lock = await client.post(f"/users/{other_id}/lock")
        unlock = await client.post(f"/users/{other_id}/unlock")

    assert lock.status_code == 403
    assert unlock.status_code == 403


@pytest.mark.anyio
async def test_reset_password(username, other_username):
    set_role(username, "admin")
    other_id = user_id(other_username)

    async with new_client() as admin, new_client() as other:
        await login(admin, username)
        await login(other, other_username)
        run_sql("UPDATE users SET failed_login_count = 3 WHERE id = %s", (other_id,))

        reset = await admin.post(
            f"/users/{other_id}/password-reset", json={"password": "reset-password"}
        )
        assert reset.status_code == 200
        assert reset.json()["must_change_password"] is True
        row = run_sql("SELECT failed_login_count FROM users WHERE id = %s", (other_id,))
        assert row == (0,)

        assert (await other.get("/auth/me")).status_code == 401
        assert (await login(other, other_username)).status_code == 401
        response = await login(other, other_username, "reset-password")
        assert response.status_code == 200


@pytest.mark.anyio
async def test_reset_password_errors(username, other_username):
    set_role(username, "admin")
    other_id = user_id(other_username)
    url = f"/users/{other_id}/password-reset"

    async with new_client() as admin:
        await login(admin, username)
        missing = await admin.post("/users/0/password-reset", json={"password": "pw"})
        for password in ["", "a" * 73]:
            response = await admin.post(url, json={"password": password})
            assert response.status_code == 422

    assert missing.status_code == 404


@pytest.mark.anyio
async def test_reset_password_requires_admin(username, other_username):
    other_id = user_id(other_username)

    async with new_client() as client:
        await login(client, username)
        response = await client.post(
            f"/users/{other_id}/password-reset", json={"password": "pw"}
        )

    assert response.status_code == 403


ROBOT_ID = 101


def permissions_of(response) -> dict[int, dict]:
    return {permission["robot_id"]: permission for permission in response.json()}


@pytest.mark.anyio
async def test_save_robot_permissions(username, other_username):
    set_role(username, "admin")
    set_role(other_username, "operator")
    url = f"/users/{user_id(other_username)}/robot-permissions"
    none = {"robot_id": ROBOT_ID, "view": False, "control": False, "settings": False}
    both = {"robot_id": ROBOT_ID, "view": True, "control": True, "settings": False}

    async with new_client() as client:
        await login(client, username)
        before = await client.get(url)
        saved = await client.put(url, json=[both])
        after = await client.get(url)
        cleared = await client.put(url, json=[none])

    assert permissions_of(before)[ROBOT_ID] == none
    assert saved.status_code == 200
    assert permissions_of(saved)[ROBOT_ID] == both
    assert permissions_of(after)[ROBOT_ID] == both
    assert permissions_of(cleared)[ROBOT_ID] == none


@pytest.mark.anyio
async def test_save_settings_permission(username, other_username):
    set_role(username, "admin")
    set_role(other_username, "operator")
    url = f"/users/{user_id(other_username)}/robot-permissions"
    settings_only = {
        "robot_id": ROBOT_ID,
        "view": True,
        "control": False,
        "settings": True,
    }

    async with new_client() as client:
        await login(client, username)
        saved = await client.put(url, json=[settings_only])
        after = await client.get(url)

    assert saved.status_code == 200
    assert permissions_of(saved)[ROBOT_ID] == settings_only
    assert permissions_of(after)[ROBOT_ID] == settings_only


@pytest.mark.anyio
async def test_admin_has_all_robot_permissions(username):
    set_role(username, "admin")

    async with new_client() as client:
        await login(client, username)
        response = await client.get(f"/users/{user_id(username)}/robot-permissions")

    permissions = response.json()
    assert permissions
    assert all(p["view"] and p["control"] and p["settings"] for p in permissions)


@pytest.mark.anyio
async def test_reject_invalid_robot_permissions(username, other_username):
    set_role(username, "admin")
    url = f"/users/{user_id(other_username)}/robot-permissions"

    def permission(robot_id=ROBOT_ID, view=True, control=False, settings=False):
        return {
            "robot_id": robot_id,
            "view": view,
            "control": control,
            "settings": settings,
        }

    async with new_client() as client:
        await login(client, username)
        control_only = await client.put(
            url, json=[permission(view=False, control=True)]
        )
        settings_only = await client.put(
            url, json=[permission(view=False, settings=True)]
        )
        viewer_control = await client.put(url, json=[permission(control=True)])
        viewer_settings = await client.put(url, json=[permission(settings=True)])
        unknown_robot = await client.put(url, json=[permission(robot_id=0)])
        duplicated = await client.put(url, json=[permission(), permission()])
        missing_get = await client.get("/users/0/robot-permissions")
        missing_put = await client.put("/users/0/robot-permissions", json=[])
        after = await client.get(url)

    assert control_only.status_code == 422
    assert settings_only.status_code == 422
    assert viewer_control.status_code == 422
    assert viewer_settings.status_code == 422
    assert unknown_robot.status_code == 422
    assert duplicated.status_code == 422
    assert missing_get.status_code == 404
    assert missing_put.status_code == 404
    assert permissions_of(after)[ROBOT_ID] == permission(view=False)


@pytest.mark.anyio
async def test_changing_role_to_viewer_removes_control(username, other_username):
    set_role(username, "admin")
    set_role(other_username, "operator")
    other_id = user_id(other_username)
    url = f"/users/{other_id}/robot-permissions"
    full = {"robot_id": ROBOT_ID, "view": True, "control": True, "settings": True}

    async with new_client() as client:
        await login(client, username)
        await client.put(url, json=[full])
        await client.patch(f"/users/{other_id}", json={"name": "Renamed"})
        renamed = await client.get(url)
        await client.patch(f"/users/{other_id}", json={"role": "viewer"})
        demoted = await client.get(url)

    assert permissions_of(renamed)[ROBOT_ID] == full
    assert permissions_of(demoted)[ROBOT_ID] == {
        **full,
        "control": False,
        "settings": False,
    }


@pytest.mark.anyio
@pytest.mark.parametrize("role", ["operator", "viewer"])
async def test_new_user_can_view_all_robots(username, new_username, role):
    set_role(username, "admin")

    async with new_client() as admin:
        await login(admin, username)
        created = await admin.post("/users", json=new_user(new_username, role=role))
        response = await admin.get(f"/users/{created.json()['id']}/robot-permissions")

    permissions = response.json()
    assert permissions
    assert all(p["view"] and not p["control"] for p in permissions)


@pytest.mark.anyio
async def test_new_admin_has_no_permission_rows(username, new_username):
    set_role(username, "admin")

    async with new_client() as admin:
        await login(admin, username)
        created = await admin.post("/users", json=new_user(new_username, role="admin"))

    row = run_sql(
        "SELECT count(*) FROM robot_permissions WHERE user_id = %s",
        (created.json()["id"],),
    )
    assert row == (0,)


@pytest.mark.anyio
async def test_turned_off_default_view_stays_off(username, new_username):
    set_role(username, "admin")
    off = {"robot_id": ROBOT_ID, "view": False, "control": False, "settings": False}

    async with new_client() as admin:
        await login(admin, username)
        created = await admin.post("/users", json=new_user(new_username))
        new_id = created.json()["id"]
        url = f"/users/{new_id}/robot-permissions"
        await admin.put(url, json=[off])
        await admin.patch(f"/users/{new_id}", json={"name": "Renamed"})
        after = await admin.get(url)

    assert permissions_of(after)[ROBOT_ID] == off


@pytest.mark.anyio
async def test_new_user_can_open_status_socket(username, new_username):
    set_role(username, "admin")

    async with new_client() as admin:
        await login(admin, username)
        await admin.post("/users", json=new_user(new_username))

    async with new_client() as client:
        await login(client, new_username, "new-password")
        token = client.cookies[SESSION_COOKIE_NAME]

    async with await psycopg.AsyncConnection.connect(
        settings.DATABASE_URL.get_secret_value(), row_factory=dict_row, autocommit=True
    ) as conn:
        assert await can_view_robot(conn, token)
