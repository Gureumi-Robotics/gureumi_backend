import json
from math import cos, sin

import pytest
from fastapi.testclient import TestClient

from app.auth.dependencies import get_current_user
from app.config import settings
from app.main import app


def test_fixed_nodes_use_original_image_coordinates(client, map_files):
    root, source = map_files
    x, y, _ = source["origin"]
    nodes = {
        "map_id": "room",
        "frame_id": "map",
        "nodes": [{"id": 1, "name": "체크포인트", "x": x, "y": y}],
    }
    (root / "room" / "nodes.json").write_text(json.dumps(nodes), encoding="utf-8")

    metadata = client.get("/maps/room").json()
    combined = client.get("/maps/room?include=nodes")
    assert combined.status_code == 200
    assert "nodes" not in metadata
    assert combined.json() == {
        **metadata,
        "nodes": [{"id": 1, "name": "체크포인트", "x": 0, "y": 2}],
    }
    assert client.get("/maps/room/nodes").status_code == 404


def test_map_without_node_file_returns_empty_list(client):
    assert client.get("/maps/room").status_code == 200
    response = client.get("/maps/room?include=nodes")
    assert response.status_code == 200
    assert response.json()["nodes"] == []


def test_node_file_from_different_map_is_rejected(client, map_files):
    root, _ = map_files
    wrong_map = {"map_id": "other", "frame_id": "map", "nodes": []}
    (root / "room" / "nodes.json").write_text(json.dumps(wrong_map), encoding="utf-8")
    response = client.get("/maps/room?include=nodes")
    assert response.status_code == 200
    assert response.json()["image_url"]
    assert response.json()["nodes"] == []
    assert any(
        warning["code"] == "MAP_NODES_LOAD_FAILED"
        for warning in response.json()["warnings"]
    )


def test_robot_routes_are_relayed_as_complete_pixel_coordinates(map_files, monkeypatch):
    root, source = map_files
    x, y, yaw = source["origin"]
    scale = source["resolution"]
    first = {"x": x, "y": y}
    second = {
        "x": x + scale * (cos(yaw) - sin(yaw)),
        "y": y + scale * (sin(yaw) + cos(yaw)),
    }
    frame = {"map_id": "room", "frame_id": "map"}
    (root / "room" / "routes.json").write_text(
        "예시 파일은 서버가 읽지 않음", encoding="utf-8"
    )
    monkeypatch.setattr(settings, "MAP_DIRECTORY", root)
    monkeypatch.setitem(
        app.dependency_overrides, get_current_user, lambda: {"username": "test"}
    )

    with (
        TestClient(app) as client,
        client.websocket_connect("/maps/room/routes") as web,
    ):
        version = client.get("/maps/room").json()["version"]
        empty = {
            "type": "planned_routes",
            "map_id": "room",
            "map_version": version,
            "routes": [],
        }
        assert web.receive_json() == empty

        with client.websocket_connect("/ws/robot?robot_id=101") as robot:
            robot.send_json(
                {"type": "device", "data": {"jetson_status": 1, "mode": "auto"}}
            )
            robot.send_json(
                {
                    "type": "planned_routes",
                    "data": {
                        **frame,
                        "radius_m": 0.35,
                        "routes": [{"node_ids": [10, 11], "points": [first, second]}],
                    },
                }
            )
            received = web.receive_json()
            points = received["routes"][0]["points"]
            assert received == {**empty, "routes": [{"points": points}]}
            device = app.state.robot_telemetry.latest(101, "device")
            assert device is not None
            assert device.message.data.mode == "auto"
            assert points[0] == {"x": 0, "y": 2}
            assert points[1] == pytest.approx({"x": 1, "y": 1})
            with client.websocket_connect("/maps/room/routes") as reopened:
                assert reopened.receive_json() == received

            robot.send_json(
                {
                    "type": "planned_routes",
                    "data": {**frame, "routes": [{"points": [second, first]}]},
                }
            )
            assert web.receive_json() == {**empty, "routes": [{"points": points[::-1]}]}

        assert web.receive_json() == empty
        assert client.get("/maps/room?include=nodes").json()["nodes"] == []
