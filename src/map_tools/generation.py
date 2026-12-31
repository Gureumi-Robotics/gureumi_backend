import io
import math
import xml.etree.ElementTree as ET

import cv2
import numpy as np
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field, StrictFloat, StrictInt

from app.maps.display import rotated_display
from app.maps.schemas import MapSource
from app.maps.svg import SVG_NAMESPACE, validate_svg
from map_tools.rectilinear import (
    orthogonal_path,
    outline_segments,
    attach_to_outline,
)


# 잡선 제거, 벽 직선 정리 및 SVG 생성
class SvgGenerationSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    min_component_area_m2: StrictFloat = Field(default=0.02, ge=0)
    min_feature_length_m: StrictFloat = Field(default=0.3, ge=0)
    simplify_tolerance_m: StrictFloat = Field(default=0.1, ge=0)
    unknown_pixel_value: StrictInt | None = Field(default=205, ge=0, le=255)


def _remove_small_components(mask: np.ndarray, minimum: int) -> np.ndarray:
    if minimum <= 1:
        return mask.copy()
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    keep = np.zeros(count, dtype=np.uint8)
    keep[1:] = stats[1:, cv2.CC_STAT_AREA] >= minimum
    return keep[labels]


def _thin_walls(mask: np.ndarray) -> np.ndarray:
    image = np.pad(mask.astype(bool), 1)
    changed = True
    while changed:
        changed = False
        for phase in (0, 1):
            center = image[1:-1, 1:-1]
            neighbors = [
                image[:-2, 1:-1],
                image[:-2, 2:],
                image[1:-1, 2:],
                image[2:, 2:],
                image[2:, 1:-1],
                image[2:, :-2],
                image[1:-1, :-2],
                image[:-2, :-2],
            ]
            count = sum(item.astype(np.uint8) for item in neighbors)
            transitions = sum(
                (~neighbors[index] & neighbors[(index + 1) % 8]).astype(np.uint8)
                for index in range(8)
            )
            north, east, south, west = [neighbors[index] for index in (0, 2, 4, 6)]
            if phase == 0:
                protected = (north & east & south) | (east & south & west)
            else:
                protected = (north & east & west) | (north & south & west)
            remove = (
                center & (count >= 2) & (count <= 6) & (transitions == 1) & ~protected
            )
            if remove.any():
                center[remove] = False
                changed = True
    return image[1:-1, 1:-1]


def _wall_lines(
    mask: np.ndarray, min_branch_pixels: float
) -> list[tuple[np.ndarray, bool]]:
    pixels = {(int(x), int(y)) for y, x in np.argwhere(_thin_walls(mask))}
    graph = {}
    for x, y in pixels:
        neighbors = []
        for dx, dy in (
            (-1, -1),
            (0, -1),
            (1, -1),
            (-1, 0),
            (1, 0),
            (-1, 1),
            (0, 1),
            (1, 1),
        ):
            other = (x + dx, y + dy)
            if other not in pixels:
                continue
            if dx and dy and ((x + dx, y) in pixels or (x, y + dy) in pixels):
                continue
            neighbors.append(other)
        graph[(x, y)] = sorted(neighbors)
    visited = set()
    lines = []
    starts = sorted(graph, key=lambda point: (len(graph[point]) == 2, point))
    for start in starts:
        if not graph[start]:
            lines.append((np.asarray([start], dtype=np.float32) + 0.5, False))
        for neighbor in graph[start]:
            edge = tuple(sorted((start, neighbor)))
            if edge in visited:
                continue
            points = [start]
            previous, current = start, neighbor
            while True:
                visited.add(tuple(sorted((previous, current))))
                points.append(current)
                if current == start or len(graph[current]) != 2:
                    break
                following = next(point for point in graph[current] if point != previous)
                if tuple(sorted((current, following))) in visited:
                    break
                previous, current = current, following
            closed = points[-1] == start
            length = sum(math.dist(a, b) for a, b in zip(points, points[1:]))
            is_branch = (len(graph[start]) == 1 and len(graph[points[-1]]) > 2) or (
                len(graph[start]) > 2 and len(graph[points[-1]]) == 1
            )
            if is_branch and length < min_branch_pixels:
                continue
            if closed:
                points.pop()
            if len(points) >= 2:
                lines.append((np.asarray(points, dtype=np.float32) + 0.5, closed))
    return lines


def _compact_outlines(walls, labels, represented):
    contours, _ = cv2.findContours(walls, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    outlines = {}
    for contour in contours:
        x, y = contour[0, 0]
        label = labels[y, x]
        if label in represented:
            continue
        previous = outlines.get(label)
        if previous is None or cv2.contourArea(contour) > cv2.contourArea(previous):
            outlines[label] = contour
    return [
        contour.reshape(-1, 2).astype(np.float32) + 0.5 for contour in outlines.values()
    ]


def _path(points: np.ndarray, closed: bool) -> str:
    return (
        "M" + "L".join(f"{x:.6f} {y:.6f}" for x, y in points) + ("Z" if closed else "")
    )


def generate_svg(
    png: bytes,
    source: MapSource,
    source_version: str,
    rotation_deg: float,
    settings: SvgGenerationSettings,
    *,
    base_rotation_deg: float = 0.0,
) -> bytes:
    if source.mode == "raw":
        raise ValueError("raw 지도는 자동 SVG 생성을 지원하지 않습니다.")
    with Image.open(io.BytesIO(png)) as image:
        if image.mode != "L":
            raise ValueError("흑백 지도 이미지만 지원합니다.")
        pixels = np.asarray(image, dtype=np.float64)
        width, height = image.size
    probability = pixels / 255 if source.negate else (255 - pixels) / 255
    occupied = (probability > source.occupied_thresh).astype(np.uint8)
    free = (probability < source.free_thresh).astype(np.uint8)
    if settings.unknown_pixel_value is not None:
        known = pixels != settings.unknown_pixel_value
        occupied &= known.astype(np.uint8)
        free &= known.astype(np.uint8)
    minimum = math.ceil(settings.min_component_area_m2 / source.resolution**2)
    walls = _remove_small_components(occupied, minimum)
    adjacent_free = cv2.dilate(free, np.ones((3, 3), dtype=np.uint8))
    free |= occupied & (1 - walls) & adjacent_free
    free = _remove_small_components(free, minimum)
    if not free.any():
        raise ValueError("표시할 유효한 지도 영역이 없습니다.")
    display = rotated_display(width, height, rotation_deg, base_rotation_deg=base_rotation_deg)
    a, b, c, d, _, _ = display.matrix
    linear = np.array([[a, c], [b, d]], dtype=np.float32)
    tolerance = settings.simplify_tolerance_m / source.resolution
    feature = settings.min_feature_length_m / source.resolution
    known = walls | free
    kernel = max(1, 2 * math.ceil(tolerance / 2) + 1)
    known = cv2.morphologyEx(
        known, cv2.MORPH_CLOSE, np.ones((kernel, kernel), dtype=np.uint8)
    )
    _, labels = cv2.connectedComponents(known, connectivity=8)
    free_counts = np.bincount(labels[free > 0])
    contours, _ = cv2.findContours(known, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    wall_points = np.argwhere(walls > 0)[:, ::-1].astype(np.float32) + 0.5
    wall_points = wall_points @ linear.T
    _, wall_labels = cv2.connectedComponents(walls, connectivity=8)
    represented = set()
    polygons = []
    strokes = []
    for contour in contours:
        x, y = contour[0, 0]
        label = labels[y, x]
        if label >= len(free_counts) or free_counts[label] < max(minimum, 1):
            continue
        # 면적이 없는 가느다란 영역은 제외하고 다른 지도 외곽은 계속 생성한다.
        if cv2.contourArea(contour) == 0:
            continue
        for px, py in contour.reshape(-1, 2):
            if wall_labels[py, px]:
                represented.add(wall_labels[py, px])
        points = (contour.reshape(-1, 2).astype(np.float32) + 0.5) @ linear.T
        polygon, runs = orthogonal_path(points, tolerance, feature, True)
        polygons.append(polygon)
        strokes.extend(outline_segments(polygon, runs, wall_points, tolerance))
    if not polygons:
        raise ValueError("정리할 지도 외곽이 없습니다.")
    lines = _wall_lines(walls, feature)
    junctions = {}
    for points, closed in lines:
        if len(points) > 1 and not closed:
            for point in (points[0], points[-1]):
                key = tuple(point)
                junctions[key] = junctions.get(key, 0) + 1
    for points, closed in lines:
        if len(points) == 1:
            continue
        if cv2.arcLength(points, closed) < feature:
            continue
        aligned = points @ linear.T
        inside = max(
            cv2.pointPolygonTest(polygon.astype(np.float32), (float(x), float(y)), True)
            for polygon in polygons
            for x, y in aligned
        )
        if inside <= max(1, feature):
            continue
        line, _ = orthogonal_path(aligned, tolerance, 0 if closed else feature, closed)
        label = wall_labels[int(points[0, 1] - 0.5), int(points[0, 0] - 0.5)]
        represented.add(label)
        if closed:
            strokes.append(np.vstack((line, line[0])))
            continue
        line = attach_to_outline(
            line,
            polygons,
            junctions.get(tuple(points[0]), 0) > 1,
            junctions.get(tuple(points[-1]), 0) > 1,
            feature,
        )
        strokes.append(line)
    obstacles = []
    for outline in _compact_outlines(walls, wall_labels, represented):
        aligned = outline @ linear.T
        center = aligned.mean(axis=0)
        if not any(
            cv2.pointPolygonTest(
                polygon.astype(np.float32), tuple(map(float, center)), False
            )
            >= 0
            for polygon in polygons
        ):
            continue
        low, high = aligned.min(axis=0), aligned.max(axis=0)
        for axis in (0, 1):
            if high[axis] - low[axis] < 1:
                low[axis], high[axis] = center[axis] - 0.5, center[axis] + 0.5
        obstacles.append(np.array([low, [high[0], low[1]], high, [low[0], high[1]]]))
    # 회전 작업 좌표를 원본 격자로 되돌린다. 도형 좌표 대신 표시 범위를 넓힌다.
    shapes = [points @ linear for points in polygons + strokes + obstacles]
    vertices = np.concatenate(shapes)
    low, high = vertices.min(axis=0), vertices.max(axis=0)
    left = min(0, math.floor(low[0] - 0.5))
    top = min(0, math.floor(low[1] - 0.5))
    right = max(width, math.ceil(high[0] + 0.5))
    bottom = max(height, math.ceil(high[1] + 0.5))
    floor = shapes[: len(polygons)]
    line_shapes = shapes[len(polygons) : len(polygons) + len(strokes)]
    obstacle_shapes = shapes[len(polygons) + len(strokes) :]
    root = ET.Element(
        f"{{{SVG_NAMESPACE}}}svg",
        {
            "width": str(width),
            "height": str(height),
            "viewBox": f"{left} {top} {right - left} {bottom - top}",
            "preserveAspectRatio": "none",
            "data-source-version": source_version,
            "data-base-rotation-deg": str(base_rotation_deg),
            "data-rotation-deg": str(rotation_deg),
            "data-coordinate-space": "schematic-source-grid",
            "data-style": "rectilinear",
        },
    )
    ET.SubElement(root, f"{{{SVG_NAMESPACE}}}title").text = "수평 정리 지도"
    ET.SubElement(
        root, f"{{{SVG_NAMESPACE}}}desc"
    ).text = "외곽과 주요 내부 벽을 수평·수직으로 정리한 도면. 노드와 경로는 원본 픽셀 좌표계에 맞춰 표시한다."
    ET.SubElement(
        root,
        f"{{{SVG_NAMESPACE}}}path",
        {
            "d": " ".join(_path(polygon, True) for polygon in floor),
            "data-role": "floor",
            "fill": "#ffffff",
            "fill-rule": "evenodd",
        },
    )
    for obstacle in obstacle_shapes:
        ET.SubElement(
            root,
            f"{{{SVG_NAMESPACE}}}path",
            {
                "d": _path(obstacle, True),
                "data-role": "obstacle",
                "fill": "#5f6368",
                "stroke": "#5f6368",
                "stroke-width": "0.5",
            },
        )
    ET.SubElement(
        root,
        f"{{{SVG_NAMESPACE}}}path",
        {
            "d": " ".join(_path(line, False) for line in line_shapes)
            if line_shapes
            else "M0 0",
            "data-role": "wall",
            "fill": "none",
            "stroke": "#5f6368",
            "stroke-width": "0.5",
            "stroke-linecap": "butt",
            "stroke-linejoin": "miter",
        },
    )
    return validate_svg(
        ET.tostring(root, encoding="utf-8"),
        width,
        height,
        source_version,
        rotation_deg,
        base_rotation_deg=base_rotation_deg,
    )
