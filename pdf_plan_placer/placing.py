"""Place page shapes on the map. QGIS solves the fit and moves the shapes."""

from collections import Counter, defaultdict

from osgeo import gdal
from qgis.analysis import QgsGcpGeometryTransformer, QgsGcpTransformerInterface
from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsFeature,
    QgsFillSymbol,
    QgsLineSymbol,
    QgsPointXY,
    QgsProject,
    QgsProperty,
    QgsSingleSymbolRenderer,
    QgsSymbolLayer,
    QgsVectorLayer,
)
from qgis.PyQt.QtGui import QColor

Method = QgsGcpTransformerInterface.TransformMethod


def working_crs(project_crs: QgsCoordinateReferenceSystem, spot: QgsPointXY) -> QgsCoordinateReferenceSystem:
    """Return the system for the plan, where ``spot`` is the first map click.

    A plan placed in degrees comes out stretched, and web map meters are not
    ground meters. So for those two, use the UTM zone at the spot.
    """
    if not project_crs.isGeographic() and project_crs.authid() != "EPSG:3857":
        return project_crs
    degrees = QgsCoordinateReferenceSystem("EPSG:4326")
    place = QgsCoordinateTransform(project_crs, degrees, QgsProject.instance()).transform(spot)
    zone = min(int((place.x() + 180) // 6) + 1, 60)
    return QgsCoordinateReferenceSystem(f"EPSG:{(32600 if place.y() >= 0 else 32700) + zone}")


def _spread(points: list[QgsPointXY]) -> float:
    return max((points[0].distance(p) for p in points[1:]), default=0)


def fit(page_points: list[QgsPointXY], map_points: list[QgsPointXY], keep_shape: bool = True):
    """Return the transformer and the miss at each spot, in map units.

    ``keep_shape`` allows only move, turn and one scale. A plan is drawn to
    scale, so click errors must not bend it.
    """
    # QGIS itself crashes when every spot is the same, so stop before it.
    if min(_spread(page_points), _spread(map_points)) < 1e-6:
        return None, []
    method = Method.Helmert if keep_shape else Method.PolynomialOrder1
    transformer = QgsGcpTransformerInterface.createFromParameters(method, page_points, map_points)
    if transformer is None:
        return None, []
    misses = []
    for source, target in zip(page_points, map_points):
        ok, x, y = transformer.transform(source.x(), source.y())
        if not ok:
            return None, []
        misses.append(target.distance(x, y))
    return transformer, misses


def stored_location(path: str, number: int, pages: int, width: float, height: float):
    """Return matched page points, map points and the system that the PDF stores, or None.

    GDAL reads the location. It counts pixels from the top left of the page.
    """
    try:
        with gdal.ExceptionMgr(useExceptions=True):
            data = gdal.OpenEx(f"PDF:{number}:{path}" if pages > 1 else path, gdal.OF_RASTER)
    except RuntimeError:
        return None
    columns, rows = data.RasterXSize, data.RasterYSize
    step = data.GetGeoTransform(can_return_null=True)
    if step:
        wkt = data.GetProjection()
        pixels = [(0, 0), (columns, 0), (columns, rows), (0, rows)]
        places = [(step[0] + x * step[1] + y * step[2], step[3] + x * step[4] + y * step[5]) for x, y in pixels]
    else:
        points = data.GetGCPs()
        wkt = data.GetGCPProjection()
        pixels, places = [(p.GCPPixel, p.GCPLine) for p in points], [(p.GCPX, p.GCPY) for p in points]
    crs = QgsCoordinateReferenceSystem.fromWkt(wkt or "")
    if len(pixels) < 3 or not crs.isValid():
        return None
    page = [QgsPointXY(x * width / columns, height - y * height / rows) for x, y in pixels]
    return page, [QgsPointXY(*place) for place in places], crs


def make_layers(shapes, crs, transformer=None) -> list[QgsVectorLayer]:
    """Make one map layer for each PDF layer and shape type, in the PDF's own colors."""
    groups = defaultdict(list)
    mover = QgsGcpGeometryTransformer(transformer) if transformer else None
    for shape in shapes:
        geometry, ok = mover.transform(shape.geometry) if mover else (shape.geometry, True)
        if not ok:
            raise ValueError("QGIS could not move a shape to the map.")
        feature = QgsFeature()
        feature.setGeometry(geometry)
        feature.setAttributes([shape.layer, shape.color, shape.width])
        groups[shape.layer, shape.is_area].append(feature)
    layers = []
    for (name, is_area), features in sorted(groups.items()):
        both = (name, not is_area) in groups
        title = f"{name} ({'areas' if is_area else 'lines'})" if both else name
        kind = "MultiPolygon" if is_area else "MultiLineString"
        layer = QgsVectorLayer(f"{kind}?field=layer:string&field=color:string&field=width:double", title, "memory")
        layer.setCrs(crs)
        layer.dataProvider().addFeatures(features)
        layer.updateExtents()
        symbol = (
            QgsFillSymbol.createSimple({"outline_width": "0.2"})
            if is_area
            else QgsLineSymbol.createSimple({"width": "0.3"})
        )
        # The layer list shows this color. Each shape on the map keeps its own.
        symbol.setColor(QColor(Counter(f.attributes()[1] for f in features).most_common(1)[0][0]))
        part = symbol.symbolLayer(0)
        part.setDataDefinedProperty(QgsSymbolLayer.Property.StrokeColor, QgsProperty.fromField("color"))
        if is_area:
            part.setDataDefinedProperty(
                QgsSymbolLayer.Property.FillColor, QgsProperty.fromExpression("set_color_part(\"color\", 'alpha', 90)")
            )
        layer.setRenderer(QgsSingleSymbolRenderer(symbol))
        layers.append(layer)
    return layers
