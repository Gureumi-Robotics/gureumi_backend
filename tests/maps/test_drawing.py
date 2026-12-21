from unittest.mock import patch

from app.maps.drawing import DrawingStore
from app.maps.service import MapStore
from app.maps.svg import validate_svg

VERSION = "a" * 64


def write_drawing(directory):
    path = directory / "map.svg"
    path.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="3" height="2" '
        f'viewBox="0 0 3 2" data-source-version="{VERSION}">'
        '<path d="M0 0L3 2" stroke="black"/></svg>'
    )
    return path


def test_unchanged_drawing_reuses_validation(tmp_path):
    write_drawing(tmp_path)
    store = DrawingStore()
    with patch("app.maps.drawing.validate_svg", wraps=validate_svg) as validate:
        first = store.load("room", tmp_path, 3, 2, VERSION)
        second = store.load("room", tmp_path, 3, 2, VERSION)
    assert first.drawing is not None
    assert second is first
    assert validate.call_count == 1


def test_drawing_edit_refreshes_version_without_reconverting_png(map_files):
    store = MapStore(map_files[0])
    snapshot = store.load("room")
    directory = map_files[0] / "room"
    path = write_drawing(directory)
    path.write_text(path.read_text().replace(VERSION, snapshot.version))
    before = store.load_drawing("room", snapshot)
    path.write_text(path.read_text().replace("black", "gray"))
    with patch("app.maps.service.Image.open") as open_image:
        assert store.load("room") is snapshot
        after = store.load_drawing("room", snapshot)
        open_image.assert_not_called()
    assert before.drawing is not None
    assert after.drawing is not None
    assert before.drawing.version != after.drawing.version


def test_source_change_invalidates_cached_drawing(tmp_path):
    write_drawing(tmp_path)
    store = DrawingStore()
    assert store.load("room", tmp_path, 3, 2, VERSION).drawing is not None
    changed = store.load("room", tmp_path, 3, 2, "b" * 64)
    assert changed.drawing is None
    assert changed.warning.code == "SVG_SOURCE_MISMATCH"


def test_deleted_drawing_does_not_return_cached_bytes(tmp_path):
    path = write_drawing(tmp_path)
    store = DrawingStore()
    assert store.load("room", tmp_path, 3, 2, VERSION).drawing is not None
    path.unlink()
    result = store.load("room", tmp_path, 3, 2, VERSION)
    assert result.drawing is None
    assert result.warning.code == "SVG_MISSING"


def test_invalid_drawing_warning_is_cached_and_logged(tmp_path, caplog):
    path = write_drawing(tmp_path)
    path.write_text(path.read_text().replace('<path ', '<path onload="alert(1)" '))
    store = DrawingStore()
    first = store.load("room", tmp_path, 3, 2, VERSION)
    assert first.drawing is None
    assert first.warning.code == "SVG_INVALID"
    assert store.load("room", tmp_path, 3, 2, VERSION) is first
    assert sum("map.svg_invalid" in record.message for record in caplog.records) == 1
