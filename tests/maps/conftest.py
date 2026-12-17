import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from app.auth.dependencies import get_current_user
from app.maps import router as maps_router
from app.maps.dependencies import get_map_store
from app.maps.service import MapStore


@pytest.fixture
def map_files(tmp_path):
    directory = tmp_path / "room"
    directory.mkdir()
    image = Image.new("L", (3, 2))
    image.putdata([0, 205, 254, 255, 13, 100])
    image.save(directory / "room.pgm")
    source = {
        "image": "room.pgm",
        "resolution": 0.05,
        "origin": [-0.5, -3.5, 0.2],
        "negate": 0,
        "occupied_thresh": 0.65,
        "free_thresh": 0.25,
    }
    (directory / "map.yaml").write_text(yaml.safe_dump(source))
    return tmp_path, source


@pytest.fixture
def client(map_files):
    app = FastAPI()
    app.include_router(maps_router.router)
    app.dependency_overrides[get_current_user] = lambda: {"username": "test"}
    store = MapStore(map_files[0])
    app.dependency_overrides[get_map_store] = lambda: store
    with TestClient(app) as client:
        yield client
