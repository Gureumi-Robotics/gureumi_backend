import hashlib
import logging
from dataclasses import dataclass
from pathlib import Path
from threading import Lock

from app.maps.schemas import MapWarning
from app.maps.svg import (
    SvgRotationMismatchError,
    SvgSourceMismatchError,
    SvgValidationError,
    validate_svg,
)

logger = logging.getLogger("uvicorn.error")


# SVG 파일 조회 및 검증 결과 캐시 관리
@dataclass(frozen=True)
class MapDrawing:
    svg: bytes
    version: str


@dataclass(frozen=True)
class DrawingResult:
    drawing: MapDrawing | None = None
    warning: MapWarning | None = None


# 지도 캐시 재사용 여부 판단
# 원본 버전, 원본 가로와 세로, 회전각 두 종류, SVG 파일 식별 번호, 두 변경 시각, 파일 용량
DrawingFingerprint = tuple[str, int, int, float, float, int, int, int, int]


class DrawingStore:
    def __init__(self):
        self._cache: dict[str, tuple[DrawingFingerprint, DrawingResult]] = {}
        self._locks: dict[str, Lock] = {}
        self._guard = Lock()

    def load(
        self,
        map_id: str,
        directory: Path,
        width: int,
        height: int,
        source_version: str,
        rotation_deg: float = 0.0,
        *,
        base_rotation_deg: float = 0.0,
    ) -> DrawingResult:
        with self._guard:
            lock = self._locks.setdefault(map_id, Lock())
        with lock:
            try:
                path = (directory / "map.svg").resolve()
            except (OSError, RuntimeError):
                self._cache.pop(map_id, None)
                return DrawingResult(
                    warning=MapWarning(
                        code="SVG_READ_FAILED",
                        message="SVG 도면을 읽지 못해 원본 지도를 표시합니다.",
                    )
                )
            if path.parent != directory:
                return DrawingResult(
                    warning=MapWarning(
                        code="SVG_INVALID",
                        message="SVG 도면이 올바르지 않아 원본 지도를 표시합니다.",
                    )
                )
            fingerprint: DrawingFingerprint | None = None
            try:
                stat = path.stat()
                fingerprint = (
                    source_version,
                    width,
                    height,
                    rotation_deg,
                    base_rotation_deg,
                    stat.st_ino,
                    stat.st_mtime_ns,
                    stat.st_ctime_ns,
                    stat.st_size,
                )
                cached = self._cache.get(map_id)
                if cached is not None and cached[0] == fingerprint:
                    return cached[1]
                with path.open("rb") as file:
                    content = file.read()
                svg = validate_svg(
                    content,
                    width,
                    height,
                    source_version,
                    rotation_deg,
                    base_rotation_deg=base_rotation_deg,
                )
                result = DrawingResult(
                    drawing=MapDrawing(svg, hashlib.sha256(svg).hexdigest())
                )
            except FileNotFoundError:
                self._cache.pop(map_id, None)
                return DrawingResult(
                    warning=MapWarning(
                        code="SVG_MISSING",
                        message="SVG 도면이 없어 원본 지도를 표시합니다.",
                    )
                )
            except OSError:
                self._cache.pop(map_id, None)
                logger.warning("map.svg_read_failed map_id=%s", map_id)
                return DrawingResult(
                    warning=MapWarning(
                        code="SVG_READ_FAILED",
                        message="SVG 도면을 읽지 못해 원본 지도를 표시합니다.",
                    )
                )
            except SvgSourceMismatchError as exc:
                logger.warning(
                    "map.svg_source_mismatch map_id=%s reason=%s", map_id, exc
                )
                result = DrawingResult(
                    warning=MapWarning(
                        code="SVG_SOURCE_MISMATCH",
                        message="SVG 도면과 지도 버전이 달라 원본 지도를 표시합니다.",
                    )
                )
            except SvgRotationMismatchError as exc:
                logger.warning(
                    "map.svg_rotation_mismatch map_id=%s reason=%s", map_id, exc
                )
                result = DrawingResult(
                    warning=MapWarning(
                        code="SVG_ROTATION_MISMATCH",
                        message="현재 회전각으로 SVG를 다시 생성해 주세요. 원본 지도를 표시합니다.",
                    )
                )
            except SvgValidationError as exc:
                logger.warning("map.svg_invalid map_id=%s reason=%s", map_id, exc)
                result = DrawingResult(
                    warning=MapWarning(
                        code="SVG_INVALID",
                        message="SVG 도면이 올바르지 않아 원본 지도를 표시합니다.",
                    )
                )
            except Exception:
                logger.exception("map.svg_validation_failed map_id=%s", map_id)
                result = DrawingResult(
                    warning=MapWarning(
                        code="SVG_INVALID",
                        message="SVG 도면이 올바르지 않아 원본 지도를 표시합니다.",
                    )
                )
            if fingerprint is not None:
                self._cache[map_id] = (fingerprint, result)
            else:
                self._cache.pop(map_id, None)
            return result
