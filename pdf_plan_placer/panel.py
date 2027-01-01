"""The panel: pick a PDF, match spots with the map, add the plan to the project.

Steps for the user:
1. Pick a PDF and a page. The panel draws the page.
2. Keep the location that the PDF stores, or click matching spots: first on
   the plan, then on the map.
3. Add the checked layers to the project.
"""

import re
from pathlib import Path

from qgis.core import (
    Qgis,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsDistanceArea,
    QgsPointXY,
    QgsProject,
    QgsSnappingConfig,
    QgsVectorFileWriter,
    QgsVectorLayer,
)
from qgis.gui import (
    QgsDockWidget,
    QgsFileWidget,
    QgsMapCanvas,
    QgsMapCanvasSnappingUtils,
    QgsMapToolEmitPoint,
    QgsVertexMarker,
)
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QColor, QGuiApplication
from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSpinBox,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from .placing import fit, make_layers, stored_location, working_crs
from .reader import page_count, read_page

PICK_PLAN = "Click a spot on the plan that you can also find on the map."
PICK_MAP = "Now click the same spot on the map."


class PlanPanel(QgsDockWidget):
    def __init__(self, map_canvas: QgsMapCanvas, parent=None):
        super().__init__("PDF Plan Placer", parent)
        self.setObjectName("PdfPlanPlacer")
        self.map_canvas = map_canvas
        self.path = ""
        self.shapes = []
        self.preview = {}
        self.stored = None
        self.crs = QgsCoordinateReferenceSystem()
        self.page_points, self.map_points, self.markers = [], [], []
        self.old_tool = None
        self._build()
        self._refresh()

    def _build(self):
        self.file = QgsFileWidget()
        self.file.setFilter("PDF files (*.pdf *.PDF)")
        self.file.setDialogTitle("Pick a PDF plan")
        self.file.fileChanged.connect(self.open_pdf)
        self.page = QSpinBox()
        self.page.setPrefix("Page ")
        self.page.setKeyboardTracking(False)
        self.page.setEnabled(False)
        self.page.valueChanged.connect(self.load_page)
        top = QHBoxLayout()
        top.addWidget(self.file, 1)
        top.addWidget(self.page)

        self.plan = QgsMapCanvas()
        self.plan.setCanvasColor(QColor("white"))
        self.plan.setMinimumSize(280, 220)
        self.plan_tool = QgsMapToolEmitPoint(self.plan)
        self.plan_tool.canvasClicked.connect(self.click_plan)
        self.plan.setMapTool(self.plan_tool)
        snapping = QgsSnappingConfig()
        snapping.setEnabled(True)
        snapping.setMode(Qgis.SnappingMode.AllLayers)
        snapping.setTypeFlag(Qgis.SnappingType.Vertex)
        snapping.setTolerance(10)
        snapping.setUnits(Qgis.MapToolUnit.Pixels)
        self.plan_snapping = QgsMapCanvasSnappingUtils(self.plan, self)
        self.plan_snapping.setConfig(snapping)
        self.plan.setSnappingUtils(self.plan_snapping)
        self.map_tool = QgsMapToolEmitPoint(self.map_canvas)
        self.map_tool.canvasClicked.connect(self.click_map)

        self.names = QListWidget()
        self.names.itemChanged.connect(self.show_checked)
        everything, nothing = QPushButton("Check all"), QPushButton("Check none")
        everything.clicked.connect(lambda: self.check_all(True))
        nothing.clicked.connect(lambda: self.check_all(False))
        checks = QHBoxLayout()
        checks.addWidget(everything)
        checks.addWidget(nothing)
        lower = QWidget()
        column = QVBoxLayout(lower)
        column.setContentsMargins(0, 0, 0, 0)
        column.addWidget(QLabel("Layers to add:"))
        column.addWidget(self.names)
        column.addLayout(checks)
        split = QSplitter(Qt.Orientation.Vertical)
        split.addWidget(self.plan)
        split.addWidget(lower)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 1)

        self.use_stored = QCheckBox("Use the location stored in this PDF")
        self.use_stored.toggled.connect(self._refresh)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.undo = QPushButton("Remove last spot")
        self.undo.clicked.connect(self.remove_spot)
        self.save_to = QgsFileWidget()
        self.save_to.setStorageMode(QgsFileWidget.StorageMode.SaveFile)
        self.save_to.setFilter("GeoPackage (*.gpkg)")
        self.save_to.setConfirmOverwrite(False)
        self.save_to.lineEdit().setPlaceholderText("New GeoPackage file (empty = temporary layers)")
        self.add = QPushButton("Add to project")
        self.add.clicked.connect(self.add_to_project)
        buttons = QHBoxLayout()
        buttons.addWidget(self.undo)
        buttons.addWidget(self.add, 1)

        body = QWidget()
        rows = QVBoxLayout(body)
        rows.addLayout(top)
        rows.addWidget(split, 1)
        rows.addWidget(self.use_stored)
        rows.addWidget(self.status)
        rows.addWidget(self.save_to)
        rows.addLayout(buttons)
        self.setWidget(body)

    # --- the PDF ---

    def open_pdf(self, path: str):
        """Read the page count, then load page 1."""
        self._clear_page()
        self.path = ""
        self.page.setEnabled(False)
        if not path:
            return self._refresh()
        try:
            pages = page_count(path)
        except (RuntimeError, ValueError, OSError) as error:
            return self.status.setText(f"QGIS could not open this PDF: {error}")
        self.path = path
        self.page.blockSignals(True)
        self.page.setRange(1, max(pages, 1))
        self.page.setValue(1)
        self.page.blockSignals(False)
        self.page.setSuffix(f" of {pages}")
        self.page.setEnabled(pages > 1)
        self.load_page(1)

    def load_page(self, number: int):
        """Read one page, draw it and list its layers. Old spots belong to the old page."""
        self._clear_page()
        QGuiApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self.shapes, width, height = read_page(self.path, number)
            if self.shapes:
                self.stored = stored_location(self.path, number, self.page.maximum(), width, height)
        except (RuntimeError, ValueError, OSError) as error:
            self._clear_page()
            return self.status.setText(f"QGIS could not read this page: {error}")
        finally:
            QGuiApplication.restoreOverrideCursor()
        by_name = {}
        for shape in self.shapes:
            by_name.setdefault(shape.layer, []).append(shape)
        self.names.blockSignals(True)
        for name in sorted(by_name):
            self.preview[name] = make_layers(by_name[name], QgsCoordinateReferenceSystem())
            item = QListWidgetItem(f"{name}  ({len(by_name[name])})")
            item.setData(Qt.ItemDataRole.UserRole, name)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked)
            self.names.addItem(item)
        self.names.blockSignals(False)
        self.use_stored.setChecked(self.stored is not None)
        self.show_checked()
        self.plan.zoomToFullExtent()

    def _clear_page(self):
        while self.page_points:
            self.remove_spot()
        self.shapes, self.stored = [], None
        self.plan.setLayers([])
        self.preview = {}
        self.names.clear()
        self.use_stored.setChecked(False)
        self.plan.refresh()

    def checked(self) -> set:
        items = (self.names.item(row) for row in range(self.names.count()))
        return {i.data(Qt.ItemDataRole.UserRole) for i in items if i.checkState() == Qt.CheckState.Checked}

    def check_all(self, on: bool):
        self.names.blockSignals(True)
        for row in range(self.names.count()):
            self.names.item(row).setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
        self.names.blockSignals(False)
        self.show_checked()

    def show_checked(self):
        checked = self.checked()
        self.plan.setLayers([layer for name, layers in self.preview.items() if name in checked for layer in layers])
        self._refresh()

    # --- the spots ---

    def click_plan(self, point: QgsPointXY, _button=None):
        """Keep a plan spot, then wait for the map click. A second plan click moves the spot."""
        if not self.shapes or (self.stored and self.use_stored.isChecked()):
            return
        if not self.map_canvas.mapSettings().destinationCrs().isValid():
            return self.status.setText("Set a coordinate system for the project first.")
        if len(self.page_points) > len(self.map_points):
            self.remove_spot()
        match = self.plan.snappingUtils().snapToMap(point)
        point = match.point() if match.isValid() else point
        self.page_points.append(point)
        self._mark(self.plan, point)
        if self.map_canvas.mapTool() != self.map_tool:
            self.old_tool = self.map_canvas.mapTool()
        self.map_canvas.setMapTool(self.map_tool)
        self._refresh()

    def click_map(self, point: QgsPointXY, _button=None):
        """Finish the pair. All pairs use one flat coordinate system, set by the first pair."""
        if len(self.page_points) == len(self.map_points):
            return
        snapping = self.map_canvas.snappingUtils()
        match = snapping.snapToMap(point) if snapping else None
        point = match.point() if match and match.isValid() else point
        project_crs = self.map_canvas.mapSettings().destinationCrs()
        if not self.map_points:
            self.crs = working_crs(project_crs, point)
        self.map_points.append(QgsCoordinateTransform(project_crs, self.crs, QgsProject.instance()).transform(point))
        self._mark(self.map_canvas, point)
        self._give_tool_back()
        self._refresh()

    def remove_spot(self):
        """Remove the last pair, or the plan spot that still waits for its map click."""
        waiting = len(self.page_points) > len(self.map_points)
        if not self.page_points:
            return
        self.page_points.pop()
        if not waiting:
            self.map_points.pop()
        for _ in range(1 if waiting else 2):
            canvas, marker = self.markers.pop()
            canvas.scene().removeItem(marker)
        self._give_tool_back()
        self._refresh()

    def _mark(self, canvas: QgsMapCanvas, point: QgsPointXY):
        marker = QgsVertexMarker(canvas)
        marker.setCenter(point)
        marker.setColor(QColor("#d81b60"))
        marker.setIconSize(14)
        marker.setPenWidth(3)
        self.markers.append((canvas, marker))

    def _give_tool_back(self):
        if self.map_canvas.mapTool() == self.map_tool:
            self.map_canvas.unsetMapTool(self.map_tool)
            if self.old_tool:
                self.map_canvas.setMapTool(self.old_tool)

    def placement(self):
        """Return the transformer, its system and the misses in meters. No transformer = not ready."""
        if self.stored and self.use_stored.isChecked():
            page, places, crs = self.stored
            return fit(page, places, keep_shape=False)[0], crs, []
        count = len(self.map_points)
        if count < 2:
            return None, self.crs, []
        transformer, misses = fit(self.page_points[:count], self.map_points)
        ruler = QgsDistanceArea()
        ruler.setSourceCrs(self.crs, QgsProject.instance().transformContext())
        ruler.setEllipsoid(self.crs.ellipsoidAcronym())
        # A map unit is not always a meter on the ground, so measure one.
        meters = [m * ruler.measureLine(p, QgsPointXY(p.x() + 1, p.y())) for p, m in zip(self.map_points, misses)]
        return transformer, self.crs, meters

    def _refresh(self):
        """Say what to do next, and allow only the buttons that work now."""
        self.use_stored.setVisible(self.stored is not None)
        self.undo.setEnabled(bool(self.page_points))
        transformer, _crs, misses = self.placement()
        self.add.setEnabled(transformer is not None and bool(self.checked()))
        if not self.path:
            text = "Pick a PDF plan."
        elif not self.shapes:
            text = "This page has no drawn lines. It is probably a scan, and this plugin cannot read scans."
        elif self.stored and self.use_stored.isChecked():
            text = "This PDF stores its location. Click “Add to project”."
        elif len(self.page_points) > len(self.map_points):
            text = PICK_MAP
        elif len(self.map_points) < 2:
            text = f"{PICK_PLAN} Spots: {len(self.map_points)} of 2 or more."
        elif transformer is None:
            text = "These spots are all in one place. Remove the last spot and pick one far away."
        elif len(self.map_points) == 2:
            text = "Ready. Add a 3rd spot to check the fit: 2 spots always match."
        else:
            listed = ", ".join(f"{n}: {m:.1f} m ({m / 0.3048:.0f} ft)" for n, m in enumerate(misses, 1))
            text = f"Ready. Miss at each spot: {listed}. Remove a spot that misses by much more than the others."
        self.status.setText(text)

    # --- the result ---

    def add_to_project(self):
        """Move the checked layers to the map, save them when asked, and add them as one group."""
        transformer, crs, _misses = self.placement()
        target = self.save_to.filePath().strip()
        if target and not target.lower().endswith(".gpkg"):
            target += ".gpkg"
        if target and Path(target).exists():
            return self.status.setText("That file exists. Pick a new file name, so that no data is lost.")
        checked = self.checked()
        QGuiApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            layers = make_layers([s for s in self.shapes if s.layer in checked], crs, transformer)
            if target:
                layers = [self._save(layer, target, number) for number, layer in enumerate(layers, 1)]
        except (RuntimeError, ValueError, OSError) as error:
            return self.status.setText(f"QGIS could not add the plan: {error}")
        finally:
            QGuiApplication.restoreOverrideCursor()
        title = Path(self.path).stem + (f" page {self.page.value()}" if self.page.maximum() > 1 else "")
        project = QgsProject.instance()
        group = project.layerTreeRoot().insertGroup(0, title)
        for layer in layers:
            project.addMapLayer(layer, False)
            group.addLayer(layer)
        kept = f"saved in {Path(target).name}" if target else "temporary until you save them"
        self.status.setText(f"Added {len(layers)} layers, {kept}.")

    @staticmethod
    def _save(layer: QgsVectorLayer, target: str, number: int) -> QgsVectorLayer:
        # GeoPackage refuses some signs in table names. The number keeps each name unique.
        table = f"{re.sub(r'[^0-9A-Za-z]+', '_', layer.name()).strip('_')}_{number}"
        options = QgsVectorFileWriter.SaveVectorOptions()
        options.driverName = "GPKG"
        options.layerName = table
        if Path(target).exists():
            options.actionOnExistingFile = QgsVectorFileWriter.ActionOnExistingFile.CreateOrOverwriteLayer
        context = QgsProject.instance().transformContext()
        error, message, *_ = QgsVectorFileWriter.writeAsVectorFormatV3(layer, target, context, options)
        if error != QgsVectorFileWriter.WriterError.NoError:
            raise OSError(message)
        saved = QgsVectorLayer(f"{target}|layername={table}", layer.name(), "ogr")
        if not saved.isValid():
            raise OSError(f"The saved layer {layer.name()} does not open.")
        saved.setRenderer(layer.renderer().clone())
        return saved

    def closeEvent(self, event):
        """Take the spots off the map when the user closes the panel."""
        while self.page_points:
            self.remove_spot()
        super().closeEvent(event)
