import hashlib
import xml.etree.ElementTree as ET

import yaml

from app.maps.service import MapStore


def write_svg(map_files, content='<path d="M0 0L3 2" stroke="#123456"/>', **attributes):
    store = MapStore(map_files[0])
    version = store.load("room").version
    attrs = {
        "xmlns": "http://www.w3.org/2000/svg",
        "width": "3",
        "height": "2",
        "viewBox": "0 0 3 2",
        "data-source-version": version,
    } | attributes
    declarations = " ".join(f'{key}="{value}"' for key, value in attrs.items())
    path = map_files[0] / "room/map.svg"
    path.write_text(f"<svg {declarations}>{content}</svg>")
    return path


def test_svg_response_and_display_contract(client, map_files):
    write_svg(map_files)
    response = client.get("/maps/room")
    metadata = response.json()
    assert response.headers["cache-control"] == "no-store"
    assert metadata["display"] == {
        "width": 2,
        "height": 3,
        "matrix": [0, 1, -1, 0, 2, 0],
    }
    assert metadata["warnings"] == []
    assert (
        metadata["svg_url"] == f"/maps/room/map.svg?version={metadata['svg_version']}"
    )
    svg = client.get(metadata["svg_url"])
    assert svg.status_code == 200
    assert svg.headers["content-type"].startswith("image/svg+xml")
    assert svg.headers["content-security-policy"] == "default-src 'none'"
    assert svg.headers["x-content-type-options"] == "nosniff"
    assert svg.headers["etag"] == f'"{metadata["svg_version"]}"'
    assert svg.headers["cache-control"] == "private, max-age=31536000, immutable"
    assert hashlib.sha256(svg.content).hexdigest() == metadata["svg_version"]
    assert ET.fromstring(svg.content).get("data-source-version") == metadata["version"]


def test_missing_svg_preserves_metadata_and_png(client):
    metadata = client.get("/maps/room").json()
    assert metadata["svg_url"] is None
    assert metadata["svg_version"] is None
    assert metadata["warnings"][0]["code"] == "SVG_MISSING"
    assert client.get(metadata["image_url"]).status_code == 200
    assert client.get("/maps/room/map.svg?version=" + "a" * 64).status_code == 404


def test_rotation_change_hides_cached_svg_until_it_is_regenerated(client, map_files):
    attributes = {"data-style": "rectilinear", "data-rotation-deg": "-6.2"}
    svg_path = write_svg(map_files, **attributes)
    settings_path = svg_path.with_name("display.yaml")
    version = MapStore(map_files[0]).load("room").version
    settings_path.write_text(
        yaml.safe_dump({"source_version": version, "rotation_deg": -6.2})
    )
    before = client.get("/maps/room").json()
    assert before["svg_url"] is not None
    png = client.get(before["image_url"]).content

    settings_path.write_text(
        yaml.safe_dump({"source_version": version, "rotation_deg": 30})
    )
    after = client.get("/maps/room").json()
    assert after["version"] == before["version"]
    assert after["display"] != before["display"]
    assert after["svg_url"] is None
    assert after["svg_version"] is None
    assert [warning["code"] for warning in after["warnings"]] == [
        "SVG_ROTATION_MISMATCH"
    ]
    assert client.get(after["image_url"]).content == png
    assert client.get(before["svg_url"]).status_code == 404

    write_svg(map_files, **(attributes | {"data-rotation-deg": "30.0"}))
    updated = client.get("/maps/room").json()
    assert updated["svg_version"] != before["svg_version"]
    assert updated["warnings"] == []
    assert client.get(updated["svg_url"]).status_code == 200


def test_generated_svg_without_rotation_needs_regeneration(client, map_files):
    write_svg(map_files, **{"data-style": "rectilinear"})
    metadata = client.get("/maps/room").json()
    assert metadata["svg_url"] is None
    assert metadata["warnings"][0]["code"] == "SVG_ROTATION_MISMATCH"
