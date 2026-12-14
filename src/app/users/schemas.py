from datetime import datetime

from app.auth.schemas import UserResponse


class UserListItem(UserResponse):
    last_login_at: datetime | None


class UserDetail(UserListItem):
    created_at: datetime
    created_by: int | None
    created_by_name: str | None
