from json import JSONDecodeError
from time import monotonic
from typing import Annotated

from fastapi import APIRouter, Depends, Header, WebSocket, WebSocketDisconnect, status
from psycopg import AsyncConnection
from psycopg.rows import DictRow
from pydantic import ValidationError

from app.config import settings
from app.database import get_db
from app.robot.schemas import DeviceMessage, JetsonHeartbeat, jetson_telemetry
from app.robot.service import (
    RobotConnection,
    RobotModeState,
    RobotSignalState,
    RobotTelemetryState,
    find_robot_by_key,
)
from app.robot_logging_config import robot_logger

router = APIRouter()
REJECTION_LOG_INTERVAL_SECONDS = 5.0


def _log_rejected_message(robot_id: int, payload: object, error: Exception) -> None:
    message_type = payload.get("type", "heartbeat") if isinstance(payload, dict) else None
    if isinstance(error, ValidationError):
        fields = [
            ".".join(map(str, item["loc"])) or "<root>"
            for item in error.errors(
                include_input=False, include_context=False, include_url=False
            )[:5]
        ]
    else:
        fields = ["<json>"]

    robot_logger.warning(
        "Jetson 메시지 거절 type=%r fields=%s",
        message_type[:64] if isinstance(message_type, str) else None,
        ", ".join(fields),
        extra={"robot_id": robot_id},
    )


@router.websocket("/ws/robot")
async def receive_robot_signal(
    websocket: WebSocket,
    robot_id: int,
    conn: AsyncConnection[DictRow] = Depends(get_db),
    authorization: Annotated[str | None, Header()] = None,
) -> None:
    state: RobotSignalState = websocket.app.state.robot_signal
    telemetry: RobotTelemetryState = websocket.app.state.robot_telemetry
    connection: RobotConnection = websocket.app.state.robot_connection
    mode: RobotModeState = websocket.app.state.robot_mode
    await websocket.accept()

    if settings.ROBOT_AUTH_REQUIRED and await find_robot_by_key(conn, authorization) != robot_id:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    if not connection.register(websocket, robot_id):
        await websocket.close()
        return

    received_types: set[str] = set()
    next_rejection_log_at = 0.0
    try:
        robot_logger.info("Jetson 연결됨", extra={"robot_id": robot_id})
        while True:
            payload = None
            message = None
            signal = None
            try:
                payload = await websocket.receive_json()
                if isinstance(payload, dict) and "type" in payload:
                    message = jetson_telemetry.validate_python(payload)
                else:
                    signal = JetsonHeartbeat.model_validate(payload)
            except (JSONDecodeError, KeyError, ValidationError) as error:
                now = monotonic()
                if now >= next_rejection_log_at:
                    _log_rejected_message(robot_id, payload, error)
                    next_rejection_log_at = now + REJECTION_LOG_INTERVAL_SECONDS
                continue

            if message is not None:
                telemetry.record(robot_id, message)
                if message.type not in received_types:
                    received_types.add(message.type)
                    robot_logger.info(
                        "Jetson 메시지 첫 수신 type=%s",
                        message.type,
                        extra={"robot_id": robot_id},
                    )
                if isinstance(message, DeviceMessage) and message.data.jetson_status == 1:
                    signal = JetsonHeartbeat(jetson_status=1, mode=message.data.mode)

            if signal is not None:
                state.record(signal)
                mode.confirm(signal.mode)
    except WebSocketDisconnect:
        return
    finally:
        connection.unregister(websocket)
        robot_logger.info("Jetson 연결 종료", extra={"robot_id": robot_id})
        mode.reset()
