import logging

from fastapi.testclient import TestClient

from app.auth.dependencies import get_current_user
from app.database import get_db
from app.main import app
from app.maps.service import MapStore


def test_png_endpoint(client):
    metadata = client.get("/maps/room").json()
    response = client.get(metadata["image_url"])
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.content.startswith(b"\x89PNG\r\n\x1a\n")
    assert response.headers["etag"] == f'"{metadata["version"]}"'
    assert response.headers["cache-control"] == "private, max-age=31536000, immutable"


def test_png_endpoint_requires_login():
    app.dependency_overrides[get_db] = lambda: None
    try:
        with TestClient(app) as client:
            assert client.get("/maps/room/image.png").status_code == 401
    finally:
        app.dependency_overrides.pop(get_db)


def test_missing_map_returns_404(client):
    assert client.get("/maps/missing/image.png").status_code == 404


def test_broken_map_returns_generic_error(client, map_files):
    (map_files[0] / "room/map.yaml").write_text("resolution: not-a-number")
    response = client.get("/maps/room/image.png")
    assert response.status_code == 500
    assert response.json() == {"detail": "지도 파일을 읽을 수 없습니다."}


def test_missing_yaml_is_not_found(client, map_files):
    (map_files[0] / "room/map.yaml").unlink()
    assert client.get("/maps/room/image.png").status_code == 404


def test_missing_pgm_is_server_error_and_logged(client, map_files, caplog):
    (map_files[0] / "room/room.pgm").unlink()
    with caplog.at_level(logging.ERROR, logger="uvicorn.error"):
        response = client.get("/maps/room/image.png")
    assert response.status_code == 500
    assert response.json() == {"detail": "지도 파일을 읽을 수 없습니다."}
    assert any(
        record.exc_info and isinstance(record.exc_info[1], FileNotFoundError)
        for record in caplog.records
    )
    assert "map.load_failed map_id=room" in caplog.text


def test_main_app_initializes_map_store():
    app.dependency_overrides[get_current_user] = lambda: {"username": "test"}
    try:
        with TestClient(app) as client:
            assert isinstance(app.state.map_store, MapStore)
            metadata = client.get("/maps/room").json()
            assert client.get(metadata["image_url"]).status_code == 200
    finally:
        app.dependency_overrides.pop(get_current_user)
