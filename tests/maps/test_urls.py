import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.auth.dependencies import get_current_user
from app.maps.dependencies import get_map_store
from app.maps.router import router
from app.maps.service import MapStore


def map_app(map_files):
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: {"username": "test"}
    store = MapStore(map_files[0])
    app.dependency_overrides[get_map_store] = lambda: store
    return app


@pytest.mark.parametrize("base_url", ["https://example.com", "http://internal:8000"])
def test_image_url_uses_mounted_prefix(map_files, base_url):
    parent = FastAPI()
    parent.mount("/api", map_app(map_files))
    with TestClient(parent, base_url=base_url) as client:
        response = client.get("/api/maps/room")
        assert response.status_code == 200
        metadata = response.json()
        assert metadata["image_url"] == (
            f"/api/maps/room/image.png?version={metadata['version']}"
        )
        assert client.get(metadata["image_url"]).status_code == 200


@pytest.mark.parametrize("base_url", ["https://example.com", "http://internal:8000"])
def test_image_url_uses_root_path(map_files, base_url):
    with TestClient(map_app(map_files), root_path="/api", base_url=base_url) as client:
        metadata = client.get("/maps/room").json()
        assert metadata["image_url"] == (
            f"/api/maps/room/image.png?version={metadata['version']}"
        )
        assert client.get(metadata["image_url"]).status_code == 200
