import logging
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.auth.dependencies import get_current_user
from app.maps import drawing
from app.maps.dependencies import get_map_store
from app.maps.router import router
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


@pytest.mark.parametrize(
    "content,attrs",
    [
        ("<script>alert(1)</script>", {}),
        ("<foreignObject/>", {}),
        ("<style>path{fill:red}</style>", {}),
        ('<path onclick="alert(1)" d="M0 0"/>', {}),
        ('<path href="https://example.com" d="M0 0"/>', {}),
        ('<path xmlns:xlink="http://www.w3.org/1999/xlink" xlink:href="#wall"/>', {}),
        ('<path fill="url(https://example.com)"/>', {}),
        ('<path style="fill:red"/>', {}),
        ('<animate attributeName="x"/>', {}),
        ('<path xmlns="https://example.com"/>', {}),
        ("<svg/>", {"data-source-version": "invalid"}),
        ('<path d="M0 0"/>', {"viewBox": "0 0 30 20"}),
        ('<path d="M0 0"/>', {"width": "4"}),
        ('<path d="M0 0"/>', {"xmlns": "https://example.com"}),
    ],
)
def test_invalid_svg_falls_back_without_serving_bytes(
    client, map_files, content, attrs
):
    write_svg(map_files, content, **attrs)
    metadata = client.get("/maps/room").json()
    assert metadata["warnings"][0]["code"] == "SVG_INVALID"
    assert metadata["svg_url"] is None
    assert client.get(metadata["image_url"]).status_code == 200
    assert client.get("/maps/room/map.svg?version=" + "a" * 64).status_code == 404


@pytest.mark.parametrize(
    "prefix",
    [
        "<!DOCTYPE svg>",
        '<!DOCTYPE svg [<!ENTITY marker "text">]>',
        '<!DOCTYPE svg SYSTEM "https://example.com/test.dtd">',
    ],
)
def test_dtd_is_rejected(client, map_files, prefix):
    path = write_svg(map_files)
    path.write_text(prefix + path.read_text())
    metadata = client.get("/maps/room").json()
    assert metadata["warnings"][0]["code"] == "SVG_INVALID"
    assert metadata["svg_version"] is None


def test_missing_source_version_is_invalid(client, map_files):
    path = write_svg(map_files)
    text = path.read_text()
    version = MapStore(map_files[0]).load("room").version
    path.write_text(text.replace(f' data-source-version="{version}"', ""))
    assert client.get("/maps/room").json()["warnings"][0]["code"] == "SVG_INVALID"


def test_xml_stylesheet_instruction_is_not_served(client, map_files):
    path = write_svg(map_files)
    path.write_text(
        '<?xml-stylesheet type="text/css" href="https://example.com/style.css"?>'
        + path.read_text()
    )
    metadata = client.get("/maps/room").json()
    response = client.get(metadata["svg_url"])
    assert response.status_code == 200
    assert b"xml-stylesheet" not in response.content
    assert b"example.com" not in response.content


def test_svg_changes_do_not_reconvert_png(client, map_files):
    path = write_svg(map_files)
    before = client.get("/maps/room").json()
    png = client.get(before["image_url"]).content
    path.write_text(path.read_text().replace("#123456", "#654321"))
    with patch("app.maps.service.Image.open") as open_image:
        after = client.get("/maps/room").json()
        assert client.get(after["image_url"]).content == png
        open_image.assert_not_called()
    assert before["version"] == after["version"]
    assert before["image_url"] == after["image_url"]
    assert before["svg_version"] != after["svg_version"]
    assert client.get(before["svg_url"]).status_code == 409


def test_yaml_comment_requires_explicit_svg_source_update(client, map_files):
    path = write_svg(map_files)
    old = client.get("/maps/room").json()
    yaml_path = map_files[0] / "room/map.yaml"
    yaml_path.write_text(yaml_path.read_text() + "\n# comment changed\n")
    changed = client.get("/maps/room").json()
    assert changed["version"] != old["version"]
    assert changed["warnings"][0]["code"] == "SVG_SOURCE_MISMATCH"
    assert changed["svg_url"] is None
    path.write_text(path.read_text().replace(old["version"], changed["version"]))
    assert client.get("/maps/room").json()["warnings"] == []


def test_svg_validation_is_shared_and_cached(client, map_files):
    path = write_svg(map_files)
    with patch("app.maps.drawing.validate_svg", wraps=drawing.validate_svg) as validate:
        metadata = client.get("/maps/room").json()
        assert client.get(metadata["svg_url"]).status_code == 200
        assert client.get("/maps/room").status_code == 200
        assert validate.call_count == 1
        path.write_text(path.read_text().replace("#123456", "#123455"))
        assert client.get("/maps/room").status_code == 200
        assert validate.call_count == 2


def test_png_path_never_loads_svg(client, map_files):
    write_svg(map_files)
    metadata = client.get("/maps/room").json()
    with patch(
        "app.maps.service.DrawingStore.load",
        side_effect=AssertionError("PNG must not load SVG"),
    ):
        assert client.get(metadata["image_url"]).status_code == 200


def test_svg_deletion_does_not_serve_cached_bytes(client, map_files):
    path = write_svg(map_files)
    before = client.get("/maps/room").json()
    path.unlink()
    after = client.get("/maps/room").json()
    assert after["svg_url"] is None
    assert after["warnings"][0]["code"] == "SVG_MISSING"
    assert client.get(before["svg_url"]).status_code == 404


def test_read_failure_is_a_warning(client, map_files):
    write_svg(map_files)
    real_open = Path.open

    def fail_svg(path, *args, **kwargs):
        if path.name == "map.svg":
            raise PermissionError("not readable")
        return real_open(path, *args, **kwargs)

    with patch.object(Path, "open", fail_svg):
        response = client.get("/maps/room")
        assert response.status_code == 200
        metadata = response.json()
        assert metadata["warnings"][0]["code"] == "SVG_READ_FAILED"
        assert client.get(metadata["image_url"]).status_code == 200


def test_svg_outside_map_directory_is_not_served(client, map_files):
    path = write_svg(map_files)
    outside = map_files[0] / "outside.svg"
    path.rename(outside)
    path.symlink_to(outside)
    metadata = client.get("/maps/room").json()
    assert metadata["warnings"][0]["code"] == "SVG_INVALID"
    assert metadata["svg_url"] is None


@pytest.mark.parametrize("mounted", [True, False])
def test_svg_url_retains_api_prefix(map_files, mounted):
    write_svg(map_files)
    child = FastAPI()
    child.include_router(router)
    child.dependency_overrides[get_current_user] = lambda: {"username": "test"}
    store = MapStore(map_files[0])
    child.dependency_overrides[get_map_store] = lambda: store
    if mounted:
        parent = FastAPI()
        parent.mount("/api", child)
        test_client = TestClient(parent)
        endpoint = "/api/maps/room"
    else:
        test_client = TestClient(child, root_path="/api")
        endpoint = "/maps/room"
    with test_client:
        metadata = test_client.get(endpoint).json()
        assert metadata["svg_url"].startswith("/api/maps/room/map.svg?version=")
        assert test_client.get(metadata["svg_url"]).status_code == 200


def test_svg_symlink_loop_preserves_png(client, map_files):
    path = map_files[0] / "room/map.svg"
    path.symlink_to("map.svg")
    metadata = client.get("/maps/room").json()
    assert metadata["warnings"][0]["code"] == "SVG_READ_FAILED"
    assert client.get(metadata["image_url"]).status_code == 200


@pytest.mark.parametrize(
    "case,expected_exception",
    [
        ("deep_groups", RecursionError),
        ("unknown_encoding", LookupError),
    ],
)
def test_unexpected_svg_errors_preserve_metadata_and_png(
    client, map_files, caplog, case, expected_exception
):
    content = "<g>" * 2000 + "</g>" * 2000 if case == "deep_groups" else ""
    path = write_svg(map_files, content)
    if case == "unknown_encoding":
        path.write_text('<?xml version="1.0" encoding="foo"?>' + path.read_text())
    with caplog.at_level(logging.ERROR, logger="uvicorn.error"):
        response = client.get("/maps/room")
        assert response.status_code == 200
        metadata = response.json()
        assert metadata["svg_url"] is None
        assert metadata["svg_version"] is None
        assert metadata["warnings"][0]["code"] == "SVG_INVALID"
        assert client.get(metadata["image_url"]).status_code == 200
        assert client.get("/maps/room/map.svg?version=" + "a" * 64).status_code == 404
        assert client.get("/maps/room").status_code == 200
    records = [
        record
        for record in caplog.records
        if "map.svg_validation_failed" in record.message
    ]
    assert len(records) == 1
    assert records[0].exc_info is not None
    assert isinstance(records[0].exc_info[1], expected_exception)
    assert "map_id=room" in records[0].message
    path.write_text(path.read_text() + "\n")
    with caplog.at_level(logging.ERROR, logger="uvicorn.error"):
        assert client.get("/maps/room").status_code == 200
    assert (
        sum("map.svg_validation_failed" in record.message for record in caplog.records)
        == 2
    )


@pytest.mark.parametrize(
    "content,attributes,event,reason",
    [
        (
            '<path d="M0 0" onload="alert(1)"/>',
            {},
            "map.svg_invalid",
            "허용하지 않은 속성 또는 참조",
        ),
        (
            '<path d="M0 0"/>',
            {"data-source-version": "a" * 64},
            "map.svg_source_mismatch",
            "원본 버전 불일치",
        ),
    ],
)
def test_svg_rejection_reason_is_logged_once_per_file_change(
    client, map_files, caplog, content, attributes, event, reason
):
    path = write_svg(map_files, content, **attributes)
    with caplog.at_level(logging.WARNING, logger="uvicorn.error"):
        response = client.get("/maps/room")
        assert response.status_code == 200
        assert client.get("/maps/room").status_code == 200
        assert client.get("/maps/room/map.svg?version=" + "a" * 64).status_code == 404
    records = [record for record in caplog.records if event in record.message]
    assert len(records) == 1
    assert "map_id=room" in records[0].message
    assert reason in records[0].message
    path.write_text(path.read_text() + "\n")
    with caplog.at_level(logging.WARNING, logger="uvicorn.error"):
        assert client.get("/maps/room").status_code == 200
    assert sum(event in record.message for record in caplog.records) == 2


def test_unexpected_svg_stat_error_preserves_png(client, map_files):
    write_svg(map_files)
    original_stat = Path.stat

    def fail_svg(path, *args, **kwargs):
        if path.name == "map.svg":
            raise RuntimeError("SVG stat failed")
        return original_stat(path, *args, **kwargs)

    with patch.object(Path, "stat", fail_svg):
        response = client.get("/maps/room")
        assert response.status_code == 200
        metadata = response.json()
        assert metadata["warnings"][0]["code"] == "SVG_READ_FAILED"
        assert client.get(metadata["image_url"]).status_code == 200


def test_svg_larger_than_one_mib_is_served(client, map_files):
    write_svg(map_files, "<desc>" + "a" * (1024 * 1024) + "</desc>")
    metadata = client.get("/maps/room").json()
    assert metadata["warnings"] == []
    response = client.get(metadata["svg_url"])
    assert response.status_code == 200
    assert len(response.content) > 1024 * 1024
