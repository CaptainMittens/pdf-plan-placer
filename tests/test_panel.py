"""Use the panel as a person does: pick, click, add."""

import os
import tempfile
import unittest

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsPointXY,
    QgsProject,
    QgsRectangle,
    QgsVectorLayer,
)
from qgis.gui import QgsMapCanvas, QgsMapToolPan
from qgis.PyQt.QtCore import Qt

from pdf_plan_placer.panel import PICK_MAP, PlanPanel
from tests import qgis_app  # noqa: F401
from tests.make_pdf import make_plan

UTM = QgsCoordinateReferenceSystem("EPSG:26917")
# The plan is 600 x 400 points. Here 1 point is 2 m, and the plan is not turned.
SPOTS = [(50, 50), (550, 50), (550, 350)]
ROADS = QgsRectangle(500100, 4600100, 501100, 4600700)


def on_map(x, y):
    return QgsPointXY(500000 + 2 * x, 4600000 + 2 * y)


class Panel(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.pdf = os.path.join(self.folder.name, "plan.pdf")
        make_plan(self.pdf)
        QgsProject.instance().clear()
        self.canvas = QgsMapCanvas()
        self.use_system(UTM)
        self.pan = QgsMapToolPan(self.canvas)
        self.canvas.setMapTool(self.pan)
        self.panel = PlanPanel(self.canvas)
        self.panel.plan.resize(600, 400)
        self.panel.open_pdf(self.pdf)

    def use_system(self, crs):
        QgsProject.instance().setCrs(crs)
        self.canvas.setDestinationCrs(crs)

    def click(self, plan_spot, map_spot=None):
        self.panel.click_plan(QgsPointXY(*plan_spot))
        self.assertIn(PICK_MAP, self.panel.status.text())
        self.assertIs(self.panel.map_tool, self.canvas.mapTool())
        self.panel.click_map(map_spot or on_map(*plan_spot))
        self.assertIs(self.pan, self.canvas.mapTool())

    def added(self):
        group = QgsProject.instance().layerTreeRoot().children()[0]
        self.assertEqual("plan page 1", group.name())
        return {node.layer().name(): node.layer() for node in group.children()}

    def assert_box(self, expected, box, off=0.01):
        for side in ("xMinimum", "yMinimum", "xMaximum", "yMaximum"):
            self.assertAlmostEqual(getattr(expected, side)(), getattr(box, side)(), delta=off)

    def test_match_spots_and_add(self):
        self.assertFalse(self.panel.add.isEnabled())
        for spot in SPOTS:
            self.click(spot)
        self.assertIn("1: 0.0 m", self.panel.status.text())
        self.panel.add_to_project()
        layers = self.added()
        self.assertEqual({"(no layer)", "Pads (lines)", "Pads (areas)", "Roads"}, set(layers))
        self.assert_box(ROADS, layers["Roads"].extent())

    def test_click_near_a_corner_uses_the_corner(self):
        self.panel.click_plan(QgsPointXY(552, 51))
        self.assertEqual((550, 50), tuple(round(v, 3) for v in self.panel.page_points[0]))

    def test_project_in_degrees_keeps_the_shape(self):
        degrees = QgsCoordinateReferenceSystem("EPSG:4326")
        self.use_system(degrees)
        turn = QgsCoordinateTransform(UTM, degrees, QgsProject.instance())
        for spot in SPOTS:
            self.click(spot, turn.transform(on_map(*spot)))
        self.panel.add_to_project()
        roads = self.added()["Roads"]
        back = QgsCoordinateTransform(roads.crs(), UTM, QgsProject.instance())
        self.assert_box(ROADS, back.transformBoundingBox(roads.extent()), 1)

    def test_bad_spot_shows_its_miss_on_the_ground(self):
        for spot in SPOTS[:2]:
            self.click(spot)
        self.assertIn("3rd spot", self.panel.status.text())
        self.click(SPOTS[2], QgsPointXY(501100, 4600900))
        self.assertGreater(max(self.panel.placement()[2]), 50)
        self.panel.remove_spot()
        self.assertEqual(2, len(self.panel.map_points))
        self.assertEqual(4, len(self.panel.markers))

    def test_same_spot_twice_is_refused(self):
        self.click(SPOTS[0])
        self.click(SPOTS[0])
        self.assertFalse(self.panel.add.isEnabled())
        self.assertIn("one place", self.panel.status.text())

    def test_unchecked_layer_stays_out(self):
        for spot in SPOTS:
            self.click(spot)
        self.panel.check_all(False)
        self.assertFalse(self.panel.add.isEnabled())
        for row in range(self.panel.names.count()):
            if self.panel.names.item(row).data(Qt.ItemDataRole.UserRole) == "Roads":
                self.panel.names.item(row).setCheckState(Qt.CheckState.Checked)
        self.panel.add_to_project()
        self.assertEqual(["Roads"], list(self.added()))

    def test_save_and_never_overwrite(self):
        for spot in SPOTS:
            self.click(spot)
        target = os.path.join(self.folder.name, "out")
        self.panel.save_to.setFilePath(target)
        self.panel.add_to_project()
        layers = self.added()
        self.assertEqual({"(no layer)", "Pads (lines)", "Pads (areas)", "Roads"}, set(layers))
        saved = QgsVectorLayer(layers["Roads"].source(), "r", "ogr")
        self.assertEqual(2, saved.featureCount())
        self.assert_box(ROADS, saved.extent())
        self.assertEqual("ogr", layers["Roads"].providerType())
        self.panel.add_to_project()
        self.assertIn("That file exists", self.panel.status.text())
        self.assertEqual(1, len(QgsProject.instance().layerTreeRoot().children()))

    def test_empty_page_clears_the_old_spots(self):
        self.click(SPOTS[0])
        self.panel.page.setValue(2)
        self.assertIn("no drawn lines", self.panel.status.text())
        self.assertEqual(([], []), (self.panel.page_points, self.panel.markers))

    def test_broken_file_gives_a_message(self):
        bad = os.path.join(self.folder.name, "bad.pdf")
        with open(bad, "w") as out:
            out.write("not a pdf")
        self.panel.open_pdf(bad)
        self.assertIn("could not open", self.panel.status.text())

    def test_close_cleans_the_map(self):
        self.click(SPOTS[0])
        self.panel.click_plan(QgsPointXY(*SPOTS[1]))
        self.panel.close()
        self.assertEqual([], self.panel.markers)
        self.assertIs(self.pan, self.canvas.mapTool())

    def test_stored_location_needs_no_spots(self):
        page = [QgsPointXY(0, 0), QgsPointXY(600, 0), QgsPointXY(600, 400), QgsPointXY(0, 400)]
        self.panel.stored = (page, [on_map(p.x(), p.y()) for p in page], UTM)
        self.panel.use_stored.setChecked(True)
        self.assertTrue(self.panel.add.isEnabled())
        self.panel.click_plan(QgsPointXY(50, 50))
        self.assertEqual([], self.panel.page_points)
        self.panel.add_to_project()
        self.assert_box(ROADS, self.added()["Roads"].extent())
