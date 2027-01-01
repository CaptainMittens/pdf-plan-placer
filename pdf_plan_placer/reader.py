"""Read the drawn lines of one PDF page, with layer names.

PyMuPDF parses the PDF. Qt turns curves into short lines. QGIS repairs areas.
All coordinates are page points with y going up, so they work like map units.
Dots with no length are left out, because they cannot be lines or areas.
"""

from dataclasses import dataclass

from qgis.core import (
    Qgis,
    QgsGeometry,
    QgsLineString,
    QgsMultiLineString,
    QgsPoint,
    QgsPolygon,
)
from qgis.PyQt.QtGui import QPainterPath, QTransform

NO_LAYER = "(no layer)"
# Qt allows a curve error of about 1/4 unit. Enlarge the path so that is tiny.
CURVE_SCALE = 20


@dataclass
class Shape:
    """One drawn shape: its PDF layer, geometry, color and line width."""

    layer: str
    geometry: QgsGeometry
    is_area: bool
    color: str
    width: float


def _path(drawing: dict) -> QPainterPath:
    """Build a Qt path from the PyMuPDF items of one drawing."""
    path, at = QPainterPath(), None
    for item in drawing["items"]:
        kind, first = item[0], item[1]
        if kind in ("l", "c"):
            # PyMuPDF lists each line alone. Join it when it starts where the last one ended.
            if at is None or abs(at[0] - first[0]) > 1e-4 or abs(at[1] - first[1]) > 1e-4:
                path.moveTo(*first)
            if kind == "l":
                path.lineTo(*item[2])
            else:
                path.cubicTo(*item[2], *item[3], *item[4])
            at = item[-1]
        elif kind in ("re", "qu"):
            if kind == "re":
                left, top, right, bottom = first
                corners = [(left, top), (right, top), (right, bottom), (left, bottom)]
            else:
                corners = [first[0], first[1], first[3], first[2]]
            path.moveTo(*corners[0])
            for corner in corners[1:]:
                path.lineTo(*corner)
            path.closeSubpath()
            at = None
    if drawing.get("closePath") and at is not None:
        path.closeSubpath()
    return path


def _lines(parts: list) -> QgsGeometry:
    lines = QgsMultiLineString()
    for points in parts:
        lines.addGeometry(QgsLineString(points))
    return QgsGeometry(lines)


def _area(parts: list) -> QgsGeometry:
    rings = [QgsLineString(points + [points[0]]) for points in parts if len(points) > 2]
    if not rings:
        return QgsGeometry()
    area = QgsGeometry(QgsPolygon(rings[0], rings[1:]))
    if len(rings) > 1 or not area.isGeosValid():
        # "Linework" repair makes holes and separate parts from overlapping rings.
        area = area.makeValid(Qgis.MakeValidMethod.Linework)
        area.convertGeometryCollectionToSubclass(Qgis.GeometryType.Polygon)
        if area.type() != Qgis.GeometryType.Polygon:
            # The repair turned a flat shape into a line, so there is no area to keep.
            return QgsGeometry()
    area.convertToMultiType()
    return area


def _hex(color) -> str:
    return "#" + "".join(f"{round(part * 255):02x}" for part in (color or (0, 0, 0)))


def page_count(path: str) -> int:
    import pymupdf

    with pymupdf.open(path) as doc:
        return doc.page_count


def read_page(path: str, number: int) -> tuple[list[Shape], float, float]:
    """Return the shapes of page ``number`` (from 1), and the page width and height."""
    import pymupdf

    with pymupdf.open(path) as doc:
        page = doc[number - 1]
        width, height = page.rect.width, page.rect.height
        # PyMuPDF gives the lines as if the page were not turned. This matrix turns them.
        to_view = QTransform(*page.rotation_matrix) * QTransform.fromScale(CURVE_SCALE, CURVE_SCALE)
        shapes = []
        for drawing in page.get_cdrawings():
            parts = []
            for polygon in _path(drawing).toSubpathPolygons(to_view):
                points = [QgsPoint(p.x() / CURVE_SCALE, height - p.y() / CURVE_SCALE) for p in polygon]
                if len(points) > 1:
                    parts.append(points)
            stroked = drawing["type"] != "f"
            is_area = drawing["type"] != "s"
            geometry = _area(parts) if is_area else _lines(parts)
            if is_area and stroked and geometry.isEmpty():
                # A flat filled shape has no area, but its outline is a visible line.
                is_area, geometry = False, _lines(parts)
            if geometry.isEmpty():
                continue
            shapes.append(
                Shape(
                    drawing.get("layer") or NO_LAYER,
                    geometry,
                    is_area,
                    _hex(drawing.get("color") if stroked else drawing.get("fill")),
                    float(drawing.get("width") or 0) if stroked else 0.0,
                )
            )
        return shapes, width, height
