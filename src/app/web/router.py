import asyncio
import logging
from json import JSONDecodeError
from time import monotonic
from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, WebSocket, WebSocketDisconnect, status
from psycopg import AsyncConnection
from psycopg.rows import DictRow
from pydantic import ValidationError

from app.auth import service as auth_service
from app.auth.config import SESSION_COOKIE_NAME
from app.config import ROBOT_ID, SESSION_RECHECK_SECONDS, STATUS_SEND_INTERVAL_SECONDS
from app.database import get_db
from app.robot.schemas import ModeCommand, MotorCommand, SpeedCommand
from app.robot.service import (
    RobotConnection,
    RobotControlState,
    RobotModeState,
    RobotSignalState,
    RobotUnavailableError,
)
from app.users.service import has_robot_permission
from app.web.schemas import RobotConnectionStatus, WebMotorCommand

router = APIRouter()
logger = logging.getLogger("uvicorn.error")


async def start_mode_switch(
    mode: RobotModeState, connection: RobotConnection, command: ModeCommand
) -> None:
    if not mode.start_switch(command.mode):
        return

    try:
        await connection.send_command(command)
    except RobotUnavailableError:
        mode.fail()


async def can_view_robot(conn: AsyncConnection[DictRow], token: str | None) -> bool:
    user = await auth_service.check_session(conn, token) if token else None
    return user is not None and await has_robot_permission(conn, user, ROBOT_ID, "view")


@router.websocket("/ws/robot-status")
async def provide_robot_status(
    websocket: WebSocket,
    conn: AsyncConnection[DictRow] = Depends(get_db),
    token: Annotated[str | None, Cookie(alias=SESSION_COOKIE_NAME)] = None,
) -> None:
    state: RobotSignalState = websocket.app.state.robot_signal
    control: RobotControlState = websocket.app.state.robot_control
    mode: RobotModeState = websocket.app.state.robot_mode
    await websocket.accept()

    if not await can_view_robot(conn, token):
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    checked_at = monotonic()
    try:
        while True:
            if monotonic() - checked_at >= SESSION_RECHECK_SECONDS:
                if not await can_view_robot(conn, token):
                    await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
                    return
                checked_at = monotonic()

            message = RobotConnectionStatus(
                jetson_status=state.current_status(),
                control_holder=control.holder(),
                mode=mode.current(),
            )
            await websocket.send_json(message.model_dump())

            try:
                async with asyncio.timeout(STATUS_SEND_INTERVAL_SECONDS):
                    while True:
                        event = await websocket.receive()
                        if event["type"] == "websocket.disconnect":
                            return
            except TimeoutError:
                continue
    except (WebSocketDisconnect, OSError):
        return


@router.websocket("/ws/robot-command")
async def receive_motor_command(
    websocket: WebSocket,
    conn: AsyncConnection[DictRow] = Depends(get_db),
    token: Annotated[str | None, Cookie(alias=SESSION_COOKIE_NAME)] = None,
) -> None:
    connection: RobotConnection = websocket.app.state.robot_connection
    control: RobotControlState = websocket.app.state.robot_control
    mode: RobotModeState = websocket.app.state.robot_mode

    await websocket.accept()

    user = await auth_service.check_session(conn, token) if token else None
    if user is None or not await has_robot_permission(conn, user, ROBOT_ID, "control"):
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    user_id = user["username"]
    checked_at = monotonic()
    control.acquire(user_id)

    try:
        while True:
            try:
                data = await websocket.receive_json()
            except (JSONDecodeError, KeyError):
                continue

            if not isinstance(data, dict):
                continue

            try:
                match data.get("type"):
                    case "mode_command":
                        request = ModeCommand.model_validate(data)
                    case "speed_command":
                        request = SpeedCommand.model_validate(data)
                    case _:
                        request = WebMotorCommand.model_validate(data)
            except ValidationError:
                continue

            # 세션 만료와 함께 권한 회수·조회자 변경도 확인
            if monotonic() - checked_at >= SESSION_RECHECK_SECONDS:
                user = await auth_service.get_user_by_session(conn, token)
                if user is None or not await has_robot_permission(
                    conn, user, ROBOT_ID, "control"
                ):
                    await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
                    return
                checked_at = monotonic()

            if not control.acquire(user_id):
                continue

            if isinstance(request, ModeCommand):
                await start_mode_switch(mode, connection, request)
                continue

            if isinstance(request, SpeedCommand):
                try:
                    await connection.send_command(request)
                except RobotUnavailableError:
                    continue
                continue

            if request.command == "stop":
                logger.info("web.stop_requested")
                continue

            command = MotorCommand.model_validate(request.model_dump())
            try:
                await connection.send_command(command)
            except RobotUnavailableError:
                continue
    except (WebSocketDisconnect, OSError):
        return
    finally:
        control.release(user_id)
