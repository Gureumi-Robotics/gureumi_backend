from json import JSONDecodeError

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import ValidationError

from app.robot.schemas import DeviceMessage, JetsonHeartbeat
from app.robot.service import RobotConnection, RobotModeState, RobotSignalState
from app.robot_logging_config import robot_logger

router = APIRouter()


@router.websocket("/ws/robot")
async def receive_robot_signal(websocket: WebSocket, robot_id: int) -> None:
    state: RobotSignalState = websocket.app.state.robot_signal
    connection: RobotConnection = websocket.app.state.robot_connection
    mode: RobotModeState = websocket.app.state.robot_mode
    await websocket.accept()

    if not connection.register(websocket):
        await websocket.close()
        return

    try:
        robot_logger.info("Jetson 연결됨", extra={"robot_id": robot_id})
        while True:
            try:
                payload = await websocket.receive_json()
                if isinstance(payload, dict) and "type" in payload:
                    message = DeviceMessage.model_validate(payload)
                    if message.data.jetson_status == 0:
                        continue
                    signal = JetsonHeartbeat(jetson_status=1, mode=message.data.mode)
                else:
                    signal = JetsonHeartbeat.model_validate(payload)
            except (JSONDecodeError, KeyError, ValidationError):
                continue

            state.record(signal)
            mode.confirm(signal.mode)
    except WebSocketDisconnect:
        return
    finally:
        connection.unregister(websocket)
        robot_logger.info("Jetson 연결 종료", extra={"robot_id": robot_id})
        mode.reset()
