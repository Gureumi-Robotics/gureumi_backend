from fastapi import APIRouter, Depends, HTTPException, status
from psycopg import AsyncConnection
from psycopg.rows import DictRow

from app.auth.dependencies import require_admin
from app.auth.schemas import UserResponse
from app.database import get_db
from app.users import service
from app.users.schemas import (
    PasswordReset,
    UserCreate,
    UserDetail,
    UserListItem,
    UserUpdate,
)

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


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=UserDetail,
    responses={409: {"description": "이미 있는 아이디"}},
)
async def create_user(
    body: UserCreate,
    admin: UserResponse = Depends(require_admin),
    conn: AsyncConnection[DictRow] = Depends(get_db),
):
    user_id = await service.create_user(conn, body, created_by=admin.id)
    if user_id is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "이미 있는 아이디입니다.")

    return await service.get_user(conn, user_id)


@router.patch(
    "/{user_id}",
    response_model=UserDetail,
    responses={
        400: {"description": "본인 역할 변경"},
        404: {"description": "없는 사용자"},
    },
)
async def update_user(
    user_id: int,
    body: UserUpdate,
    admin: UserResponse = Depends(require_admin),
    conn: AsyncConnection[DictRow] = Depends(get_db),
):
    if user_id == admin.id and body.role not in (None, admin.role):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "본인 역할은 변경할 수 없습니다."
        )

    if not await service.update_user(conn, user_id, body):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "사용자를 찾을 수 없습니다.")

    return await service.get_user(conn, user_id)


@router.post(
    "/{user_id}/lock",
    response_model=UserDetail,
    responses={
        400: {"description": "본인 계정 잠금"},
        404: {"description": "없는 사용자"},
    },
)
async def lock_user(
    user_id: int,
    admin: UserResponse = Depends(require_admin),
    conn: AsyncConnection[DictRow] = Depends(get_db),
):
    if user_id == admin.id:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "본인 계정은 잠글 수 없습니다."
        )

    if not await service.lock_user(conn, user_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "사용자를 찾을 수 없습니다.")

    return await service.get_user(conn, user_id)


@router.post(
    "/{user_id}/unlock",
    response_model=UserDetail,
    responses={404: {"description": "없는 사용자"}},
)
async def unlock_user(user_id: int, conn: AsyncConnection[DictRow] = Depends(get_db)):
    if not await service.unlock_user(conn, user_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "사용자를 찾을 수 없습니다.")

    return await service.get_user(conn, user_id)


@router.post(
    "/{user_id}/password-reset",
    response_model=UserDetail,
    responses={404: {"description": "없는 사용자"}},
)
async def reset_password(
    user_id: int,
    body: PasswordReset,
    conn: AsyncConnection[DictRow] = Depends(get_db),
):
    if not await service.reset_password(conn, user_id, body.password):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "사용자를 찾을 수 없습니다.")

    return await service.get_user(conn, user_id)
