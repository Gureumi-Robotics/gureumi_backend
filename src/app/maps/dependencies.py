from fastapi import Request

from app.maps.service import MapStore


def get_map_store(request: Request) -> MapStore:
    return request.app.state.map_store
