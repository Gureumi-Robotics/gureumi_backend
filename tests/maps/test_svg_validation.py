import xml.etree.ElementTree as ET

import pytest

from app.maps.svg import (
    SvgSourceMismatchError,
    SvgValidationError,
    validate_svg,
)

VERSION = "a" * 64


def svg(content='<path d="M0 0L3 2" stroke="#123456"/>', **attributes):
    attrs = {
        "xmlns": "http://www.w3.org/2000/svg",
        "width": "3",
        "height": "2",
        "viewBox": "0 0 3 2",
        "data-source-version": VERSION,
    } | attributes
    declarations = " ".join(f'{key}="{value}"' for key, value in attrs.items())
    return f"<svg {declarations}>{content}</svg>".encode()


def test_valid_svg_retains_geometry_and_source_version():
    result = validate_svg(svg(), 3, 2, VERSION)
    root = ET.fromstring(result)
    assert root.get("viewBox") == "0 0 3 2"
    assert root.get("data-source-version") == VERSION
    path = root.find("{http://www.w3.org/2000/svg}path")
    assert path is not None
    assert path.get("d") == "M0 0L3 2"


@pytest.mark.parametrize(
    "content",
    [
        "<script>alert(1)</script>",
        "<foreignObject/>",
        '<path onload="alert(1)"/>',
        '<path href="https://example.com/wall"/>',
    ],
)
def test_active_content_is_rejected(content):
    with pytest.raises(SvgValidationError):
        validate_svg(svg(content), 3, 2, VERSION)


def test_dtd_is_rejected():
    with pytest.raises(SvgValidationError):
        validate_svg(b"<!DOCTYPE svg>" + svg(), 3, 2, VERSION)


@pytest.mark.parametrize("attributes", [{"width": "4"}, {"viewBox": "0 0 4 2"}])
def test_geometry_must_match_original(attributes):
    with pytest.raises(SvgValidationError):
        validate_svg(svg(**attributes), 3, 2, VERSION)


def test_source_version_mismatch_has_distinct_error():
    with pytest.raises(SvgSourceMismatchError):
        validate_svg(svg(), 3, 2, "b" * 64)


def test_static_shapes_and_named_colors_are_allowed():
    content = '<line x1="0" y1="0" x2="3" y2="2" stroke="black"/>'
    content += '<circle cx="1" cy="1" r="0.5" fill="gray"/>'
    result = validate_svg(svg(content), 3, 2, VERSION)
    assert len(ET.fromstring(result)) == 2
