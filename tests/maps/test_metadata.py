import logging
import re

from fastapi.testclient import TestClient

from app.database import get_db
from app.main import app


def test_metadata_matches_source_and_png(client):
    response = client.get("/maps/room")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    metadata = response.json()
    version = metadata["version"]
    assert re.fullmatch(r"[a-f0-9]{64}", version)
    assert metadata == {
        "map_id": "room",
        "version": version,
        "image_url": f"/maps/room/image.png?version={version}",
        "width": 3,
        "height": 2,
        "resolution": 0.05,
        "origin": {"x": -0.5, "y": -3.5, "yaw": 0.2},
        "mode": "trinary",
        "negate": 0,
        "occupied_thresh": 0.65,
        "free_thresh": 0.25,
        "svg_url": None,
        "svg_version": None,
        "display": {"width": 2, "height": 3, "matrix": [0, 1, -1, 0, 2, 0]},
        "warnings": [
            {
                "code": "SVG_MISSING",
                "message": "SVG 도면이 없어 원본 지도를 표시합니다.",
            }
        ],
    }
    assert client.get(metadata["image_url"]).status_code == 200


def test_metadata_requires_login():
    app.dependency_overrides[get_db] = lambda: None
    try:
        with TestClient(app) as client:
            assert client.get("/maps/room").status_code == 401
    finally:
        app.dependency_overrides.pop(get_db)


def test_missing_map_returns_404(client):
    assert client.get("/maps/missing").status_code == 404


def test_missing_yaml_returns_404(client, map_files):
    (map_files[0] / "room/map.yaml").unlink()
    assert client.get("/maps/room").status_code == 404


def test_missing_pgm_returns_500_and_logs_error(client, map_files, caplog):
    (map_files[0] / "room/room.pgm").unlink()
    with caplog.at_level(logging.ERROR, logger="uvicorn.error"):
        response = client.get("/maps/room")
    assert response.status_code == 500
    assert "map.load_failed map_id=room" in caplog.text
