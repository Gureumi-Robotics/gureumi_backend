from psycopg import AsyncConnection
from psycopg.rows import DictRow

from app.database import get_db
from app.robot import service
from app.robot_logging_config import robot_logger
from fastapi import APIRouter, Depends, HTTPException

router = APIRouter(prefix="/robots")


# Jetson 시작 시 호출. 로그인 없이 열어 둠
@router.get("/{robot_id}/settings")
async def get_robot_settings(robot_id: int, conn: AsyncConnection[DictRow] = Depends(get_db)):
    settings = await service.find_robot_settings(conn, robot_id)
    # Jetson 응답은 기존과 같게 유지. robot_id 제외
    if settings is not None:
        settings.pop("robot_id")
    robot_logger.info("로봇 설정 조회 결과 %s", settings, extra={"robot_id": robot_id})
    if settings is None:
        raise HTTPException(status_code=404, detail="해당 호기 설정 없음")
    return settings
