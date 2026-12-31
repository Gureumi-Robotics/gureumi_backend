import io
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image

from app.maps.display import rotated_display
from app.maps.schemas import MapPoint, MapSource
from app.maps.service import MapStore
from map_tools.generation import SvgGenerationSettings, generate_svg

NS = {"s": "http://www.w3.org/2000/svg"}


def room_image():
    image = np.full((40, 40), 205, dtype=np.uint8)
    image[5:35, 5:35] = 255
    image[5:7, 5:35] = 0
    image[33:35, 5:35] = 0
    image[5:35, 5:7] = 0
    image[5:35, 33:35] = 0
    image[5:7, 17:24] = 255
    image[20:22, 12:30] = 0
    image[28, 12] = 0
    return image


def png_bytes(pixels):
    output = io.BytesIO()
    Image.fromarray(pixels).save(output, format="PNG")
    return output.getvalue()


def source(negate=0):
    return MapSource(
        image="room.pgm",
        resolution=0.05,
        origin=(0, 0, 0),
        negate=negate,
        occupied_thresh=0.65,
        free_thresh=0.25,
    )


def render_strokes(svg):
    root = ET.fromstring(svg)
    image = np.zeros((400, 400), dtype=np.uint8)
    path = root.find("s:path[@stroke]", NS)
    for part in path.get("d").split("M")[1:]:
        points = np.asarray(
            [float(value) for value in re.findall(r"-?\d+(?:\.\d+)?", part)]
        ).reshape(-1, 2)
        cv2.polylines(
            image, [np.round(points * 10).astype(np.int32)], part.endswith("Z"), 255, 5
        )
    return image


@pytest.mark.parametrize("negate", [0, 1])
def test_generation_keeps_walls_doorway_and_unknown_region_and_removes_speck(negate):
    pixels = room_image()
    if negate:
        pixels = np.where(pixels == 205, 205, 255 - pixels).astype(np.uint8)
    svg = generate_svg(
        png_bytes(pixels),
        source(negate),
        "a" * 64,
        0.0,
        SvgGenerationSettings(),
    )
    root = ET.fromstring(svg)
    assert root.get("viewBox") == "0 0 40 40"
    assert root.get("data-source-version") == "a" * 64
    assert root.get("data-coordinate-space") == "schematic-source-grid"
    assert root.find("s:rect", NS) is None
    assert root.find("s:path[@fill='#ffffff']", NS) is not None
    assert root.find("s:path[@fill='#ffffff']", NS).get("data-role") == "floor"
    assert root.find("s:path[@fill='none']", NS).get("data-role") == "wall"
    walls = render_strokes(svg)
    assert walls[195:225, 150:280].any()
    assert walls[45:75, 80:140].any()
    assert not walls[45:75, 190:220].any()
    assert not walls[270:295, 110:140].any()
    assert not walls[:30].any()


def test_rectilinear_walls_are_aligned_after_display_matrix_is_applied_once():
    display = rotated_display(40, 40, 17)
    svg = generate_svg(
        png_bytes(room_image()), source(), "a" * 64, 17.0, SvgGenerationSettings()
    )
    root = ET.fromstring(svg)
    assert root.get("width") == "40"
    assert root.get("height") == "40"
    assert root.get("data-style") == "rectilinear"
    assert root.get("data-rotation-deg") == "17.0"
    assert not any("transform" in element.attrib for element in root.iter())
    a, b, c, d, _, _ = display.matrix
    linear = np.asarray([[a, c], [b, d]])
    for part in root.find("s:path[@fill='none']", NS).get("d").split("M")[1:]:
        points = np.asarray(
            [float(value) for value in re.findall(r"-?\d+(?:\.\d+)?", part)]
        ).reshape(-1, 2)
        assert (points >= 0).all() and (points <= 40).all()
        differences = np.diff(points @ linear.T, axis=0)
        assert all(abs(dx) < 1e-4 or abs(dy) < 1e-4 for dx, dy in differences)


def test_room_svg_extends_its_viewbox_without_moving_route_coordinates():
    store = MapStore(Path(__file__).resolve().parents[2] / "maps")
    snapshot = store.load("room")
    drawing = store.load_drawing("room", snapshot).drawing
    assert drawing is not None
    root = ET.fromstring(drawing.svg)
    left, top, width, height = map(float, root.attrib["viewBox"].split())
    floor = root.find("s:path[@data-role='floor']", NS)
    assert floor is not None
    outline = np.array(
        [float(value) for value in re.findall(r"-?\d+(?:\.\d+)?", floor.attrib["d"])],
        dtype=np.float32,
    ).reshape(-1, 2)
    assert left < min(outline[:, 0]) < 0
    assert top < min(outline[:, 1])
    assert left + width > max(outline[:, 0])
    assert top + height > max(outline[:, 1])

    # room 지도의 가지 경로가 시작하는 지점
    point = snapshot.pixel_transform()(MapPoint(x=-0.049, y=-0.939))
    assert cv2.pointPolygonTest(outline, (point.x, point.y), True) > 0


def test_retained_compact_obstacle_has_visible_outline():
    pixels = room_image()
    pixels[28:31, 12:15] = 0
    svg = generate_svg(
        png_bytes(pixels),
        source(),
        "a" * 64,
        0.0,
        SvgGenerationSettings(),
    )
    root = ET.fromstring(svg)
    obstacles = root.findall("s:path[@fill='#5f6368']", NS)
    assert obstacles
    assert all(path.get("data-role") == "obstacle" for path in obstacles)
    contours = [
        np.asarray(
            [float(value) for value in re.findall(r"-?\d+(?:\.\d+)?", item.get("d"))],
            dtype=np.float32,
        ).reshape(-1, 2)
        for item in obstacles
    ]
    assert any(
        cv2.pointPolygonTest(contour, (13.5, 29.5), False) >= 0 for contour in contours
    )


def test_no_free_area_is_not_fabricated_as_svg():
    pixels = np.full((40, 40), 205, dtype=np.uint8)
    with pytest.raises(ValueError, match="유효한 지도 영역"):
        generate_svg(
            png_bytes(pixels),
            source(),
            "a" * 64,
            0.0,
            SvgGenerationSettings(),
        )


def test_slanted_outline_is_straightened_and_three_internal_walls_remain():
    pixels = np.full((80, 80), 205, dtype=np.uint8)
    outline = np.asarray([[8, 5], [68, 8], [70, 70], [10, 74]], dtype=np.int32)
    cv2.fillPoly(pixels, [outline], 255)
    cv2.polylines(pixels, [outline], True, 0, 2)
    for y in (25, 40, 55):
        cv2.line(pixels, (8, y), (28, y), 0, 2)
    svg = generate_svg(
        png_bytes(pixels),
        source(),
        "a" * 64,
        0.0,
        SvgGenerationSettings(),
    )
    root = ET.fromstring(svg)
    floor = root.find("s:path[@fill='#ffffff']", NS)
    vertices = np.asarray(
        [float(value) for value in re.findall(r"-?\d+(?:\.\d+)?", floor.get("d"))]
    ).reshape(-1, 2)
    for dx, dy in np.roll(vertices, -1, axis=0) - vertices:
        assert abs(dx) < 1e-4 or abs(dy) < 1e-4
    walls = []
    for part in root.find("s:path[@fill='none']", NS).get("d").split("M")[1:]:
        points = np.asarray(
            [float(value) for value in re.findall(r"-?\d+(?:\.\d+)?", part)]
        ).reshape(-1, 2)
        if (
            len(points) == 2
            and abs(points[0, 1] - points[1, 1]) < 1e-4
            and abs(points[0, 0] - points[1, 0]) > 10
        ):
            walls.append(points)
    for y in (25, 40, 55):
        candidates = [points for points in walls if abs(points[0, 1] - y) <= 2]
        assert candidates
        assert any(
            abs(points[:, 0].min() - vertices[:, 0].min()) <= 1 for points in candidates
        )


def test_isolated_one_pixel_floor_strip_does_not_block_main_floor():
    pixels = np.full((60, 60), 205, dtype=np.uint8)
    pixels[:40, :40] = room_image()
    args = (source(), "a" * 64, 0.0, SvgGenerationSettings())
    baseline = generate_svg(png_bytes(pixels), *args)
    pixels[10:30, 50] = 255
    assert generate_svg(png_bytes(pixels), *args) == baseline
