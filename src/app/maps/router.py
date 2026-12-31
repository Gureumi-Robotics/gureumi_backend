import asyncio
import logging
from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Path,
    Query,
    Request,
    Response,
    WebSocket,
    WebSocketDisconnect,
    WebSocketException,
    status,
)

from app.auth.dependencies import get_current_user
from app.config import settings
from app.maps import service
from app.maps.dependencies import get_map_store
from app.maps.display import DisplayResult
from app.maps.drawing import DrawingResult
from app.maps.schemas import (
    MAP_ID_PATTERN,
    MapMetadata,
    MapMetadataWithNodes,
    MapRoutes,
    MapWarning,
)

# 지도 메타데이터, PNG 및 SVG 조회 API
router = APIRouter(
    prefix="/maps",
    tags=["maps"],
    dependencies=[Depends(get_current_user)],
    responses={
        401: {"description": "로그인하지 않았거나 세션 만료"},
        404: {"description": "없는 지도"},
        500: {"description": "지도 파일 읽기 실패"},
    },
)
logger = logging.getLogger("uvicorn.error")
MapId = Annotated[str, Path(pattern=MAP_ID_PATTERN)]


def load_map(
    map_id: MapId, store: Annotated[service.MapStore, Depends(get_map_store)]
) -> service.MapSnapshot:
    try:
        return store.load(map_id)
    except service.MapNotFoundError:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, "지도를 찾을 수 없습니다."
        ) from None
    except Exception:
        logger.exception("map.load_failed map_id=%s", map_id)
        raise HTTPException(
            status.HTTP_500_INTERNAL_SERVER_ERROR, "지도 파일을 읽을 수 없습니다."
        ) from None


def load_display(
    map_id: MapId,
    snapshot: Annotated[service.MapSnapshot, Depends(load_map)],
    store: Annotated[service.MapStore, Depends(get_map_store)],
) -> DisplayResult:
    return store.load_display(map_id, snapshot)


def load_drawing(
    map_id: MapId,
    snapshot: Annotated[service.MapSnapshot, Depends(load_map)],
    store: Annotated[service.MapStore, Depends(get_map_store)],
    display_result: Annotated[DisplayResult, Depends(load_display)],
) -> DrawingResult:
    return store.load_drawing(map_id, snapshot, display_result)


@router.get("/{map_id}", response_model=MapMetadataWithNodes | MapMetadata)
def get_map(
    map_id: MapId,
    request: Request,
    response: Response,
    snapshot: Annotated[service.MapSnapshot, Depends(load_map)],
    drawing_result: Annotated[DrawingResult, Depends(load_drawing)],
    display_result: Annotated[DisplayResult, Depends(load_display)],
    store: Annotated[service.MapStore, Depends(get_map_store)],
    include: Annotated[Literal["nodes"] | None, Query()] = None,
):
    response.headers["Cache-Control"] = "no-store"
    image_url = request.url_for("get_map_image", map_id=map_id).include_query_params(
        version=snapshot.version
    )
    metadata = snapshot.metadata(
        map_id, f"{image_url.path}?{image_url.query}", display=display_result.display
    )
    if drawing_result.drawing is not None:
        drawing = drawing_result.drawing
        svg_url = request.url_for("get_map_svg", map_id=map_id).include_query_params(
            version=drawing.version
        )
        metadata.svg_url = f"{svg_url.path}?{svg_url.query}"
        metadata.svg_version = drawing.version
    if drawing_result.warning is not None:
        metadata.warnings = [drawing_result.warning]
    if display_result.warning is not None:
        metadata.warnings.append(display_result.warning)
    if include is None:
        return metadata

    try:
        nodes = store.load_nodes(map_id, snapshot)
    except (OSError, ValueError):
        logger.exception("map.nodes_load_failed map_id=%s", map_id)
        nodes = []
        metadata.warnings.append(
            MapWarning(
                code="MAP_NODES_LOAD_FAILED", message="지도 노드를 불러오지 못했습니다."
            )
        )
    return MapMetadataWithNodes(**metadata.model_dump(), nodes=nodes)


@router.websocket("/{map_id}/routes")
async def stream_map_routes(
    websocket: WebSocket,
    map_id: MapId,
    snapshot: Annotated[service.MapSnapshot, Depends(load_map)],
    store: Annotated[service.MapStore, Depends(get_map_store)],
) -> None:
    origin = websocket.headers.get("origin")
    if (
        origin
        and origin not in settings.CORS_ORIGINS
        and urlsplit(origin).netloc != websocket.url.netloc
    ):
        raise WebSocketException(code=status.WS_1008_POLICY_VIOLATION)
    await websocket.accept()

    async def send_routes() -> None:
        empty = MapRoutes(map_id=map_id, map_version=snapshot.version, routes=[])
        previous = None
        while True:
            changed = store.routes_changed
            current = store.latest_routes(map_id) or empty
            if current is not previous:
                await websocket.send_json(current.model_dump(mode="json"))
                previous = current
            await changed.wait()

    try:
        async with asyncio.TaskGroup() as tasks:
            tasks.create_task(send_routes())
            while True:
                await websocket.receive_text()
    except* (WebSocketDisconnect, OSError):
        pass


@router.get("/{map_id}/image.png", responses={409: {"description": "지도 버전 변경"}})
def get_map_image(
    snapshot: Annotated[service.MapSnapshot, Depends(load_map)],
    version: Annotated[str, Query(pattern=r"^[a-f0-9]{64}$")],
):
    if version != snapshot.version:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "지도가 변경되었습니다. 지도 정보를 다시 조회해 주세요.",
        )
    return Response(
        content=snapshot.png,
        media_type="image/png",
        headers={
            "Cache-Control": "private, max-age=31536000, immutable",
            "ETag": f'"{snapshot.version}"',
        },
    )


@router.get("/{map_id}/map.svg", responses={409: {"description": "SVG 버전 변경"}})
def get_map_svg(
    drawing_result: Annotated[DrawingResult, Depends(load_drawing)],
    version: Annotated[str, Query(pattern=r"^[a-f0-9]{64}$")],
):
    drawing = drawing_result.drawing
    if drawing is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, "사용할 수 있는 SVG 도면이 없습니다."
        )
    if version != drawing.version:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "SVG 도면이 변경되었습니다. 지도 정보를 다시 조회해 주세요.",
        )
    return Response(
        content=drawing.svg,
        media_type="image/svg+xml",
        headers={
            "Cache-Control": "private, max-age=31536000, immutable",
            "ETag": f'"{drawing.version}"',
            "Content-Security-Policy": "default-src 'none'",
            "X-Content-Type-Options": "nosniff",
        },
    )
