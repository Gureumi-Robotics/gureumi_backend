from datetime import datetime

from app.auth.schemas import UserResponse


class UserListItem(UserResponse):
    last_login_at: datetime | None
