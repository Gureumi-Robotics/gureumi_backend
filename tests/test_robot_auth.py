import os
import subprocess
import sys
import time

import pytest
from fastapi import WebSocketDisconnect
from fastapi.testclient import TestClient

from app.auth.service import hash_token
from app.config import settings
from app.main import app
from helpers import new_client, run_sql

ROBOT_ID = 101


@pytest.fixture
def no_robot_key():
    run_sql("DELETE FROM robot_keys WHERE robot_id = %s", (ROBOT_ID,))
    yield
    run_sql("DELETE FROM robot_keys WHERE robot_id = %s", (ROBOT_ID,))


def create_key(robot_id: int) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "scripts/create_robot_key.py", str(robot_id)],
        env={**os.environ, "PYTHONPATH": "src"},
        capture_output=True,
        text=True,
    )


def saved_hash() -> str | None:
    row = run_sql("SELECT key_hash FROM robot_keys WHERE robot_id = %s", (ROBOT_ID,))
    return row[0] if row else None


def test_key_script_saves_only_the_hash(no_robot_key):
    result = create_key(ROBOT_ID)
    key = result.stdout.splitlines()[-1]

    assert result.returncode == 0
    assert saved_hash() == hash_token(key)
    assert run_sql("SELECT 1 FROM robot_keys WHERE key_hash = %s", (key,)) is None


def test_key_script_replaces_old_key(no_robot_key):
    old_key = create_key(ROBOT_ID).stdout.splitlines()[-1]
    new_key = create_key(ROBOT_ID).stdout.splitlines()[-1]

    assert new_key != old_key
    assert saved_hash() == hash_token(new_key)


def test_key_script_rejects_unknown_robot():
    result = create_key(0)

    assert result.returncode != 0
    assert "없는 호기" in result.stderr


KEY = "test-robot-key"


@pytest.fixture
def robot_key(no_robot_key):
    run_sql(
        "INSERT INTO robot_keys (robot_id, key_hash) VALUES (%s, %s)",
        (ROBOT_ID, hash_token(KEY)),
    )


@pytest.fixture
def auth_on(monkeypatch):
    monkeypatch.setattr(settings, "ROBOT_AUTH_REQUIRED", True)


async def get_settings(robot_id: int, headers: dict[str, str]):
    async with new_client() as client:
        return await client.get(f"/robots/{robot_id}/settings", headers=headers)


@pytest.mark.anyio
async def test_settings_with_right_key(robot_key, auth_on):
    response = await get_settings(ROBOT_ID, {"Authorization": f"Bearer {KEY}"})

    assert response.status_code == 200


@pytest.mark.anyio
@pytest.mark.parametrize(
    "authorization", [None, "Bearer wrong-key", f"Basic {KEY}", KEY]
)
async def test_settings_without_right_key(robot_key, auth_on, authorization):
    headers = {"Authorization": authorization} if authorization else {}
    response = await get_settings(ROBOT_ID, headers)

    assert response.status_code == 401


@pytest.mark.anyio
async def test_settings_with_other_robot_key(robot_key, auth_on):
    response = await get_settings(102, {"Authorization": f"Bearer {KEY}"})

    assert response.status_code == 403


HEARTBEAT = {"jetson_status": 1, "mode": "auto"}


# 서버가 키 확인(DB 조회)을 마치고 heartbeat를 처리할 때까지 기다림
def wait_for_heartbeat() -> None:
    deadline = time.monotonic() + 2
    while app.state.robot_signal.current_status() != 1:
        assert time.monotonic() < deadline
        time.sleep(0.01)


@pytest.mark.parametrize(
    ("robot_id", "headers"),
    [
        (ROBOT_ID, {}),
        (ROBOT_ID, {"Authorization": "Bearer wrong-key"}),
        (102, {"Authorization": f"Bearer {KEY}"}),
    ],
)
def test_socket_without_right_key_is_rejected(robot_key, auth_on, robot_id, headers):
    with TestClient(app) as client:
        with pytest.raises(WebSocketDisconnect) as rejected:
            with client.websocket_connect(f"/ws/robot?robot_id={robot_id}", headers=headers) as fake:
                fake.send_json(HEARTBEAT)
                fake.receive_text()

        assert rejected.value.code == 1008
        assert app.state.robot_signal.current_status() == 0

        # 거절된 접속이 연결 자리를 차지하지 않아서 진짜 로봇은 접속됨
        with client.websocket_connect(
            f"/ws/robot?robot_id={ROBOT_ID}", headers={"Authorization": f"Bearer {KEY}"}
        ) as jetson:
            jetson.send_json(HEARTBEAT)
            wait_for_heartbeat()

