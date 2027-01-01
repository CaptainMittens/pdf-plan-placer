"""Run with QGIS's Python: python -m unittest discover -t . -s tests"""

import math
import os
import tempfile
import unittest

import pymupdf
from qgis.core import QgsCoordinateReferenceSystem, QgsPointXY

from pdf_plan_placer import placing, reader
from tests import qgis_app  # noqa: F401
from tests.make_pdf import make_plan

UTM = QgsCoordinateReferenceSystem("EPSG:26917")


class Core(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.pdf = os.path.join(self.folder.name, "plan.pdf")
        make_plan(self.pdf)

    def read(self):
        return reader.read_page(self.pdf, 1)[0]

    def test_layers_colors_and_joined_lines(self):
        shapes = self.read()
        self.assertEqual({"Roads", "Pads", reader.NO_LAYER}, {s.layer for s in shapes})
        road = next(s for s in shapes if s.color == "#ff0000")
        self.assertEqual(2, road.width)
        self.assertEqual("MultiLineString ((50 50, 550 50, 550 350))", road.geometry.asWkt(3))

    def test_curve_is_close_to_the_true_curve(self):
        curve = next(s for s in self.read() if s.color == "#0000ff").geometry
        for i in range(21):
            t, u = i / 20, 1 - i / 20
            x = 100 * u**3 + 3 * 150 * u * u * t + 3 * 250 * u * t * t + 300 * t**3
            y = 100 * u**3 + 3 * 50 * u * u * t + 3 * 50 * u * t * t + 100 * t**3
            self.assertLess(curve.distance(reader.QgsGeometry.fromPointXY(QgsPointXY(x, 400 - y))), 0.05)

    def test_area_keeps_its_hole(self):
        pad = next(s for s in self.read() if s.color == "#008000")
        self.assertTrue(pad.is_area)
        self.assertAlmostEqual(200 * 150 - 100 * 50, pad.geometry.area(), 3)

    def test_flat_filled_shape_becomes_a_line(self):
        flat = next(s for s in self.read() if s.color == "#ff00ff")
        self.assertFalse(flat.is_area)
        self.assertAlmostEqual(20, flat.geometry.boundingBox().yMinimum(), 3)

    def test_rotated_page_matches_its_picture(self):
        for rotation in (90, 180, 270):
            make_plan(self.pdf, rotation)
            shapes, width, height = reader.read_page(self.pdf, 1)
            with pymupdf.open(self.pdf) as doc:
                picture = doc[0].get_pixmap()
            self.assertEqual((width, height), (picture.width, picture.height))
            for vertex in next(s for s in shapes if s.color == "#ff0000").geometry.vertices():
                x, y = int(vertex.x()), int(height - vertex.y())
                near = [picture.pixel(a, b) for a in range(x - 2, x + 3) for b in range(y - 2, y + 3)]
                self.assertTrue(any(p[0] > 200 and p[1] < 120 for p in near), f"no red at {x},{y}, rotation {rotation}")

    def test_two_spots_give_move_turn_and_scale_without_a_flip(self):
        angle, scale = math.radians(30), 1.5

        def true(x, y):
            return QgsPointXY(
                500000 + scale * (x * math.cos(angle) - y * math.sin(angle)),
                4600000 + scale * (x * math.sin(angle) + y * math.cos(angle)),
            )

        page = [QgsPointXY(50, 50), QgsPointXY(550, 350)]
        transformer, misses = placing.fit(page, [true(p.x(), p.y()) for p in page])
        self.assertLess(max(misses), 1e-3)
        ok, x, y = transformer.transform(550, 50)
        self.assertTrue(ok)
        self.assertLess(true(550, 50).distance(x, y), 1e-3)

    def test_third_spot_shows_a_bad_click(self):
        page = [QgsPointXY(0, 0), QgsPointXY(600, 0), QgsPointXY(0, 400)]
        good = [QgsPointXY(500000 + p.x(), 4600000 + p.y()) for p in page]
        self.assertLess(max(placing.fit(page, good)[1]), 1e-3)
        good[2] = QgsPointXY(500060, 4600400)
        self.assertGreater(max(placing.fit(page, good)[1]), 10)

    def test_same_spot_twice_is_refused(self):
        spot = QgsPointXY(5, 5)
        self.assertIsNone(placing.fit([spot, spot], [QgsPointXY(1, 1), QgsPointXY(2, 2)])[0])
        self.assertIsNone(placing.fit([QgsPointXY(1, 1), QgsPointXY(2, 2)], [spot, spot])[0])

    def test_layers_land_on_the_map(self):
        page = [QgsPointXY(0, 0), QgsPointXY(600, 0)]
        transformer, _ = placing.fit(page, [QgsPointXY(500000, 4600000), QgsPointXY(500600, 4600000)])
        layers = placing.make_layers(self.read(), UTM, transformer)
        self.assertEqual(["(no layer)", "Pads (lines)", "Pads (areas)", "Roads"], [layer.name() for layer in layers])
        roads = layers[3]
        self.assertEqual(2, roads.featureCount())
        self.assertEqual("EPSG:26917", roads.crs().authid())
        self.assertAlmostEqual(500550, roads.extent().xMaximum(), 2)
        self.assertAlmostEqual(4600050, roads.extent().yMinimum(), 2)

    def test_plain_plan_has_no_stored_location(self):
        self.assertIsNone(placing.stored_location(self.pdf, 1, 2, 600, 400))

    def test_degrees_are_never_used_for_a_fit(self):
        degrees, web = QgsCoordinateReferenceSystem("EPSG:4326"), QgsCoordinateReferenceSystem("EPSG:3857")
        for crs, x, y, expected in [
            (degrees, -81, 41.8, "EPSG:32617"),
            (degrees, 151.2, -33.9, "EPSG:32756"),
            (degrees, 180, 10, "EPSG:32660"),
            (web, -9016879, 5130000, "EPSG:32617"),
            (UTM, 500000, 4600000, "EPSG:26917"),
        ]:
            self.assertEqual(expected, placing.working_crs(crs, QgsPointXY(x, y)).authid())
