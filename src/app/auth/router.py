from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, HTTPException, Response, status
from fastapi.responses import JSONResponse
from psycopg import AsyncConnection
from psycopg.rows import DictRow

from app.auth import service
from app.auth.config import LOGIN_MAX_FAILURES, SESSION_COOKIE_NAME
from app.auth.dependencies import get_current_user
from app.auth.schemas import LoginFailure, LoginRequest, PasswordChange, UserResponse
from app.config import settings
from app.database import get_db

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
    "/login",
    response_model=UserResponse,
    responses={
        401: {"model": LoginFailure, "description": "아이디 또는 비밀번호 불일치"},
        403: {"description": "잠긴 계정"},
    },
)
async def login(
    body: LoginRequest,
    response: Response,
    conn: AsyncConnection[DictRow] = Depends(get_db),
):
    user, is_valid = await service.authenticate(conn, body.username, body.password)
    failure = LoginFailure(detail="아이디 또는 비밀번호가 맞지 않습니다.")
    if user is None:
        return JSONResponse(
            failure.model_dump(exclude_none=True), status.HTTP_401_UNAUTHORIZED
        )

    if user["locked_at"] is not None:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "계정이 잠겼습니다. 관리자에게 문의해 주세요."
        )

    if not is_valid:
        failure.failed_login_count = user["failed_login_count"]
        failure.max_failures = LOGIN_MAX_FAILURES
        return JSONResponse(failure.model_dump(), status.HTTP_401_UNAUTHORIZED)

    token = await service.create_session(conn, user["id"])
    await service.record_login(conn, user["id"])

    response.set_cookie(
        SESSION_COOKIE_NAME,
        token,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite="lax",
    )
    return user


@router.get(
    "/me",
    response_model=UserResponse,
    responses={401: {"description": "로그인하지 않았거나 세션 만료"}},
)
async def me(user: UserResponse = Depends(get_current_user)):
    return user


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    response: Response,
    conn: AsyncConnection[DictRow] = Depends(get_db),
    token: Annotated[str | None, Cookie(alias=SESSION_COOKIE_NAME)] = None,
):
    # get_current_user 미사용: 만료·로그아웃 상태에서도 401 없이 성공 처리
    if token:
        await service.delete_session(conn, token)

    response.delete_cookie(
        SESSION_COOKIE_NAME,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite="lax",
    )


@router.post(
    "/password",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        400: {"description": "현재 비밀번호 불일치 또는 현재 비밀번호와 같음"},
        401: {"description": "로그인하지 않았거나 세션 만료"},
    },
)
async def change_password(
    body: PasswordChange,
    user: UserResponse = Depends(get_current_user),
    conn: AsyncConnection[DictRow] = Depends(get_db),
):
    if body.new_password == body.current_password:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "현재 비밀번호와 다른 비밀번호를 입력해 주세요.",
        )

    # 틀리면 로그인 실패 횟수에 포함 (탈취한 세션으로 비밀번호 추측 방지)
    if not await service.change_password(
        conn, user.id, body.current_password, body.new_password
    ):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "현재 비밀번호가 맞지 않습니다."
        )
