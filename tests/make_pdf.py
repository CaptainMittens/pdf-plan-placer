"""Make a small plan for the tests, so no client file is ever necessary."""

import pymupdf


def make_plan(path, rotation=0):
    doc = pymupdf.open()
    page = doc.new_page(width=600, height=400)
    roads, pads = doc.add_ocg("Roads"), doc.add_ocg("Pads")
    draw = page.new_shape()
    draw.draw_polyline([(50, 350), (550, 350), (550, 50)])
    draw.finish(color=(1, 0, 0), width=2, closePath=False, oc=roads)
    draw.draw_bezier((100, 100), (150, 50), (250, 50), (300, 100))
    draw.finish(color=(0, 0, 1), closePath=False, oc=roads)
    draw.draw_rect((200, 150, 400, 300))
    draw.draw_rect((250, 200, 350, 250))
    draw.finish(color=None, fill=(0, 0.5, 0), even_odd=True, oc=pads)
    draw.draw_polyline([(60, 380), (90, 380), (60, 380)])
    draw.finish(color=(1, 0, 1), fill=(1, 0, 1), oc=pads)
    draw.commit()
    page.draw_line((10, 10), (20, 10))
    page.set_rotation(rotation)
    doc.new_page()
    doc.save(path)
