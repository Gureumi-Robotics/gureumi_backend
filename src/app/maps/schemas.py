from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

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
