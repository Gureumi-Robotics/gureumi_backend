from json import JSONDecodeError
from time import monotonic

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool
from pydantic import ValidationError
from yaml import YAMLError

from app.maps.service import MapNotFoundError, MapStore
from app.robot.schemas import (
    DeviceMessage,
    JetsonHeartbeat,
    PlannedRoutesMessage,
    jetson_telemetry,
)
from app.robot.service import (
    RobotConnection,
    RobotModeState,
    RobotSignalState,
    RobotTelemetryState,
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
async def receive_robot_signal(websocket: WebSocket, robot_id: int) -> None:
    state: RobotSignalState = websocket.app.state.robot_signal
    telemetry: RobotTelemetryState = websocket.app.state.robot_telemetry
    connection: RobotConnection = websocket.app.state.robot_connection
    mode: RobotModeState = websocket.app.state.robot_mode
    await websocket.accept()

    if not connection.register(websocket):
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
                if isinstance(payload, dict) and payload.get("type") == "planned_routes":
                    message = PlannedRoutesMessage.model_validate(payload)
                elif isinstance(payload, dict) and "type" in payload:
                    message = jetson_telemetry.validate_python(payload)
                else:
                    signal = JetsonHeartbeat.model_validate(payload)
            except (JSONDecodeError, KeyError, ValidationError) as error:
                now = monotonic()
                if now >= next_rejection_log_at:
                    _log_rejected_message(robot_id, payload, error)
                    next_rejection_log_at = now + REJECTION_LOG_INTERVAL_SECONDS
                continue

            if isinstance(message, PlannedRoutesMessage):
                try:
                    maps: MapStore = websocket.app.state.map_store
                    snapshot = await run_in_threadpool(maps.load, message.data.map_id)
                    if connection.is_current(websocket):
                        maps.record_routes(snapshot, message.data)
                except (MapNotFoundError, OSError, ValueError, YAMLError) as exc:
                    robot_logger.warning(
                        "예정 경로 수신 실패: %s",
                        type(exc).__name__,
                        extra={"robot_id": robot_id},
                    )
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
