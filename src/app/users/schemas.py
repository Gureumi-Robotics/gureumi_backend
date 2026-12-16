from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.auth.schemas import Password, Role, UserResponse


class UserListItem(UserResponse):
    last_login_at: datetime | None
    locked_at: datetime | None


class UserDetail(UserListItem):
    created_at: datetime
    created_by: int | None
    created_by_name: str | None
    locked_reason: Literal["login_failed", "admin"] | None
    must_change_password: bool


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
