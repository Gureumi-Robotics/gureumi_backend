from fastapi import APIRouter, Depends, HTTPException, status
from psycopg import AsyncConnection
from psycopg.rows import DictRow

from app.auth.dependencies import require_admin
from app.database import get_db
from app.users import service
from app.users.schemas import UserDetail, UserListItem

router = APIRouter(
    prefix="/users",
    tags=["users"],
    dependencies=[Depends(require_admin)],
    responses={
        401: {"description": "로그인하지 않았거나 세션 만료"},
        403: {"description": "관리자가 아님"},
    },
)


@router.get("", response_model=list[UserListItem])
async def list_users(conn: AsyncConnection[DictRow] = Depends(get_db)):
    return await service.list_users(conn)


@router.get(
    "/{user_id}",
    response_model=UserDetail,
    responses={404: {"description": "없는 사용자"}},
)
async def get_user(user_id: int, conn: AsyncConnection[DictRow] = Depends(get_db)):
    user = await service.get_user(conn, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "사용자를 찾을 수 없습니다.")

    return user
