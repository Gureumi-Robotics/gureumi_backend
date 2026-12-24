import logging

import pytest

from helpers import new_client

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
