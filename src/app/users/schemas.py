from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.auth.schemas import Password, Role, UserResponse


class UserListItem(UserResponse):
    last_login_at: datetime | None
    locked_at: datetime | None


class UserDetail(UserListItem):
    created_at: datetime
    created_by: int | None
    created_by_name: str | None
    locked_reason: Literal["login_failed", "admin"] | None


class UserCreate(BaseModel):
    username: str = Field(min_length=4, max_length=20, pattern=r"^[A-Za-z0-9_]+$")
    name: str = Field(min_length=1, max_length=30)
    role: Role
    password: Password


class UserUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=30)
    role: Role | None = None


class PasswordReset(BaseModel):
    password: Password


class RobotPermission(BaseModel):
    robot_id: int
    view: bool
    control: bool
    settings: bool

    @model_validator(mode="after")
    def _requires_view(self) -> "RobotPermission":
        if self.control and not self.view:
            raise ValueError("조작 권한은 조회 권한이 있어야 줄 수 있습니다.")
        if self.settings and not self.view:
            raise ValueError("설정 수정 권한은 조회 권한이 있어야 줄 수 있습니다.")
        return self
