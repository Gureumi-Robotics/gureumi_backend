from typing import Annotated

from psycopg import AsyncConnection
from psycopg.rows import DictRow

from app.config import settings as app_settings
from app.database import get_db
from app.robot import service
from app.robot_logging_config import robot_logger
from fastapi import APIRouter, Depends, Header, HTTPException

router = APIRouter(prefix="/robots")


# Jetson 시작 시 호출. 로그인 대신 호기 키로 확인
@router.get(
    "/{robot_id}/settings",
    responses={
        401: {"description": "키 없음 또는 틀림"},
        403: {"description": "다른 호기의 키"},
        404: {"description": "없는 호기"},
    },
)
async def get_robot_settings(
    robot_id: int,
    conn: AsyncConnection[DictRow] = Depends(get_db),
    authorization: Annotated[str | None, Header()] = None,
):
    if app_settings.ROBOT_AUTH_REQUIRED:
        key_robot_id = await service.find_robot_by_key(conn, authorization)
        if key_robot_id is None:
            raise HTTPException(status_code=401, detail="호기 키가 없거나 틀립니다.")
        if key_robot_id != robot_id:
            raise HTTPException(status_code=403, detail="다른 호기의 키입니다.")

    settings = await service.find_robot_settings(conn, robot_id)
    # Jetson 응답에는 robot_id와 서버 전용 설정을 뺌
    if settings is not None:
        for key in ("robot_id", *service.SERVER_ONLY_SETTINGS):
            settings.pop(key)
    robot_logger.info("로봇 설정 조회 결과 %s", settings, extra={"robot_id": robot_id})
    if settings is None:
        raise HTTPException(status_code=404, detail="해당 호기 설정 없음")
    return settings
