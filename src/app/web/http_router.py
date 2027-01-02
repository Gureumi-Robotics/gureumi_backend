from fastapi import APIRouter, Depends, HTTPException, Request, status
from psycopg import AsyncConnection
from psycopg.rows import DictRow

from app.auth.dependencies import get_current_user
from app.auth.schemas import UserResponse
from app.database import get_db
from app.robot import service as robot_service
from app.robot.schemas import DeviceMessage, SettingsChangedCommand
from app.robot.service import RobotConnection, RobotTelemetryState, RobotUnavailableError
from app.users.service import has_robot_permission
from app.web.schemas import RobotSettings, RobotSettingsUpdate

# 웹 호기 설정 화면용. Jetson용 /robots/{robot_id}/settings와 분리
router = APIRouter(
    prefix="/robot-settings",
    tags=["robot-settings"],
    responses={
        401: {"description": "로그인하지 않았거나 세션 만료"},
        403: {"description": "호기 조회 권한 없음"},
    },
)


@router.get(
    "/{robot_id}",
    response_model=RobotSettings,
    responses={404: {"description": "없는 호기"}},
)
async def get_robot_settings(
    robot_id: int,
    request: Request,
    user: UserResponse = Depends(get_current_user),
    conn: AsyncConnection[DictRow] = Depends(get_db),
):
    # 권한을 먼저 확인해 권한 없는 사용자에게 호기 존재 여부를 노출하지 않음
    if not await has_robot_permission(conn, user.model_dump(), robot_id, "view"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "호기 조회 권한이 없습니다.")

    settings = await robot_service.find_robot_settings(conn, robot_id)
    if settings is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "호기를 찾을 수 없습니다.")

    can_edit = await has_robot_permission(conn, user.model_dump(), robot_id, "settings")
    return _with_status(request, settings, can_edit)


@router.patch(
    "/{robot_id}",
    response_model=RobotSettings,
    responses={
        403: {"description": "호기 설정 수정 권한 없음"},
        404: {"description": "없는 호기"},
        422: {"description": "없는 항목이거나 타입·범위를 벗어난 값"},
    },
)
async def update_robot_settings(
    robot_id: int,
    body: RobotSettingsUpdate,
    request: Request,
    user: UserResponse = Depends(get_current_user),
    conn: AsyncConnection[DictRow] = Depends(get_db),
):
    if not await has_robot_permission(conn, user.model_dump(), robot_id, "settings"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "호기 설정 수정 권한이 없습니다.")

    # null로 보낸 항목은 바꾸지 않음 (사용자 수정 API와 같은 규칙)
    values = body.model_dump(exclude_none=True)
    settings = await robot_service.update_robot_settings(conn, robot_id, values)
    if settings is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "호기를 찾을 수 없습니다.")

    connection: RobotConnection = request.app.state.robot_connection
    # 서버 전용 설정만 바뀌었거나 연결된 로봇이 다른 호기면 알리지 않음
    if values.keys() - robot_service.SERVER_ONLY_SETTINGS and connection.robot_id == robot_id:
        try:
            await connection.send_command(
                SettingsChangedCommand(settings_version=settings["settings_version"])
            )
        except RobotUnavailableError:
            # 저장은 유지. 로봇은 다음 실행 때 최신 값을 조회함
            pass

    return _with_status(request, settings, can_edit=True)


def _with_status(request: Request, settings: DictRow, can_edit: bool) -> dict:
    telemetry: RobotTelemetryState = request.app.state.robot_telemetry
    received = telemetry.latest(settings["robot_id"], "device")
    applied = (
        received.message.data.settings_version
        if received is not None and isinstance(received.message, DeviceMessage)
        else None
    )
    return {**settings, "applied_settings_version": applied, "can_edit": can_edit}
