from fastapi import APIRouter, Depends, Request, status
from psycopg import AsyncConnection
from psycopg.rows import DictRow

from app.auth.dependencies import get_current_user, require_operator
from app.auth.schemas import UserResponse
from app.config import ROBOT_ID
from app.database import get_db
from app.delivery import service
from app.delivery.schemas import DeliveryCreate, DeliveryResponse, RobotAvailability

router = APIRouter(prefix="/deliveries", tags=["deliveries"])


@router.get(
    "/robot-availability",
    response_model=RobotAvailability,
    responses={401: {"description": "로그인하지 않음"}},
)
async def get_robot_availability(
    request: Request,
    conn: AsyncConnection[DictRow] = Depends(get_db),
    _user: UserResponse = Depends(get_current_user),
):
    state = request.app.state
    return await service.get_availability(
        conn, ROBOT_ID, state.robot_signal, state.robot_mode, state.robot_control
    )


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=DeliveryResponse,
    responses={
        401: {"description": "로그인하지 않음"},
        403: {"description": "운영자 이상 권한 없음"},
    },
)
async def create_delivery(
    body: DeliveryCreate,
    request: Request,
    conn: AsyncConnection[DictRow] = Depends(get_db),
    user: UserResponse = Depends(require_operator),
):
    state = request.app.state
    delivery_id = await service.create_delivery(conn, body, user.id)
    await service.assign_next_delivery(
        conn, ROBOT_ID, state.robot_signal, state.robot_mode
    )

    return await service.get_delivery(conn, delivery_id)
