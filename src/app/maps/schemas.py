from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    FiniteFloat,
    model_validator,
)

# 지도 입력과 응답 정의
MAP_ID_PATTERN = r"^[a-zA-Z0-9_-]{1,64}$"


class MapSource(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    image: str = Field(min_length=1)
    mode: Literal["trinary", "scale", "raw"] = "trinary"
    resolution: float = Field(gt=0)
    origin: tuple[float, float, float]
    negate: Literal[0, 1]
    occupied_thresh: float = Field(ge=0, le=1)
    free_thresh: float = Field(ge=0, le=1)

    @model_validator(mode="after")
    def validate_thresholds(self):
        if self.free_thresh >= self.occupied_thresh:
            raise ValueError("free_thresh는 occupied_thresh보다 작아야 함")
        return self


class MapOrigin(BaseModel):
    x: float
    y: float
    yaw: float


class MapDisplay(BaseModel):
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    matrix: tuple[float, float, float, float, float, float]


# 지도 또는 지도 부가 데이터를 표시할 때 반환하는 경고다.
class MapWarning(BaseModel):
    # FE가 경고 종류를 구분하는 코드다. Literal에 나열한 값만 허용한다.
    code: Literal[
        "SVG_MISSING",
        "SVG_SOURCE_MISMATCH",
        "SVG_ROTATION_MISMATCH",
        "SVG_INVALID",
        "SVG_READ_FAILED",
        "DISPLAY_ROTATION_INVALID",
        "MAP_NODES_LOAD_FAILED",
    ]
    # 사용자에게 안내할 경고 문구다.
    message: str


class MapMetadata(BaseModel):
    map_id: str
    version: str
    image_url: str
    width: int
    height: int
    resolution: float
    origin: MapOrigin
    mode: Literal["trinary", "scale", "raw"]
    negate: Literal[0, 1]
    occupied_thresh: float
    free_thresh: float
    svg_url: str | None = None
    svg_version: str | None = None
    display: MapDisplay
    warnings: list[MapWarning] = Field(default_factory=list)


class MapPoint(BaseModel):
    model_config = ConfigDict(strict=True)

    x: FiniteFloat
    y: FiniteFloat


class MapNode(MapPoint):
    id: int
    name: str = Field(min_length=1)


class MapMetadataWithNodes(MapMetadata):
    nodes: list[MapNode]


class MapNodeSource(BaseModel):
    map_id: str = Field(pattern=MAP_ID_PATTERN)
    frame_id: Literal["map"]
    nodes: list[MapNode]

    @model_validator(mode="after")
    def validate_node_ids(self):
        if len({node.id for node in self.nodes}) != len(self.nodes):
            raise ValueError("노드 ID 중복")
        return self


class MapRoute(BaseModel):
    points: list[MapPoint] = Field(min_length=2)


class MapRoutes(BaseModel):
    type: Literal["planned_routes"] = "planned_routes"
    map_id: str
    map_version: str
    routes: list[MapRoute]


class MapRouteSource(BaseModel):
    map_id: str = Field(pattern=MAP_ID_PATTERN)
    frame_id: Literal["map"]
    routes: list[MapRoute]
