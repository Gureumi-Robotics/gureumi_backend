import asyncio
import hashlib
import io
import re
from dataclasses import dataclass
from math import cos, sin
from pathlib import Path
from threading import Lock
from typing import Callable

import yaml
from PIL import Image

from app.maps.display import DisplayResult, load_display
from app.maps.drawing import DrawingResult, DrawingStore
from app.maps.schemas import (
    MAP_ID_PATTERN,
    MapDisplay,
    MapMetadata,
    MapNode,
    MapNodeSource,
    MapOrigin,
    MapPoint,
    MapRoute,
    MapRoutes,
    MapRouteSource,
    MapSource,
)


# 원본 지도 조회 및 SVG, 표시 설정 연결
class MapNotFoundError(Exception):
    pass


@dataclass(frozen=True)
class MapSnapshot:
    source: MapSource
    width: int
    height: int
    png: bytes
    version: str
    fingerprint: tuple[bytes, tuple[int, int, int]]

    def metadata(self, map_id: str, image_url: str, display: MapDisplay) -> MapMetadata:
        return MapMetadata(
            map_id=map_id,
            version=self.version,
            image_url=image_url,
            width=self.width,
            height=self.height,
            resolution=self.source.resolution,
            origin=MapOrigin(
                x=self.source.origin[0],
                y=self.source.origin[1],
                yaw=self.source.origin[2],
            ),
            mode=self.source.mode,
            negate=self.source.negate,
            occupied_thresh=self.source.occupied_thresh,
            free_thresh=self.source.free_thresh,
            display=display,
        )

    def pixel_transform(self) -> Callable[[MapPoint], MapPoint]:
        origin_x, origin_y, yaw = self.source.origin
        c, s = cos(yaw), sin(yaw)
        resolution = self.source.resolution

        def to_pixel(point: MapPoint) -> MapPoint:
            dx, dy = point.x - origin_x, point.y - origin_y
            return MapPoint(
                x=(c * dx + s * dy) / resolution,
                y=self.height - (-s * dx + c * dy) / resolution,
            )

        return to_pixel


class MapStore:
    def __init__(self, directory: Path):
        self.directory = directory.resolve()
        self._cache: dict[str, MapSnapshot] = {}
        self._map_locks: dict[str, Lock] = {}
        self._locks_guard = Lock()
        self._drawings = DrawingStore()
        self._routes: MapRoutes | None = None
        self.routes_changed = asyncio.Event()

    def _map_directory(self, map_id: str) -> Path:
        if not re.fullmatch(MAP_ID_PATTERN, map_id):
            raise MapNotFoundError()
        directory = (self.directory / map_id).resolve()
        if directory.parent != self.directory:
            raise MapNotFoundError()
        return directory

    def load(self, map_id: str) -> MapSnapshot:
        # TODO: 로봇 수신 기능 연결 후 폴더 읽기를 수신 데이터 처리로 교체
        directory = self._map_directory(map_id)
        yaml_path = directory / "map.yaml"
        try:
            yaml_path.stat()
        except FileNotFoundError as exc:
            raise MapNotFoundError() from exc

        with self._locks_guard:
            map_lock = self._map_locks.setdefault(map_id, Lock())

        with map_lock:
            try:
                yaml_bytes = yaml_path.read_bytes()
            except FileNotFoundError as exc:
                raise MapNotFoundError() from exc
            source = MapSource.model_validate(yaml.safe_load(yaml_bytes))
            image_path = (directory / source.image).resolve()
            if not image_path.is_relative_to(directory):
                raise ValueError("지도 폴더 외부 이미지 경로")
            # TODO: 로봇 수신 기능 연결 후 파일 변경 감지를 수신 시 캐시 갱신으로 교체
            stat = image_path.stat()
            fingerprint = (
                yaml_bytes,
                (stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size),
            )
            cached = self._cache.get(map_id)
            if cached is not None and cached.fingerprint == fingerprint:
                return cached

            image_bytes = image_path.read_bytes()
            version = hashlib.sha256(yaml_bytes + b"\0" + image_bytes).hexdigest()
            with Image.open(io.BytesIO(image_bytes)) as image:
                if image.format != "PPM" or image.mode != "L":
                    raise ValueError("8비트 흑백 PGM만 지원")
                image.load()
                output = io.BytesIO()
                image.save(output, format="PNG")
                width, height = image.size

            snapshot = MapSnapshot(
                source=source,
                width=width,
                height=height,
                png=output.getvalue(),
                version=version,
                fingerprint=fingerprint,
            )
            self._cache[map_id] = snapshot
            return snapshot

    def load_drawing(
        self,
        map_id: str,
        snapshot: MapSnapshot,
        display: DisplayResult | None = None,
    ) -> DrawingResult:
        directory = self._map_directory(map_id)
        if display is None:
            display = self.load_display(map_id, snapshot)
        return self._drawings.load(
            map_id,
            directory,
            snapshot.width,
            snapshot.height,
            snapshot.version,
            display.rotation_deg,
            base_rotation_deg=display.base_rotation_deg,
        )

    def load_nodes(self, map_id: str, snapshot: MapSnapshot) -> list[MapNode]:
        directory = self._map_directory(map_id)
        path = (directory / "nodes.json").resolve()
        if not path.is_relative_to(directory):
            raise ValueError("지도 폴더 외부 오버레이 경로")
        try:
            raw = path.read_bytes()
        except FileNotFoundError:
            return []
        source = MapNodeSource.model_validate_json(raw)
        if source.map_id != map_id:
            raise ValueError("노드 파일의 지도 ID 불일치")
        to_pixel = snapshot.pixel_transform()
        return [
            node.model_copy(update=to_pixel(node).model_dump()) for node in source.nodes
        ]

    def record_routes(self, snapshot: MapSnapshot, source: MapRouteSource) -> None:
        to_pixel = snapshot.pixel_transform()
        self._set_routes(
            MapRoutes(
                map_id=source.map_id,
                map_version=snapshot.version,
                routes=[
                    MapRoute(points=[to_pixel(point) for point in route.points])
                    for route in source.routes
                ],
            )
        )

    def latest_routes(self, map_id: str) -> MapRoutes | None:
        routes = self._routes
        return routes if routes is not None and routes.map_id == map_id else None

    def clear_routes(self) -> None:
        self._set_routes(None)

    def _set_routes(self, routes: MapRoutes | None) -> None:
        self._routes = routes
        self.routes_changed.set()
        self.routes_changed = asyncio.Event()

    def load_display(self, map_id: str, snapshot: MapSnapshot) -> DisplayResult:
        directory = self._map_directory(map_id)
        return load_display(directory, snapshot.width, snapshot.height)
