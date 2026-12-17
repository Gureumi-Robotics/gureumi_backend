import logging
from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Path,
    Query,
    Request,
    Response,
    status,
)

from app.auth.dependencies import get_current_user
from app.maps import service
from app.maps.dependencies import get_map_store
from app.maps.schemas import MAP_ID_PATTERN, MapMetadata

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


@router.get("/{map_id}", response_model=MapMetadata)
def get_map(
    map_id: MapId,
    request: Request,
    response: Response,
    snapshot: Annotated[service.MapSnapshot, Depends(load_map)],
):
    response.headers["Cache-Control"] = "no-store"
    image_url = request.url_for("get_map_image", map_id=map_id).include_query_params(
        version=snapshot.version
    )
    return snapshot.metadata(map_id, f"{image_url.path}?{image_url.query}")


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
