from starlette.requests import HTTPConnection

from app.maps.service import MapStore


def get_map_store(connection: HTTPConnection) -> MapStore:
    return connection.app.state.map_store
