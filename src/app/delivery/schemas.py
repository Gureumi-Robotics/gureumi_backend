from datetime import datetime
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

Priority = Literal["normal", "urgent"]
DeliveryStatus = Literal["waiting", "moving", "arrived", "completed", "canceled", "failed"]


class DeliveryCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    origin: str = Field(min_length=1)
    destination: str = Field(min_length=1)
    waypoints: list[str] = []
    item: str | None = None
    memo: str | None = None
    priority: Priority = "normal"

    @model_validator(mode="after")
    def check_places_differ(self) -> Self:
        if self.origin == self.destination:
            raise ValueError("출발지와 도착지가 같습니다.")

        return self


class DeliveryResponse(BaseModel):
    id: int
    origin: str
    destination: str
    waypoints: list[str]
    item: str | None
    memo: str | None
    priority: Priority
    status: DeliveryStatus
    robot_id: int | None
    requested_by: int
    created_at: datetime
    assigned_at: datetime | None


class RobotAvailability(BaseModel):
    robot_id: int
    assignable: bool
    reason: str | None
    warning: str | None
