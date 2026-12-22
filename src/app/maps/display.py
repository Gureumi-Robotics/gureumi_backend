import logging
import math
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, StrictFloat

from app.maps.schemas import MapDisplay, MapWarning


logger = logging.getLogger("uvicorn.error")


# 같은 파일 상태의 경고는 한 번만 기록한다.
@lru_cache(maxsize=128)
def _log_display_warning(
    path: str,
    source_version: str,
    fingerprint: tuple[int, int, int, int] | None,
    code: str,
    reason: str,
) -> None:
    logger.warning("map.display_rejected path=%s code=%s reason=%s", path, code, reason)


class MapDisplaySettings(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    source_version: str = Field(pattern=r"^[a-f0-9]{64}$")
    # 기존 90도 표시 방향에 더할 각도다. 시계 방향 양수이며 자동 추정하지 않는다.
    rotation_deg: StrictFloat
    # 생성 명령에서만 검증한다. 잘못된 생성 수치가 서버 회전을 막지 않게 한다.
    svg: Any = None


@dataclass(frozen=True)
class DisplayResult:
    display: MapDisplay
    warning: MapWarning | None = None
    settings: MapDisplaySettings | None = None


def rotated_display(width: int, height: int, rotation_deg: float = 0) -> MapDisplay:
    if width <= 0 or height <= 0 or not math.isfinite(rotation_deg):
        raise ValueError("표시 크기와 회전각이 올바르지 않습니다.")
    angle = (rotation_deg + 90) % 360
    quarter_turn = round(angle / 90)
    if math.isclose(angle, quarter_turn * 90, rel_tol=0, abs_tol=1e-10):
        cos, sin = ((1, 0), (0, 1), (-1, 0), (0, -1))[quarter_turn % 4]
    else:
        radians = math.radians(angle)
        cos, sin = math.cos(radians), math.sin(radians)
    points = [
        (cos * x - sin * y, sin * x + cos * y)
        for x, y in ((0, 0), (width, 0), (0, height), (width, height))
    ]
    min_x = min(x for x, _ in points)
    min_y = min(y for _, y in points)
    max_x = max(x for x, _ in points)
    max_y = max(y for _, y in points)
    return MapDisplay(
        width=math.ceil(max_x - min_x),
        height=math.ceil(max_y - min_y),
        matrix=(cos, sin, -sin, cos, -min_x, -min_y),
    )


def load_display(
    directory: Path, width: int, height: int, source_version: str
) -> DisplayResult:
    default = rotated_display(width, height)
    path = directory / "display.yaml"
    fingerprint = None
    try:
        path = (directory / "display.yaml").resolve()
        if path.parent != directory:
            raise ValueError("지도 폴더 외부 표시 설정 경로")
        stat = path.stat()
        fingerprint = (stat.st_ino, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size)
        settings = MapDisplaySettings.model_validate(yaml.safe_load(path.read_bytes()))
        if settings.source_version != source_version:
            _log_display_warning(
                str(path),
                source_version,
                fingerprint,
                "DISPLAY_ROTATION_SOURCE_MISMATCH",
                "원본 버전 불일치",
            )
            return DisplayResult(
                default,
                MapWarning(
                    code="DISPLAY_ROTATION_SOURCE_MISMATCH",
                    message="지도 표시 설정의 버전이 달라 기본 방향으로 표시합니다.",
                ),
            )
        return DisplayResult(
            rotated_display(width, height, settings.rotation_deg), settings=settings
        )
    except FileNotFoundError:
        return DisplayResult(default)
    except (OSError, RuntimeError, ValueError, yaml.YAMLError) as exc:
        _log_display_warning(
            str(path),
            source_version,
            fingerprint,
            "DISPLAY_ROTATION_INVALID",
            str(exc),
        )
        return DisplayResult(
            default,
            MapWarning(
                code="DISPLAY_ROTATION_INVALID",
                message="지도 표시 설정을 읽지 못해 기본 방향으로 표시합니다.",
            ),
        )
