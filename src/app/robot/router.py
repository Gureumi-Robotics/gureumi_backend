from json import JSONDecodeError

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import ValidationError

from app.robot.schemas import JetsonHeartbeat, ModeResult
from app.robot.service import RobotConnection, RobotModeState, RobotSignalState

from app.robot_logging_config import robot_logger

router = APIRouter()


def apply_mode_result(mode: RobotModeState, data: dict) -> None:
    try:
        result = ModeResult.model_validate(data)
    except ValidationError:
        return

    if result.result == "ok":
        mode.confirm(result.mode)
    else:
        mode.fail()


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
                data = await websocket.receive_json()
            except (JSONDecodeError, KeyError):
                continue

            if isinstance(data, dict) and data.get("type") == "mode_result":
                apply_mode_result(mode, data)
                continue

            try:
                signal = JetsonHeartbeat.model_validate(data)
            except ValidationError:
                continue

            state.record(signal)
    except WebSocketDisconnect:
        return
    finally:
        connection.unregister(websocket)
        robot_logger.info("Jetson 연결 종료", extra={"robot_id": robot_id})
        mode.reset()
