import hashlib
import xml.etree.ElementTree as ET

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.database import get_db
from app.maps.router import router
from app.maps.service import MapStore


def prepare_svg(map_files):
    store = MapStore(map_files[0])
    snapshot = store.load("room")
    directory = map_files[0] / "room"
    (directory / "map.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="3" height="2" '
        f'viewBox="0 0 3 2" data-source-version="{snapshot.version}">'
        '<path d="M0 0L3 2" stroke="black"/></svg>'
    )
    drawing = store.load_drawing("room", snapshot).drawing
    assert drawing is not None
    return snapshot, drawing


def test_svg_endpoint_returns_authenticated_image_with_headers(client, map_files):
    snapshot, drawing = prepare_svg(map_files)
    response = client.get(f"/maps/room/map.svg?version={drawing.version}")
    assert response.status_code == 200
    assert response.content == drawing.svg
    assert response.headers["content-type"].startswith("image/svg+xml")
    assert response.headers["cache-control"] == "private, max-age=31536000, immutable"
    assert response.headers["etag"] == f'"{drawing.version}"'
    assert response.headers["content-security-policy"] == "default-src 'none'"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert hashlib.sha256(response.content).hexdigest() == drawing.version
    assert (
        ET.fromstring(response.content).get("data-source-version") == snapshot.version
    )


def test_svg_endpoint_rejects_outdated_version(client, map_files):
    prepare_svg(map_files)
    assert client.get("/maps/room/map.svg?version=" + "0" * 64).status_code == 409


def test_svg_endpoint_returns_not_found_when_drawing_is_missing(client):
    assert client.get("/maps/room/map.svg?version=" + "a" * 64).status_code == 404


@pytest.mark.parametrize("query", ["", "?version=wrong"])
def test_svg_endpoint_requires_valid_version(client, query):
    assert client.get("/maps/room/map.svg" + query).status_code == 422


def test_svg_endpoint_requires_login():
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_db] = lambda: None
    with TestClient(app) as client:
        assert client.get("/maps/room/map.svg?version=" + "a" * 64).status_code == 401
