import io
import re
from dataclasses import dataclass
from pathlib import Path

import yaml
from PIL import Image

from app.maps.schemas import MAP_ID_PATTERN, MapMetadata, MapOrigin, MapSource


class MapNotFoundError(Exception):
    pass


@dataclass(frozen=True)
class MapSnapshot:
    source: MapSource
    width: int
    height: int
    png: bytes

    def metadata(self, map_id: str, image_url: str) -> MapMetadata:
        return MapMetadata(
            map_id=map_id,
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
        )


class MapStore:
    def __init__(self, directory: Path):
        self.directory = directory.resolve()

    def load(self, map_id: str) -> MapSnapshot:
        if not re.fullmatch(MAP_ID_PATTERN, map_id):
            raise MapNotFoundError()

        directory = (self.directory / map_id).resolve()
        if directory.parent != self.directory:
            raise MapNotFoundError()

        try:
            yaml_bytes = (directory / "map.yaml").read_bytes()
        except FileNotFoundError as exc:
            raise MapNotFoundError() from exc

        source = MapSource.model_validate(yaml.safe_load(yaml_bytes))
        image_path = (directory / source.image).resolve()
        if not image_path.is_relative_to(directory):
            raise ValueError("지도 폴더 외부 이미지 경로")
        image_bytes = image_path.read_bytes()
        with Image.open(io.BytesIO(image_bytes)) as image:
            if image.format != "PPM" or image.mode != "L":
                raise ValueError("8비트 흑백 PGM만 지원")
            image.load()
            output = io.BytesIO()
            image.save(output, format="PNG")
            width, height = image.size
        return MapSnapshot(
            source=source, width=width, height=height, png=output.getvalue()
        )
