import logging
import math
from unittest.mock import patch

import pytest
import yaml

from app.maps.display import MapDisplaySettings, rotated_display
from app.maps.service import MapStore


def save_settings(map_files, **values):
    version = MapStore(map_files[0]).load("room").version
    path = map_files[0] / "room/display.yaml"
    path.write_text(yaml.safe_dump({"source_version": version} | values))
    return path


def test_zero_rotation_and_quarter_turns_do_not_add_pixels():
    for angle, size, matrix in [
        (0, (95, 80), (0, 1, -1, 0, 95, 0)),
        (90, (80, 95), (-1, 0, 0, -1, 80, 95)),
        (-90, (80, 95), (1, 0, 0, 1, 0, 0)),
        (180, (95, 80), (0, -1, 1, 0, 0, 80)),
    ]:
        result = rotated_display(80, 95, angle)
        assert (result.width, result.height) == size
        assert result.matrix == matrix


def test_arbitrary_rotation_keeps_corners_in_bounds_and_preserves_distance():
    for angle in (-6.2, 17):
        display = rotated_display(80, 95, angle)
        a, b, c, d, e, f = display.matrix
        corners = [
            (a * x + c * y + e, b * x + d * y + f)
            for x, y in ((0, 0), (80, 0), (0, 95), (80, 95))
        ]
        assert min(x for x, _ in corners) == pytest.approx(0)
        assert min(y for _, y in corners) == pytest.approx(0)
        assert display.width == math.ceil(max(x for x, _ in corners))
        assert display.height == math.ceil(max(y for _, y in corners))
        assert math.dist(corners[0], corners[1]) == pytest.approx(80)
        assert math.dist(corners[0], corners[2]) == pytest.approx(95)


def test_settings_change_updates_display_without_changing_original(client, map_files):
    before = client.get("/maps/room").json()
    png = client.get(before["image_url"]).content
    path = save_settings(map_files, rotation_deg=17)
    with patch("app.maps.service.Image.open") as open_image:
        after = client.get("/maps/room").json()
        assert client.get(after["image_url"]).content == png
        open_image.assert_not_called()
    assert after["version"] == before["version"]
    assert after["display"] != before["display"]
    path.unlink()
    assert client.get("/maps/room").json()["display"] == before["display"]


@pytest.mark.parametrize(
    "case,code",
    [
        ("mismatch", "DISPLAY_ROTATION_SOURCE_MISMATCH"),
        ("invalid", "DISPLAY_ROTATION_INVALID"),
        ("outside", "DISPLAY_ROTATION_INVALID"),
    ],
)
def test_unusable_settings_keep_default_display_and_png(client, map_files, case, code):
    path = save_settings(map_files, rotation_deg=17)
    if case == "mismatch":
        path.write_text(
            yaml.safe_dump({"source_version": "0" * 64, "rotation_deg": 17})
        )
    elif case == "invalid":
        path.write_text("rotation_deg: .nan")
    else:
        target = path.parent.parent / "outside.yaml"
        path.rename(target)
        path.symlink_to(target)
    metadata = client.get("/maps/room").json()
    assert metadata["display"] == {
        "width": 2,
        "height": 3,
        "matrix": [0, 1, -1, 0, 2, 0],
    }
    assert code in [warning["code"] for warning in metadata["warnings"]]
    assert client.get(metadata["image_url"]).status_code == 200


@pytest.mark.parametrize("value", [True, False])
def test_boolean_rotation_is_rejected(client, map_files, value):
    save_settings(map_files, rotation_deg=value)
    metadata = client.get("/maps/room").json()
    assert metadata["display"]["matrix"] == [0, 1, -1, 0, 2, 0]
    assert "DISPLAY_ROTATION_INVALID" in [item["code"] for item in metadata["warnings"]]


def test_rotation_settings_accept_integer_and_float_angles():
    for value in (0, 17, 1.5):
        settings = MapDisplaySettings(source_version="a" * 64, rotation_deg=value)
        assert settings.rotation_deg == value


def test_invalid_rotation_reason_is_logged_once_per_file_change(
    client, map_files, caplog
):
    path = save_settings(map_files, rotation_deg=True)
    with caplog.at_level(logging.WARNING, logger="uvicorn.error"):
        assert client.get("/maps/room").status_code == 200
        assert client.get("/maps/room").status_code == 200
    records = [
        record for record in caplog.records if "map.display_rejected" in record.message
    ]
    assert len(records) == 1
    assert str(path) in records[0].message
    assert "DISPLAY_ROTATION_INVALID" in records[0].message
    assert "rotation_deg" in records[0].message
    path.write_text(path.read_text() + "\n")
    with caplog.at_level(logging.WARNING, logger="uvicorn.error"):
        assert client.get("/maps/room").status_code == 200
    assert (
        sum("map.display_rejected" in record.message for record in caplog.records) == 2
    )


@pytest.mark.parametrize("svg_settings", [{"max_error_m": 0.075}, "invalid"])
def test_svg_settings_do_not_disable_server_rotation(client, map_files, svg_settings):
    save_settings(map_files, rotation_deg=5, svg=svg_settings)
    metadata = client.get("/maps/room").json()
    assert metadata["display"] == rotated_display(3, 2, 5).model_dump(mode="json")
    assert "DISPLAY_ROTATION_INVALID" not in [
        warning["code"] for warning in metadata["warnings"]
    ]
