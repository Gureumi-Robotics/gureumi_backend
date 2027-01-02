import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.robot.schemas import DeviceMessage
from app.robot.service import SERVER_ONLY_SETTINGS, RobotConnection, RobotTelemetryState
from app.web.schemas import RobotSettings
from helpers import PASSWORD, login, new_client, run_sql

ROBOT_ID = 101
WEB_FIELDS = set(RobotSettings.model_fields)
# Jetson 응답 = 웹 응답에서 호기 번호, 서버 전용 설정, 웹 전용 정보를 뺀 것
JETSON_FIELDS = WEB_FIELDS - {"robot_id", "applied_settings_version", "can_edit"} - SERVER_ONLY_SETTINGS


@pytest.fixture(autouse=True)
def telemetry():
    app.state.robot_telemetry = RobotTelemetryState()
    return app.state.robot_telemetry


@pytest.fixture(autouse=True)
def connection():
    app.state.robot_connection = RobotConnection()
    return app.state.robot_connection


@pytest.mark.anyio
async def test_jetson_reads_settings_without_login():
    async with new_client() as client:
        response = await client.get(f"/robots/{ROBOT_ID}/settings")

    assert response.status_code == 200
    settings = response.json()
    assert set(settings) == JETSON_FIELDS
    assert settings["max_speed_m_s"] == 0.2
    assert settings["settings_version"] == 1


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


def grant(username: str, permission: str) -> None:
    run_sql(
        """
        INSERT INTO robot_permissions (user_id, robot_id, permission)
        SELECT id, %s, %s FROM users WHERE username = %s
        """,
        (ROBOT_ID, permission, username),
    )


def grant_view(username: str) -> None:
    grant(username, "view")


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
    assert set(settings) == WEB_FIELDS
    assert settings["robot_id"] == ROBOT_ID
    assert settings["battery_low_voltage_v"] == 11.0
    assert settings["applied_settings_version"] is None
    assert settings["can_edit"] is False


@pytest.mark.anyio
async def test_web_settings_show_applied_version_and_edit_permission(username, telemetry):
    set_role(username, "operator")
    grant_view(username)
    grant(username, "settings")
    telemetry.record(
        ROBOT_ID,
        DeviceMessage.model_validate(
            {"type": "device", "data": {"jetson_status": 1, "mode": "manual", "settings_version": 1}}
        ),
    )

    async with new_client() as client:
        await login(client, username)
        settings = (await client.get(f"/robot-settings/{ROBOT_ID}")).json()

    assert settings["applied_settings_version"] == 1
    assert settings["can_edit"] is True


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


@pytest.fixture
def restore_settings():
    yield
    run_sql(
        """
        UPDATE robot_settings
        SET max_speed_m_s = DEFAULT, battery_low_voltage_v = DEFAULT, settings_version = DEFAULT
        WHERE robot_id = %s
        """,
        (ROBOT_ID,),
    )


def saved_settings() -> tuple:
    return run_sql(
        "SELECT max_speed_m_s, settings_version FROM robot_settings WHERE robot_id = %s",
        (ROBOT_ID,),
    )


@pytest.mark.anyio
async def test_update_settings_with_settings_permission(username, restore_settings):
    set_role(username, "operator")
    grant(username, "settings")

    async with new_client() as client:
        await login(client, username)
        response = await client.patch(f"/robot-settings/{ROBOT_ID}", json={"max_speed_m_s": 0.3})

    assert response.status_code == 200
    settings = response.json()
    assert settings["max_speed_m_s"] == 0.3
    assert settings["settings_version"] == 2
    assert settings["can_edit"] is True
    assert saved_settings() == (0.3, 2)


@pytest.mark.anyio
async def test_update_settings_requires_settings_permission(username, restore_settings):
    set_role(username, "operator")
    grant_view(username)

    async with new_client() as client:
        await login(client, username)
        response = await client.patch(f"/robot-settings/{ROBOT_ID}", json={"max_speed_m_s": 0.3})

    assert response.status_code == 403
    assert saved_settings() == (0.2, 1)


@pytest.mark.anyio
@pytest.mark.parametrize(
    "body",
    [
        {},
        {"max_speed_m_s": None},
        {"max_speed_m_s": 0},
        {"auto_return_battery_percent": 101},
        {"video_before_seconds": -1},
        {"settings_version": 5},
        {"unknown": 1},
    ],
)
async def test_update_settings_rejects_invalid_values(username, restore_settings, body):
    set_role(username, "admin")

    async with new_client() as client:
        await login(client, username)
        response = await client.patch(f"/robot-settings/{ROBOT_ID}", json=body)

    assert response.status_code == 422
    assert saved_settings() == (0.2, 1)


@pytest.mark.anyio
async def test_update_settings_for_unknown_robot(username):
    set_role(username, "admin")

    async with new_client() as client:
        await login(client, username)
        response = await client.patch("/robot-settings/0", json={"max_speed_m_s": 0.3})

    assert response.status_code == 404


def connect_robot(connection: RobotConnection, robot_id: int = ROBOT_ID) -> SimpleNamespace:
    socket = SimpleNamespace(send_json=AsyncMock())
    connection.register(socket, robot_id)
    return socket


async def patch_as_admin(username: str, body: dict):
    set_role(username, "admin")
    async with new_client() as client:
        await login(client, username)
        return await client.patch(f"/robot-settings/{ROBOT_ID}", json=body)


@pytest.mark.anyio
async def test_robot_is_notified_when_jetson_setting_changes(username, restore_settings, connection):
    socket = connect_robot(connection)

    response = await patch_as_admin(username, {"max_speed_m_s": 0.3})

    assert response.status_code == 200
    socket.send_json.assert_awaited_once_with({"type": "settings_changed", "settings_version": 2})


@pytest.mark.anyio
async def test_robot_is_not_notified_for_server_only_setting(username, restore_settings, connection):
    socket = connect_robot(connection)

    response = await patch_as_admin(username, {"battery_low_voltage_v": 10.5})

    assert response.status_code == 200
    socket.send_json.assert_not_awaited()


@pytest.mark.anyio
async def test_other_robot_is_not_notified(username, restore_settings, connection):
    socket = connect_robot(connection, robot_id=102)

    response = await patch_as_admin(username, {"max_speed_m_s": 0.3})

    assert response.status_code == 200
    socket.send_json.assert_not_awaited()


@pytest.mark.anyio
async def test_settings_are_saved_when_notify_fails(username, restore_settings, connection):
    socket = connect_robot(connection)
    socket.send_json.side_effect = OSError

    response = await patch_as_admin(username, {"max_speed_m_s": 0.3})

    assert response.status_code == 200
    assert saved_settings() == (0.3, 2)


def test_connected_jetson_receives_settings_changed(username, restore_settings):
    set_role(username, "admin")

    with TestClient(app) as client:
        client.post("/auth/login", json={"username": username, "password": PASSWORD})
        with client.websocket_connect(f"/ws/robot?robot_id={ROBOT_ID}") as jetson:
            response = client.patch(f"/robot-settings/{ROBOT_ID}", json={"max_speed_m_s": 0.3})

            assert response.status_code == 200
            assert jetson.receive_json() == {"type": "settings_changed", "settings_version": 2}
