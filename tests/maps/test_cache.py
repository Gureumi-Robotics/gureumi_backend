from concurrent.futures import ThreadPoolExecutor
from shutil import copytree
from threading import Barrier
from unittest.mock import patch

import pytest
import yaml
from PIL import Image

from app.maps.service import MapStore


def test_unchanged_map_uses_cached_png(map_files):
    store = MapStore(map_files[0])
    before = store.load("room")
    with patch("app.maps.service.Image.open") as image_open:
        assert store.load("room") is before
        image_open.assert_not_called()


def test_yaml_and_pgm_changes_refresh_cache_and_version(map_files):
    directory, source = map_files
    store = MapStore(directory)
    before = store.load("room")
    source["resolution"] = 0.1
    (directory / "room/map.yaml").write_text(yaml.safe_dump(source))
    after = store.load("room")
    assert after is not before
    assert after.version != before.version
    assert after.source.resolution == 0.1
    image = Image.new("L", (3, 2), color=25)
    image.save(directory / "room/room.pgm")
    changed = store.load("room")
    assert changed.png != after.png
    assert changed.version != after.version
    assert store.load("room") is changed


@pytest.mark.parametrize("endpoint", ["metadata", "image"])
def test_missing_pgm_does_not_return_cached_map(client, map_files, endpoint):
    metadata = client.get("/maps/room").json()
    url = metadata["image_url"] if endpoint == "image" else "/maps/room"
    assert client.get(url).status_code == 200
    (map_files[0] / "room/room.pgm").unlink()
    assert client.get(url).status_code == 500


def test_different_maps_can_convert_concurrently(map_files):
    directory, _ = map_files
    copytree(directory / "room", directory / "another")
    store = MapStore(directory)
    both_converting = Barrier(2)
    open_image = Image.open

    def open_together(*args, **kwargs):
        both_converting.wait(timeout=3)
        return open_image(*args, **kwargs)

    with patch("app.maps.service.Image.open", side_effect=open_together):
        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(store.load, "room")
            second = pool.submit(store.load, "another")
            assert first.result(timeout=5).png == second.result(timeout=5).png


def test_same_map_concurrent_requests_convert_once(map_files):
    store = MapStore(map_files[0])
    start = Barrier(4)

    def load_together():
        start.wait(timeout=3)
        return store.load("room")

    with patch("app.maps.service.Image.open", wraps=Image.open) as open_image:
        with ThreadPoolExecutor(max_workers=4) as pool:
            futures = [pool.submit(load_together) for _ in range(4)]
            results = [future.result(timeout=5) for future in futures]
        assert all(snapshot is results[0] for snapshot in results)
        assert open_image.call_count == 1
