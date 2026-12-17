import psycopg
import pytest

from app.auth.config import LOGIN_MAX_FAILURES
from helpers import PASSWORD, login, new_client, run_sql


def set_session_expiry(username: str, interval: str) -> None:
    run_sql(
        """
        UPDATE sessions SET expires_at = now() + %s::interval
        FROM users WHERE users.id = sessions.user_id AND users.username = %s
        """,
        (interval, username),
    )


@pytest.mark.anyio
async def test_login_fails(username):
    async with new_client() as client:
        wrong_password = await login(client, username, "wrong")
        unknown_user = await login(client, "no_such_user", PASSWORD)
        empty_username = await login(client, "", PASSWORD)

    assert wrong_password.status_code == 401
    assert wrong_password.json() == {
        "detail": "아이디 또는 비밀번호가 맞지 않습니다.",
        "failed_login_count": 1,
        "max_failures": LOGIN_MAX_FAILURES,
    }
    assert unknown_user.status_code == 401
    assert unknown_user.json() == {"detail": "아이디 또는 비밀번호가 맞지 않습니다."}
    assert empty_username.status_code == 422


@pytest.mark.anyio
async def test_login_me_logout(username):
    async with new_client() as client:
        assert (await client.get("/auth/me")).status_code == 401

        response = await login(client, username)
        assert response.status_code == 200
        assert response.json()["username"] == username
        assert response.json()["must_change_password"] is False
        assert "password_hash" not in response.json()
        assert "httponly" in response.headers["set-cookie"].lower()

        me = await client.get("/auth/me")
        assert me.status_code == 200
        assert me.json()["username"] == username
        assert me.json()["name"] == username
        assert me.json()["role"] == "viewer"
        assert me.json()["must_change_password"] is False

        assert (await client.post("/auth/logout")).status_code == 204
        assert (await client.get("/auth/me")).status_code == 401


def last_login_at(username: str):
    row = run_sql("SELECT last_login_at FROM users WHERE username = %s", (username,))
    assert row is not None
    return row[0]


@pytest.mark.anyio
async def test_login_records_last_login_at(username):
    assert last_login_at(username) is None

    async with new_client() as client:
        await login(client, username, "wrong")
        assert last_login_at(username) is None

        await login(client, username)
        assert last_login_at(username) is not None


def lock_state(username: str):
    row = run_sql(
        "SELECT failed_login_count, locked_reason FROM users WHERE username = %s",
        (username,),
    )
    assert row is not None
    return row


@pytest.mark.anyio
async def test_login_success_resets_failed_count(username):
    async with new_client() as client:
        for _ in range(LOGIN_MAX_FAILURES - 1):
            await login(client, username, "wrong")
        assert lock_state(username) == (LOGIN_MAX_FAILURES - 1, None)

        assert (await login(client, username)).status_code == 200
        assert lock_state(username) == (0, None)

        for _ in range(LOGIN_MAX_FAILURES - 1):
            await login(client, username, "wrong")
        assert (await login(client, username)).status_code == 200


@pytest.mark.anyio
async def test_account_locks_after_max_failures(username):
    async with new_client() as client:
        for count in range(1, LOGIN_MAX_FAILURES):
            response = await login(client, username, "wrong")
            assert response.status_code == 401
            assert response.json()["failed_login_count"] == count

        last_failure = await login(client, username, "wrong")
        assert last_failure.status_code == 403
        assert "잠겼습니다" in last_failure.json()["detail"]
        assert lock_state(username) == (LOGIN_MAX_FAILURES, "login_failed")

        assert (await login(client, username)).status_code == 403
        assert "session" not in client.cookies
        assert (await client.get("/auth/me")).status_code == 401

        assert (await login(client, username, "wrong")).status_code == 403
        assert lock_state(username) == (LOGIN_MAX_FAILURES, "login_failed")


@pytest.mark.anyio
async def test_auto_lock_ends_existing_session(username):
    async with new_client() as logged_in, new_client() as attacker:
        await login(logged_in, username)
        for _ in range(LOGIN_MAX_FAILURES):
            await login(attacker, username, "wrong")

        assert (await logged_in.get("/auth/me")).status_code == 401


@pytest.mark.anyio
async def test_failed_login_keeps_admin_lock_reason(username):
    run_sql(
        "UPDATE users SET locked_at = now(), locked_reason = 'admin' WHERE username = %s",
        (username,),
    )

    async with new_client() as client:
        for _ in range(LOGIN_MAX_FAILURES):
            assert (await login(client, username, "wrong")).status_code == 403

    assert lock_state(username) == (0, "admin")


@pytest.mark.anyio
async def test_unknown_username_failures_do_not_lock_others(username):
    async with new_client() as client:
        for _ in range(LOGIN_MAX_FAILURES):
            assert (await login(client, "no_such_user", "wrong")).status_code == 401

        assert lock_state(username) == (0, None)
        assert (await login(client, username)).status_code == 200


@pytest.mark.anyio
async def test_logout_invalidates_copied_token(username):
    async with new_client() as client:
        await login(client, username)
        copied_token = client.cookies["session"]
        await client.post("/auth/logout")

    async with new_client() as other:
        other.cookies.set("session", copied_token)
        assert (await other.get("/auth/me")).status_code == 401


@pytest.mark.anyio
async def test_expired_session_is_logged_out(username):
    async with new_client() as client:
        await login(client, username)
        set_session_expiry(username, "-1 second")

        assert (await client.get("/auth/me")).status_code == 401


@pytest.mark.anyio
async def test_request_extends_session(username):
    async with new_client() as client:
        await login(client, username)
        set_session_expiry(username, "1 minute")

        await client.get("/auth/me")

    row = run_sql(
        """
        SELECT expires_at - now() > interval '29 minutes'
        FROM sessions JOIN users ON users.id = sessions.user_id
        WHERE users.username = %s
        """,
        (username,),
    )
    assert row == (True,)


@pytest.mark.anyio
async def test_new_login_ends_previous_session(username):
    async with new_client() as first, new_client() as second:
        await login(first, username)
        await login(second, username)

        assert (await first.get("/auth/me")).status_code == 401
        assert (await second.get("/auth/me")).status_code == 200


def test_role_must_be_valid(username):
    with pytest.raises(psycopg.errors.CheckViolation):
        run_sql("UPDATE users SET role = 'boss' WHERE username = %s", (username,))


def change_password_body(current: str = PASSWORD, new: str = "changed-password"):
    return {"current_password": current, "new_password": new}


@pytest.mark.anyio
async def test_change_password(username):
    run_sql(
        "UPDATE users SET must_change_password = true WHERE username = %s",
        (username,),
    )

    async with new_client() as client:
        await login(client, username)
        wrong = change_password_body(current="wrong")
        await client.post("/auth/password", json=wrong)
        response = await client.post("/auth/password", json=change_password_body())
        assert response.status_code == 204

        me = await client.get("/auth/me")
        assert me.status_code == 200
        assert me.json()["must_change_password"] is False

    async with new_client() as client:
        assert (await login(client, username)).status_code == 401
        assert (await login(client, username, "changed-password")).status_code == 200

    row = run_sql(
        "SELECT must_change_password FROM users WHERE username = %s", (username,)
    )
    assert row == (False,)
    assert lock_state(username) == (0, None)


@pytest.mark.anyio
async def test_change_password_errors(username):
    async with new_client() as client:
        body = change_password_body()
        assert (await client.post("/auth/password", json=body)).status_code == 401

        await login(client, username)
        same = await client.post(
            "/auth/password", json=change_password_body(new=PASSWORD)
        )
        wrong = await client.post(
            "/auth/password", json=change_password_body(current="wrong")
        )
        for new in ["", "a" * 73]:
            body = change_password_body(new=new)
            assert (await client.post("/auth/password", json=body)).status_code == 422

    assert same.status_code == 400
    assert wrong.status_code == 400
    assert lock_state(username) == (1, None)

    async with new_client() as client:
        assert (await login(client, username)).status_code == 200


@pytest.mark.anyio
async def test_change_password_failures_lock_account(username):
    async with new_client() as client:
        await login(client, username)
        body = change_password_body(current="wrong")
        for _ in range(LOGIN_MAX_FAILURES):
            await client.post("/auth/password", json=body)

        assert lock_state(username) == (LOGIN_MAX_FAILURES, "login_failed")
        assert (await client.get("/auth/me")).status_code == 401
