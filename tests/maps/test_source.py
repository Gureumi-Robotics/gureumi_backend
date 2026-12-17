import pytest
import yaml
from PIL import Image
from pydantic import ValidationError

from app.config import settings
from app.maps.schemas import MapSource
from app.maps.service import MapNotFoundError, MapStore


def test_reads_pgm_and_yaml_together(map_files):
    snapshot = MapStore(map_files[0]).load("room")
    assert (snapshot.width, snapshot.height) == (3, 2)
    assert snapshot.source.resolution == 0.05
    assert snapshot.source.origin == (-0.5, -3.5, 0.2)
    assert snapshot.source.mode == "trinary"


def test_bundled_room_map():
    snapshot = MapStore(settings.MAP_DIRECTORY).load("room")
    assert (snapshot.width, snapshot.height) == (80, 95)
    assert snapshot.source.resolution == pytest.approx(0.05)


def test_missing_map(map_files):
    with pytest.raises(MapNotFoundError):
        MapStore(map_files[0]).load("missing")


def test_missing_yaml_is_map_not_found(map_files):
    (map_files[0] / "room/map.yaml").unlink()
    with pytest.raises(MapNotFoundError):
        MapStore(map_files[0]).load("room")


def test_missing_pgm_is_file_error(map_files):
    (map_files[0] / "room/room.pgm").unlink()
    with pytest.raises(FileNotFoundError):
        MapStore(map_files[0]).load("room")


def test_map_cannot_read_outside_directory(map_files):
    directory, source = map_files
    store = MapStore(directory)
    for map_id in ("../room", "", "/etc", "room/other"):
        with pytest.raises(MapNotFoundError):
            store.load(map_id)
    source["image"] = "../../outside.pgm"
    (directory / "room/map.yaml").write_text(yaml.safe_dump(source))
    with pytest.raises(ValueError, match="지도 폴더 외부 이미지 경로"):
        store.load("room")


def test_non_pgm_image_is_rejected(map_files):
    image = Image.new("RGB", (3, 2))
    image.save(map_files[0] / "room/room.pgm")
    with pytest.raises(ValueError, match="8비트 흑백 PGM만 지원"):
        MapStore(map_files[0]).load("room")


@pytest.mark.parametrize(
    "field,value",
    [
        ("resolution", 0),
        ("resolution", float("nan")),
        ("origin", [0, float("inf"), 0]),
        ("negate", 2),
        ("free_thresh", 0.8),
        ("occupied_thresh", 1.1),
    ],
)
def test_invalid_geometry_is_rejected(map_files, field, value):
    source = {**map_files[1], field: value}
    with pytest.raises(ValidationError):
        MapSource.model_validate(source)
