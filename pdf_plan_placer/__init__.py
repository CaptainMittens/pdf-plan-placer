"""PDF Plan Placer: put the lines of a PDF plan on the map."""


def classFactory(iface):
    """QGIS calls this function to start the plugin."""
    from .plugin import PdfPlanPlacer

    return PdfPlanPlacer(iface)
