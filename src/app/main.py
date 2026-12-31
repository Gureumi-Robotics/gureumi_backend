from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.auth.router import router as auth_router
from app.config import (
    CONTROL_TIMEOUT_SECONDS,
    MODE_SWITCH_TIMEOUT_SECONDS,
    ROBOT_SIGNAL_TIMEOUT_SECONDS,
    settings,
)
from app.delivery.router import router as delivery_router
from app.maps.router import router as maps_router
from app.maps.service import MapStore
from app.robot.http_router import router as robot_http_router
from app.robot.router import router as robot_router
from app.robot.service import (
    RobotConnection,
    RobotControlState,
    RobotModeState,
    RobotSignalState,
    RobotTelemetryState,
)
from app.users.router import router as users_router
from app.web.http_router import router as web_http_router
from app.web.router import router as web_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    map_store = MapStore(settings.MAP_DIRECTORY)
    app.state.map_store = map_store
    app.state.robot_signal = RobotSignalState(
        timeout_seconds=ROBOT_SIGNAL_TIMEOUT_SECONDS
    )
    app.state.robot_telemetry = RobotTelemetryState()
    app.state.robot_connection = RobotConnection(on_disconnect=map_store.clear_routes)
    app.state.robot_control = RobotControlState(timeout_seconds=CONTROL_TIMEOUT_SECONDS)
    app.state.robot_mode = RobotModeState(
        switch_timeout_seconds=MODE_SWITCH_TIMEOUT_SECONDS
    )
    yield


app = FastAPI(title="Gureumi Backend", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(auth_router)
app.include_router(robot_router)
app.include_router(robot_http_router)
app.include_router(web_router)
app.include_router(web_http_router)
app.include_router(users_router)
app.include_router(delivery_router)
app.include_router(maps_router)
