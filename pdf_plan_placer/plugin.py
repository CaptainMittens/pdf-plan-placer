"""The menu entry of PDF Plan Placer."""

from pathlib import Path

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QAction, QMessageBox

TITLE = "PDF Plan Placer"
NEEDS_PYMUPDF = (
    "This plugin needs PyMuPDF, a free library that reads PDF files.\n\n"
    "1. Open Plugins → Manage and Install Plugins, and install QPIP.\n"
    "2. Open Plugins → QPIP → Run dependencies check now, and click OK.\n"
    "3. Open this plugin again.\n\n"
    "Details: {error}"
)


class PdfPlanPlacer:
    """Add one button and one panel to QGIS, and remove both on unload."""

    def __init__(self, iface):
        self.iface = iface
        self.action = None
        self.panel = None

    def initGui(self):
        self.action = QAction(QIcon(str(Path(__file__).with_name("icon.png"))), f"{TITLE}…", self.iface.mainWindow())
        self.action.triggered.connect(self.open)
        self.iface.addPluginToVectorMenu(TITLE, self.action)
        self.iface.addVectorToolBarIcon(self.action)

    def unload(self):
        self.iface.removePluginVectorMenu(TITLE, self.action)
        self.iface.removeVectorToolBarIcon(self.action)
        self.action.deleteLater()
        if self.panel:
            self.panel.close()
            self.iface.removeDockWidget(self.panel)
            self.panel.deleteLater()
            self.panel = None

    def open(self):
        """Show the panel. Explain what to install when PyMuPDF is missing."""
        try:
            import pymupdf  # noqa: F401
        except ImportError as error:
            QMessageBox.information(self.iface.mainWindow(), TITLE, NEEDS_PYMUPDF.format(error=error))
            return
        if self.panel is None:
            from .panel import PlanPanel

            self.panel = PlanPanel(self.iface.mapCanvas(), self.iface.mainWindow())
            self.iface.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.panel)
        self.panel.show()
        self.panel.raise_()
