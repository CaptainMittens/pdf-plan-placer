# PDF Plan Placer

A QGIS plugin. It puts the lines of a PDF plan on the map, in the right place, with their PDF layers and colors.

![A USGS map placed on the map of Madison, Ohio](docs/screenshot.webp)

## When to use it

QGIS opens many PDFs by itself when they hold both layers and a map location. Try that first: drag the PDF into QGIS.
Use this plugin when QGIS refuses the PDF, misses lines, or puts the plan in the wrong place. Plans from CAD programs often do that.

## How to use it

1. Open **Vector → PDF Plan Placer**.
2. Pick a PDF and a page.
3. Click a spot on the plan, then the same spot on the map. Do this for 2 or more spots, far apart.
4. Add a 3rd spot to check the fit. The panel shows the miss at each spot.
5. Uncheck the layers that you do not want.
6. Click **Add to project**. Name a GeoPackage file first if you want to keep the layers.

If the PDF stores a location, step 3 is not necessary.
Clicks jump to the nearest line corner on the plan. On the map, they follow your project's snapping settings.
To move the plan, hold the space bar or the middle mouse button. To zoom, use the wheel.

## What it does not do

- It does not read scans. A scan is a picture and has no lines.
- It does not keep text as text.
- It only moves, turns and scales a plan. It does not bend a plan that is out of scale.

## Coordinate system

The plan uses your project's system. If the project uses degrees or web map meters (EPSG:3857), the plan uses the local UTM zone, so that lengths are correct.

## Requirements

- QGIS 3.44 or 4. Tested with 3.44.14 and 4.0.3 on a Mac. Not yet tested on Windows or Linux.
- [PyMuPDF](https://pymupdf.readthedocs.io/). The QGIS plugin [QPIP](https://plugins.qgis.org/plugins/a00_qpip/) installs it.

The plugin works on your own computer. It sends nothing.

## For developers

Run the tests with the Python of QGIS: `python -m unittest discover -t . -s tests`.
Before a push, `scripts/pre-push-check.sh` runs these tests and the style and security checks.
Build the plugin file with `bash scripts/package.sh <contact email>`.

## License

GPL-2.0-or-later, see [LICENSE](pdf_plan_placer/LICENSE). PyMuPDF has its own license, AGPL-3.0, and is not part of this repository.
The picture shows public domain maps from the U.S. Geological Survey.
