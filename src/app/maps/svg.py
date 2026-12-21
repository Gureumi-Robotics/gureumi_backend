import math
import re
import xml.etree.ElementTree as ET

from defusedxml.ElementTree import fromstring
from defusedxml.common import DefusedXmlException

SVG_NAMESPACE = "http://www.w3.org/2000/svg"
BLOCKED_ELEMENTS = {
    "script",
    "foreignObject",
    "style",
    "animate",
    "animateMotion",
    "animateTransform",
    "set",
    "discard",
}
NUMBER = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
VERSION = re.compile(r"[a-f0-9]{64}")
ET.register_namespace("", SVG_NAMESPACE)


class SvgValidationError(ValueError):
    pass


class SvgSourceMismatchError(SvgValidationError):
    pass


def numbers(value: str) -> list[float]:
    values = [float(match) for match in NUMBER.findall(value)]
    if (
        not values
        or re.sub(r"[\s,]", "", NUMBER.sub("", value))
        or any(not math.isfinite(n) for n in values)
    ):
        raise SvgValidationError("올바르지 않은 좌표 범위")
    return values


def validate_svg(content: bytes, width: int, height: int, source_version: str) -> bytes:
    try:
        root = fromstring(
            content, forbid_dtd=True, forbid_entities=True, forbid_external=True
        )
    except (ET.ParseError, DefusedXmlException, ValueError) as exc:
        raise SvgValidationError("SVG XML 오류") from exc
    if root.tag != f"{{{SVG_NAMESPACE}}}svg":
        raise SvgValidationError("SVG 루트 오류")
    declared_version = root.get("data-source-version", "")
    if not VERSION.fullmatch(declared_version):
        raise SvgValidationError("원본 버전 누락 또는 형식 오류")
    if declared_version != source_version:
        raise SvgSourceMismatchError("원본 버전 불일치")
    if (
        numbers(root.get("viewBox", "")) != [0, 0, width, height]
        or numbers(root.get("width", "")) != [width]
        or numbers(root.get("height", "")) != [height]
    ):
        raise SvgValidationError("SVG 좌표 범위 불일치")
    for element in root.iter():
        if (
            not element.tag.startswith(f"{{{SVG_NAMESPACE}}}")
            or element.tag.rsplit("}", 1)[-1] in BLOCKED_ELEMENTS
        ):
            raise SvgValidationError("허용하지 않은 요소")
        for name, value in element.attrib.items():
            local_name = name.rsplit("}", 1)[-1].lower()
            if (
                local_name.startswith("on")
                or local_name in {"href", "src", "style", "base"}
                or re.search(r"url\s*\(", value, re.IGNORECASE)
            ):
                raise SvgValidationError("허용하지 않은 속성 또는 참조")
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)
