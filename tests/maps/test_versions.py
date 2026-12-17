import yaml
from PIL import Image

from app.maps.service import MapStore


def test_yaml_and_pgm_changes_invalidate_version(map_files):
    directory, source = map_files
    store = MapStore(directory)
    before = store.load("room")
    source["resolution"] = 0.1
    (directory / "room/map.yaml").write_text(yaml.safe_dump(source))
    after = store.load("room")
    assert after.version != before.version
    assert after.source.resolution == 0.1
    image = Image.new("L", (3, 2), color=25)
    image.save(directory / "room/room.pgm")
    assert store.load("room").version != after.version


def test_version_depends_on_content_not_directory(map_files, tmp_path):
    directory, _ = map_files
    before = MapStore(directory).load("room")
    assert MapStore(directory).load("room").version == before.version
    (tmp_path / "another").mkdir()
    (tmp_path / "another/map.yaml").write_bytes(
        (directory / "room/map.yaml").read_bytes()
    )
    (tmp_path / "another/room.pgm").write_bytes(
        (directory / "room/room.pgm").read_bytes()
    )
    assert MapStore(directory).load("another").version == before.version


def test_old_version_is_rejected_after_map_change(client, map_files):
    metadata = client.get("/maps/room").json()
    directory, source = map_files
    source["resolution"] = 0.2
    (directory / "room/map.yaml").write_text(yaml.safe_dump(source))
    response = client.get(metadata["image_url"])
    assert response.status_code == 409
    new_metadata = client.get("/maps/room").json()
    assert new_metadata["version"] != metadata["version"]
    assert new_metadata["resolution"] == 0.2
    assert client.get(new_metadata["image_url"]).status_code == 200


def test_image_version_is_required_and_validated(client):
    assert client.get("/maps/room/image.png").status_code == 422
    assert client.get("/maps/room/image.png?version=invalid").status_code == 422
