import logging
import math
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, StrictFloat

from app.maps.schemas import MapDisplay, MapWarning


logger = logging.getLogger("uvicorn.error")


# 같은 파일 상태의 경고는 한 번만 기록한다.
@lru_cache(maxsize=128)
def _log_display_warning(
    path: str,
    fingerprint: tuple[int, int, int, int] | None,
    reason: str,
) -> None:
    logger.warning(
        "map.display_rejected path=%s code=DISPLAY_ROTATION_INVALID reason=%s",
        path,
        reason,
    )


class MapDisplaySettings(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    # 이전 설정 파일의 필드를 허용한다. 원본 버전은 SVG를 검증할 때 확인한다.
    source_version: str | None = None
    base_rotation_deg: StrictFloat = 0.0
    # 기본 표시 방향에 더할 각도다. 시계 방향이 양수다.
    rotation_deg: StrictFloat
    # SVG 변환 설정은 표시 회전 검증에서 제외한다.
    svg: Any = None


@dataclass(frozen=True)
class DisplayResult:
    display: MapDisplay
    warning: MapWarning | None = None
    rotation_deg: float = 0.0
    base_rotation_deg: float = 0.0


def rotated_display(
    width: int, height: int, rotation_deg: float = 0, *, base_rotation_deg: float = 0.0
) -> MapDisplay:
    angle = rotation_deg + base_rotation_deg
    if width <= 0 or height <= 0 or not math.isfinite(angle):
        raise ValueError("표시 크기와 회전각이 올바르지 않습니다.")
    angle %= 360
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


def load_display(directory: Path, width: int, height: int) -> DisplayResult:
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
        return DisplayResult(
            rotated_display(
                width,
                height,
                settings.rotation_deg,
                base_rotation_deg=settings.base_rotation_deg,
            ),
            rotation_deg=settings.rotation_deg,
            base_rotation_deg=settings.base_rotation_deg,
        )
    except FileNotFoundError:
        return DisplayResult(default)
    except (OSError, RuntimeError, ValueError, yaml.YAMLError) as exc:
        _log_display_warning(str(path), fingerprint, str(exc))
        return DisplayResult(
            default,
            warning=MapWarning(
                code="DISPLAY_ROTATION_INVALID",
                message="지도 표시 설정을 읽지 못해 기본 방향으로 표시합니다.",
            ),
        )
