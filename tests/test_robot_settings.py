import logging

import pytest

from helpers import login, new_client, run_sql

ROBOT_ID = 101
WHEEL_FIELDS = {
    "wheel_radius_cm",
    "left_encoder_per_revolution",
    "right_encoder_per_revolution",
}


@pytest.mark.anyio
async def test_jetson_reads_settings_without_login():
    async with new_client() as client:
        response = await client.get(f"/robots/{ROBOT_ID}/settings")

    assert response.status_code == 200
    assert set(response.json()) == WHEEL_FIELDS


@pytest.mark.anyio
async def test_jetson_settings_for_unknown_robot():
    async with new_client() as client:
        response = await client.get("/robots/0/settings")

    assert response.status_code == 404


@pytest.mark.anyio
async def test_jetson_settings_are_logged_for_the_robot(caplog):
    with caplog.at_level(logging.INFO, logger="gureumi.robot"):
        async with new_client() as client:
            await client.get(f"/robots/{ROBOT_ID}/settings")

    logged = [r for r in caplog.records if "로봇 설정 조회 결과" in r.getMessage()]
    assert len(logged) == 1
    assert logged[0].robot_id == ROBOT_ID


def set_role(username: str, role: str) -> None:
    run_sql("UPDATE users SET role = %s WHERE username = %s", (role, username))


def grant_view(username: str) -> None:
    run_sql(
        """
        INSERT INTO robot_permissions (user_id, robot_id, permission)
        SELECT id, %s, 'view' FROM users WHERE username = %s
        """,
        (ROBOT_ID, username),
    )


@pytest.mark.anyio
async def test_web_settings_require_login():
    async with new_client() as client:
        response = await client.get(f"/robot-settings/{ROBOT_ID}")

    assert response.status_code == 401


@pytest.mark.anyio
async def test_web_settings_require_view_permission(username):
    set_role(username, "operator")

    async with new_client() as client:
        await login(client, username)
        response = await client.get(f"/robot-settings/{ROBOT_ID}")

    assert response.status_code == 403


@pytest.mark.anyio
async def test_web_settings_with_view_permission(username):
    set_role(username, "operator")
    grant_view(username)

    async with new_client() as client:
        await login(client, username)
        response = await client.get(f"/robot-settings/{ROBOT_ID}")

    assert response.status_code == 200
    settings = response.json()
    assert set(settings) == {"robot_id", *WHEEL_FIELDS}
    assert settings["robot_id"] == ROBOT_ID


@pytest.mark.anyio
async def test_admin_reads_web_settings_without_permission(username):
    set_role(username, "admin")

    async with new_client() as client:
        await login(client, username)
        found = await client.get(f"/robot-settings/{ROBOT_ID}")
        missing = await client.get("/robot-settings/0")

    assert found.status_code == 200
    assert missing.status_code == 404


@pytest.mark.anyio
async def test_unknown_robot_is_hidden_without_permission(username):
    set_role(username, "operator")
    grant_view(username)

    async with new_client() as client:
        await login(client, username)
        response = await client.get("/robot-settings/0")

    assert response.status_code == 403


@pytest.mark.anyio
async def test_web_settings_are_not_logged_for_the_robot(username, caplog):
    set_role(username, "admin")

    with caplog.at_level(logging.INFO, logger="gureumi.robot"):
        async with new_client() as client:
            await login(client, username)
            await client.get(f"/robot-settings/{ROBOT_ID}")

    assert not [r for r in caplog.records if r.name == "gureumi.robot"]
