import json


def test_fixed_nodes_use_original_image_coordinates(client, map_files):
    root, source = map_files
    x, y, _ = source["origin"]
    nodes = {
        "map_id": "room",
        "frame_id": "map",
        "nodes": [{"id": 1, "name": "체크포인트", "x": x, "y": y}],
    }
    (root / "room" / "nodes.json").write_text(json.dumps(nodes), encoding="utf-8")

    metadata = client.get("/maps/room").json()
    combined = client.get("/maps/room?include=nodes")
    assert combined.status_code == 200
    assert "nodes" not in metadata
    assert combined.json() == {
        **metadata,
        "nodes": [{"id": 1, "name": "체크포인트", "x": 0, "y": 2}],
    }
    assert client.get("/maps/room/nodes").status_code == 404


def test_map_without_node_file_returns_empty_list(client):
    assert client.get("/maps/room").status_code == 200
    response = client.get("/maps/room?include=nodes")
    assert response.status_code == 200
    assert response.json()["nodes"] == []


def test_node_file_from_different_map_is_rejected(client, map_files):
    root, _ = map_files
    wrong_map = {"map_id": "other", "frame_id": "map", "nodes": []}
    (root / "room" / "nodes.json").write_text(json.dumps(wrong_map), encoding="utf-8")
    response = client.get("/maps/room?include=nodes")
    assert response.status_code == 200
    assert response.json()["image_url"]
    assert response.json()["nodes"] == []
    assert any(
        warning["code"] == "MAP_NODES_LOAD_FAILED"
        for warning in response.json()["warnings"]
    )
