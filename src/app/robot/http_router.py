from psycopg import AsyncConnection
from psycopg.rows import DictRow

from app.database import get_db
from app.robot import service
from fastapi import APIRouter, Depends, HTTPException

router = APIRouter(prefix="/robots")


@router.get("/{robot_id}/settings")
async def get_robot_settings(robot_id: int, conn: AsyncConnection[DictRow] = Depends(get_db)):
    settings = await service.find_robot_settings(conn, robot_id)
    if settings is None:
        raise HTTPException(status_code=404, detail="해당 호기 설정 없음")
    return settings
