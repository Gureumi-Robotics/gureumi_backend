import asyncio
import logging
import math
import time
from dataclasses import dataclass
from typing import Callable, Literal

from fastapi import WebSocket, WebSocketDisconnect
from psycopg import AsyncConnection, sql
from psycopg.rows import DictRow

from app.auth.service import hash_token
from app.robot.schemas import (
    ImuMessage,
    JetsonHeartbeat,
    JetsonTelemetry,
    LidarScanMessage,
    ModeCommand,
    MotorCommand,
    RobotMode,
    SensorTelemetry,
    SettingsChangedCommand,
    SpeedCommand,
)


logger = logging.getLogger("uvicorn.error")


@dataclass(frozen=True)
class ReceivedTelemetry:
    message: JetsonTelemetry
    received_at: float


class RobotTelemetryState:
    def __init__(self, clock: Callable[[], float] = time.time) -> None:
        self._clock = clock
        self._latest: dict[tuple[int, str, str | None], ReceivedTelemetry] = {}

    def record(self, robot_id: int, message: JetsonTelemetry) -> None:
        data = message.data
        device_id = data.device_id if isinstance(data, SensorTelemetry) else None
        key = (robot_id, message.type, device_id)
        previous = self._latest.get(key)
        if previous is not None:
            previous_message = previous.message
            if (
                isinstance(message, (LidarScanMessage, ImuMessage))
                and isinstance(previous_message, (LidarScanMessage, ImuMessage))
                and message.data.stamp == previous_message.data.stamp
            ):
                # 같은 스캔은 측정값과 수신 시각을 유지하고 현재 장치 상태만 갱신한다.
                if isinstance(message, LidarScanMessage) and isinstance(previous_message, LidarScanMessage):
                    scan = previous_message.data.model_copy(
                        update={
                            "lidar_connected": message.data.lidar_connected,
                            "lidar_status": message.data.lidar_status,
                        }
                    )
                    self._latest[key] = ReceivedTelemetry(
                        LidarScanMessage(type="lidar_scan", data=scan), previous.received_at
                    )
                return

        self._latest[key] = ReceivedTelemetry(message, self._clock())

    def latest(
        self, robot_id: int, message_type: str, device_id: str | None = None
    ) -> ReceivedTelemetry | None:
        return self._latest.get((robot_id, message_type, device_id))


class RobotSignalState:
    def __init__(
        self,
        timeout_seconds: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be a positive finite number")

        self.timeout_seconds = timeout_seconds
        self._clock = clock
        self._last_received_at: float | None = None

    def record(self, signal: JetsonHeartbeat) -> None:
        self._last_received_at = self._clock()
        logger.info("robot.heartbeat_received jetson_status=%s", signal.jetson_status)

    def current_status(self) -> Literal[0, 1]:
        if self._last_received_at is None:
            return 0

        elapsed = self._clock() - self._last_received_at

        return 1 if elapsed < self.timeout_seconds else 0


class RobotModeState:
    def __init__(
        self,
        switch_timeout_seconds: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if not math.isfinite(switch_timeout_seconds) or switch_timeout_seconds <= 0:
            raise ValueError("switch_timeout_seconds must be a positive finite number")

        self.switch_timeout_seconds = switch_timeout_seconds
        self._clock = clock
        self._mode = RobotMode.MANUAL
        self._target: RobotMode | None = None
        self._started_at: float | None = None

    def current(self) -> RobotMode:
        self._expire_switch()

        return RobotMode.SWITCHING if self._target is not None else self._mode

    def is_manual(self) -> bool:
        return self.current() is RobotMode.MANUAL

    def start_switch(self, target: RobotMode) -> bool:
        self._expire_switch()

        if target not in (RobotMode.MANUAL, RobotMode.AUTO):
            return False

        if self._target is not None or self._mode is target:
            return False

        self._target = target
        self._started_at = self._clock()
        logger.info("robot.mode_switch_started from=%s to=%s", self._mode, target)

        return True

    def confirm(self, mode: RobotMode) -> bool:
        self._expire_switch()

        if self._target is not mode:
            return False

        self._mode = mode
        self._clear_switch()
        logger.info("robot.mode_switch_confirmed mode=%s", mode)

        return True

    def fail(self) -> bool:
        self._expire_switch()

        if self._target is None:
            return False

        logger.info(
            "robot.mode_switch_failed target=%s mode=%s", self._target, self._mode
        )
        self._clear_switch()

        return True

    def reset(self) -> None:
        logger.info("robot.mode_reset mode=%s target=%s", self._mode, self._target)
        self._mode = RobotMode.MANUAL
        self._clear_switch()

    def _clear_switch(self) -> None:
        self._target = None
        self._started_at = None

    def _expire_switch(self) -> None:
        if self._started_at is None:
            return

        elapsed = self._clock() - self._started_at
        if elapsed < self.switch_timeout_seconds:
            return

        logger.info(
            "robot.mode_switch_timeout target=%s mode=%s", self._target, self._mode
        )
        self._clear_switch()


class RobotUnavailableError(Exception):
    pass


class RobotConnection:
    def __init__(self) -> None:
        self._socket: WebSocket | None = None
        self._robot_id: int | None = None
        self._send_lock = asyncio.Lock()

    @property
    def robot_id(self) -> int | None:
        return self._robot_id

    def register(self, websocket: WebSocket, robot_id: int) -> bool:
        if self._socket is not None:
            return False

        self._socket = websocket
        self._robot_id = robot_id
        return True

    def unregister(self, websocket: WebSocket) -> None:
        if self._socket is websocket:
            self._socket = None
            self._robot_id = None

    async def send_command(
        self, command: MotorCommand | ModeCommand | SpeedCommand | SettingsChangedCommand
    ) -> None:
        async with self._send_lock:
            socket = self._socket
            if socket is None:
                raise RobotUnavailableError()

            try:
                await socket.send_json(command.model_dump(mode="json"))
            except (WebSocketDisconnect, OSError, RuntimeError) as exc:
                self.unregister(socket)
                raise RobotUnavailableError() from exc


class RobotControlState:
    def __init__(
        self,
        timeout_seconds: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be a positive finite number")

        self.timeout_seconds = timeout_seconds
        self._clock = clock
        self._holder: str | None = None
        self._expires_at: float | None = None

    def holder(self) -> str | None:
        if self._holder is None or self._expires_at is None:
            return None

        if self._clock() >= self._expires_at:
            return None

        return self._holder

    def is_holder(self, user_id: str) -> bool:
        return self.holder() == user_id

    def acquire(self, user_id: str) -> bool:
        current = self.holder()

        if current is None and self._holder is not None:
            logger.info("robot.control_expired user=%s", self._holder)

        if current is not None and current != user_id:
            return False

        if current != user_id:
            logger.info("robot.control_acquired user=%s", user_id)

        self._holder = user_id
        self._expires_at = self._clock() + self.timeout_seconds
        return True

    def release(self, user_id: str) -> None:
        if self._holder != user_id:
            return

        self._holder = None
        self._expires_at = None
        logger.info("robot.control_released user=%s", user_id)


# 서버에서만 쓰고 Jetson에는 보내지 않는 설정
SERVER_ONLY_SETTINGS = frozenset({"battery_low_voltage_v", "camera_warning_temperature_c"})


async def find_robot_settings(conn: AsyncConnection[DictRow], robot_id: int) -> DictRow | None:
    cursor = await conn.execute(
        "SELECT * FROM robot_settings WHERE robot_id = %s",
        (robot_id,),
    )
    return await cursor.fetchone()


async def find_robot_by_key(conn: AsyncConnection[DictRow], authorization: str | None) -> int | None:
    scheme, _, key = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not key:
        return None

    cursor = await conn.execute(
        "SELECT robot_id FROM robot_keys WHERE key_hash = %s", (hash_token(key),)
    )
    row = await cursor.fetchone()
    return row["robot_id"] if row else None


async def update_robot_settings(
    conn: AsyncConnection[DictRow], robot_id: int, values: dict[str, float]
) -> DictRow | None:
    # 칸 이름은 검증된 요청 모델의 필드명만 들어옴. Identifier로 한 번 더 감쌈
    assignments = sql.SQL(", ").join(
        sql.SQL("{} = {}").format(sql.Identifier(key), sql.Placeholder(key)) for key in values
    )
    cursor = await conn.execute(
        sql.SQL(
            "UPDATE robot_settings SET {}, settings_version = settings_version + 1 "
            "WHERE robot_id = {} RETURNING *"
        ).format(assignments, sql.Placeholder("robot_id")),
        {**values, "robot_id": robot_id},
    )
    return await cursor.fetchone()
