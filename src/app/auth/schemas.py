from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field

Role = Literal["admin", "operator", "viewer"]

PASSWORD_MAX_BYTES = 72


def _check_password_bytes(password: str) -> str:
    if len(password.encode()) > PASSWORD_MAX_BYTES:
        raise ValueError(f"비밀번호는 {PASSWORD_MAX_BYTES}바이트 이하여야 합니다.")
    return password


Password = Annotated[str, Field(min_length=1), AfterValidator(_check_password_bytes)]


class LoginRequest(BaseModel):
    username: str = Field(min_length=1)
    password: str = Field(min_length=1)


class LoginFailure(BaseModel):
    # 없는 아이디는 횟수 생략
    detail: str
    failed_login_count: int | None = None
    max_failures: int | None = None


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1)
    new_password: Password


class UserResponse(BaseModel):
    id: int
    username: str
    name: str
    role: Role
    must_change_password: bool
