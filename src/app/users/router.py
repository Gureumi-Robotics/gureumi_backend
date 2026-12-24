from fastapi import APIRouter, Depends, HTTPException, status
from psycopg import AsyncConnection
from psycopg.rows import DictRow

from app.auth.dependencies import require_admin
from app.auth.schemas import UserResponse
from app.database import get_db
from app.users import service
from app.users.schemas import (
    PasswordReset,
    RobotPermission,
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


@router.get(
    "/{user_id}/robot-permissions",
    response_model=list[RobotPermission],
    responses={404: {"description": "없는 사용자"}},
)
async def get_robot_permissions(
    user_id: int, conn: AsyncConnection[DictRow] = Depends(get_db)
):
    if await service.get_user_role(conn, user_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "사용자를 찾을 수 없습니다.")

    return await service.list_robot_permissions(conn, user_id)


@router.put(
    "/{user_id}/robot-permissions",
    response_model=list[RobotPermission],
    responses={
        404: {"description": "없는 사용자"},
        422: {
            "description": "없는 호기, 중복 호기, 조회 없는 조작·설정 수정, "
            "조회자에게 조작·설정 수정 권한"
        },
    },
)
async def update_robot_permissions(
    user_id: int,
    body: list[RobotPermission],
    conn: AsyncConnection[DictRow] = Depends(get_db),
):
    role = await service.get_user_role(conn, user_id)
    if role is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "사용자를 찾을 수 없습니다.")

    robot_ids = [permission.robot_id for permission in body]
    if len(set(robot_ids)) != len(robot_ids):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "같은 호기가 중복되었습니다."
        )
    if not await service.robots_exist(conn, robot_ids):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "없는 호기입니다.")
    if role == "viewer" and any(permission.control for permission in body):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "조회자에게는 조작 권한을 줄 수 없습니다.",
        )
    if role == "viewer" and any(permission.settings for permission in body):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "조회자에게는 설정 수정 권한을 줄 수 없습니다.",
        )

    await service.replace_robot_permissions(conn, user_id, body)
    return await service.list_robot_permissions(conn, user_id)
