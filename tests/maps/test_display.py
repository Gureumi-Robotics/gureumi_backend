import math

import pytest

from app.maps.display import MapDisplaySettings, rotated_display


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


def test_rotation_settings_accept_integer_and_float_angles():
    for value in (0, 17, 1.5):
        settings = MapDisplaySettings(source_version="a" * 64, rotation_deg=value)
        assert settings.rotation_deg == value
