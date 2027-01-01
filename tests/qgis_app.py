"""Start QGIS once for all test files. QGIS does not allow two starts in one run."""

from qgis.core import QgsApplication

APP = QgsApplication([], True)
APP.initQgis()
