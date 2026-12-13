import asyncio
import secrets

import bcrypt
import psycopg
import pytest
from psycopg.rows import dict_row

from app.config import ROBOT_ID, settings
from app.delivery.service import assign_next_delivery
from app.main import app
from app.robot.schemas import JetsonHeartbeat, RobotMode
from app.robot.service import RobotControlState, RobotModeState, RobotSignalState
from test_auth import PASSWORD, login, new_client, run_sql

PLACES = {"origin": "물류실", "destination": "카페 라운지"}


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def make_user():
    run_sql("DELETE FROM deliveries")
    names = []

    def make(role: str) -> str:
        name = f"test_{secrets.token_hex(4)}"
        password_hash = bcrypt.hashpw(PASSWORD.encode(), bcrypt.gensalt()).decode()
        run_sql(
            "INSERT INTO users (username, name, role, password_hash) VALUES (%s, %s, %s, %s)",
            (name, name, role, password_hash),
        )
        names.append(name)
        return name

    yield make
    run_sql("DELETE FROM deliveries")
    for name in names:
        run_sql("DELETE FROM users WHERE username = %s", (name,))


@pytest.fixture
def robot():
    app.state.robot_signal = RobotSignalState(timeout_seconds=5.0)
    app.state.robot_mode = RobotModeState(switch_timeout_seconds=5.0)
    app.state.robot_control = RobotControlState(timeout_seconds=60.0)
    app.state.robot_signal.record(JetsonHeartbeat(jetson_status=1, mode=RobotMode.MANUAL))
    return app.state


def finish_active_delivery() -> None:
    run_sql(
        "UPDATE deliveries SET status = 'completed' WHERE robot_id = %s AND status = 'waiting'",
        (ROBOT_ID,),
    )


def active_count() -> int:
    row = run_sql(
        """
        SELECT count(*) FROM deliveries
        WHERE robot_id = %s AND status IN ('waiting', 'moving', 'arrived')
        """,
        (ROBOT_ID,),
    )
    return row[0]


@pytest.mark.anyio
async def test_create_requires_operator(make_user, robot):
    async with new_client() as client:
        assert (await client.post("/deliveries", json=PLACES)).status_code == 401

    async with new_client() as client:
        await login(client, make_user("viewer"))
        assert (await client.post("/deliveries", json=PLACES)).status_code == 403

    for role in ("operator", "admin"):
        async with new_client() as client:
            await login(client, make_user(role))
            assert (await client.post("/deliveries", json=PLACES)).status_code == 201

    assert run_sql("SELECT count(*) FROM deliveries") == (2,)


@pytest.mark.anyio
async def test_create_rejects_invalid_input(make_user, robot):
    invalid_bodies = [
        {"destination": "카페 라운지"},
        {"origin": "물류실"},
        {"origin": "", "destination": "카페 라운지"},
        {"origin": "물류실", "destination": "물류실"},
        {"origin": " 물류실 ", "destination": "물류실"},
        {**PLACES, "priority": "high"},
    ]

    async with new_client() as client:
        await login(client, make_user("operator"))
        for body in invalid_bodies:
            assert (await client.post("/deliveries", json=body)).status_code == 422, body

    assert run_sql("SELECT count(*) FROM deliveries") == (0,)


@pytest.mark.anyio
async def test_create_assigns_free_robot_then_queues(make_user, robot):
    username = make_user("operator")
    body = {
        **PLACES,
        "waypoints": ["로비"],
        "item": "서류 봉투 1",
        "memo": "받는 사람, 전달 방법",
        "priority": "urgent",
    }

    async with new_client() as client:
        await login(client, username)
        first = (await client.post("/deliveries", json=body)).json()
        second = (await client.post("/deliveries", json=PLACES)).json()

    user_id = run_sql("SELECT id FROM users WHERE username = %s", (username,))[0]
    assert first["status"] == "waiting"
    assert first["robot_id"] == ROBOT_ID
    assert first["assigned_at"] is not None
    assert first["requested_by"] == user_id
    assert first["waypoints"] == ["로비"]
    assert first["item"] == "서류 봉투 1"
    assert first["priority"] == "urgent"

    assert second["status"] == "waiting"
    assert second["robot_id"] is None
    assert second["assigned_at"] is None
    assert second["waypoints"] == []
    assert second["priority"] == "normal"


@pytest.mark.anyio
async def test_unavailable_robot_keeps_delivery_unassigned(make_user, robot):
    async with new_client() as client:
        await login(client, make_user("operator"))

        robot.robot_signal = RobotSignalState(timeout_seconds=5.0)
        disconnected = (await client.post("/deliveries", json=PLACES)).json()

        robot.robot_signal.record(JetsonHeartbeat(jetson_status=1, mode=RobotMode.MANUAL))
        robot.robot_mode.start_switch(RobotMode.AUTO)
        switching = (await client.post("/deliveries", json=PLACES)).json()

    assert disconnected["robot_id"] is None
    assert switching["robot_id"] is None


@pytest.mark.anyio
async def test_manual_control_still_assigns(make_user, robot):
    robot.robot_control.acquire("someone")

    async with new_client() as client:
        await login(client, make_user("operator"))
        created = (await client.post("/deliveries", json=PLACES)).json()

    assert created["robot_id"] == ROBOT_ID


@pytest.mark.anyio
async def test_queue_assigns_urgent_first_then_oldest(make_user, robot):
    async with new_client() as client:
        await login(client, make_user("operator"))
        await client.post("/deliveries", json=PLACES)
        a = (await client.post("/deliveries", json=PLACES)).json()["id"]
        b = (await client.post("/deliveries", json=PLACES)).json()["id"]
        c = (await client.post("/deliveries", json={**PLACES, "priority": "urgent"})).json()["id"]

    assigned = []
    async with await psycopg.AsyncConnection.connect(
        settings.DATABASE_URL.get_secret_value(), row_factory=dict_row, autocommit=True
    ) as conn:
        assert await assign_next_delivery(conn, ROBOT_ID, robot.robot_signal, robot.robot_mode) is None

        for _ in range(3):
            finish_active_delivery()
            assigned.append(
                await assign_next_delivery(conn, ROBOT_ID, robot.robot_signal, robot.robot_mode)
            )

        finish_active_delivery()
        assert await assign_next_delivery(conn, ROBOT_ID, robot.robot_signal, robot.robot_mode) is None

    assert assigned == [c, a, b]


@pytest.mark.anyio
async def test_concurrent_creates_assign_only_one(make_user, robot):
    async with new_client() as client:
        await login(client, make_user("operator"))
        responses = await asyncio.gather(
            *(client.post("/deliveries", json=PLACES) for _ in range(10))
        )

    assert [r.status_code for r in responses] == [201] * 10
    assert sum(r.json()["robot_id"] == ROBOT_ID for r in responses) == 1
    assert active_count() == 1


def test_db_blocks_second_active_delivery(make_user):
    user_id = run_sql(
        "SELECT id FROM users WHERE username = %s", (make_user("operator"),)
    )[0]
    insert = """
        INSERT INTO deliveries (origin, destination, robot_id, requested_by)
        VALUES ('물류실', '카페 라운지', %s, %s)
    """
    run_sql(insert, (ROBOT_ID, user_id))

    with pytest.raises(psycopg.errors.UniqueViolation):
        run_sql(insert, (ROBOT_ID, user_id))


@pytest.mark.anyio
async def test_robot_availability(make_user, robot):
    async with new_client() as client:
        assert (await client.get("/deliveries/robot-availability")).status_code == 401

        viewer = make_user("viewer")
        await login(client, viewer)

        async def check():
            response = await client.get("/deliveries/robot-availability")
            assert response.status_code == 200
            data = response.json()
            assert data["robot_id"] == ROBOT_ID
            return data["assignable"], data["reason"], data["warning"]

        assert await check() == (True, None, None)

        robot.robot_control.acquire("someone")
        assert await check() == (True, None, "수동 조작 중 · 배정 시 조작 해제 필요")
        robot.robot_control.release("someone")

        user_id = run_sql("SELECT id FROM users WHERE username = %s", (viewer,))[0]
        run_sql(
            """
            INSERT INTO deliveries (origin, destination, robot_id, requested_by)
            VALUES ('물류실', '카페 라운지', %s, %s)
            """,
            (ROBOT_ID, user_id),
        )
        assert await check() == (False, "작업 중", None)

        robot.robot_mode.start_switch(RobotMode.AUTO)
        assert await check() == (False, "모드 전환 중", None)

        robot.robot_signal = RobotSignalState(timeout_seconds=5.0)
        assert await check() == (False, "연결 끊김", None)
