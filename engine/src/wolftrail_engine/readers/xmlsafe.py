"""Parsing XML from untrusted files.

defusedxml refuses document type declarations, entity expansion ("billion laughs") and external
references, which plain ElementTree would process or attempt.
"""

from __future__ import annotations

from collections.abc import Iterator
from xml.etree.ElementTree import Element, ParseError

from defusedxml import DefusedXmlException
from defusedxml.ElementTree import fromstring

from wolftrail_engine.errors import EngineError, ErrorCode, Stage


def parse(data: bytes, stage: Stage) -> Element:
    try:
        root: Element = fromstring(data, forbid_dtd=True, forbid_entities=True, forbid_external=True)
    except DefusedXmlException as exc:
        raise EngineError(ErrorCode.XML_UNSAFE, stage, cause=exc) from exc
    except ParseError as exc:
        raise EngineError(ErrorCode.XML_MALFORMED, stage, cause=exc) from exc
    except Exception as exc:
        # Every library failure becomes our own code; its message could quote a value from the file.
        raise EngineError(ErrorCode.XML_MALFORMED, stage, cause=exc) from exc
    return root


def local(tag: str) -> str:
    """The element name without its namespace: '{http://...}trkpt' -> 'trkpt'."""
    return tag.rsplit("}", 1)[-1]


def children(element: Element, name: str) -> Iterator[Element]:
    return (child for child in element if local(child.tag) == name)


def child(element: Element, name: str) -> Element | None:
    return next(children(element, name), None)


def child_text(element: Element, *path: str) -> str | None:
    node: Element | None = element
    for name in path:
        node = child(node, name) if node is not None else None
    return node.text if node is not None else None


def descendant_text(element: Element, names: set[str]) -> dict[str, str]:
    """Text of descendants whose local name is in ``names`` (first one wins), e.g. extension values."""
    found: dict[str, str] = {}
    for node in element.iter():
        name = local(node.tag)
        if name in names and name not in found and node.text:
            found[name] = node.text
    return found


def to_float(text: str | None) -> float | None:
    if text is None:
        return None
    text = text.strip()
    if not text or len(text) > 32:
        return None
    try:
        value = float(text)
    except ValueError:
        return None
    return value if value == value and value not in (float("inf"), float("-inf")) else None
