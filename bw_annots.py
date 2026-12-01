# -*- coding: utf-8 -*-
"""Anmerkungen auswählen, verschieben, in der Größe ändern und löschen."""

import re

import fitz
from PySide6.QtCore import Qt, QRectF, QPointF
from PySide6.QtGui import QColor, QPen
from PySide6.QtWidgets import QGraphicsRectItem

from bw_base import fitz_to_qrect

# Textmarkierungen gehören zum Text darunter und bleiben deshalb an ihrem Platz.
TEXT_MARKUP = ("Highlight", "Underline", "StrikeOut", "Squiggly")
FIXED_SIZE = ("Text", "FileAttachment", "Sound")
# Diese Arten zeichnet MuPDF nach einer Größenänderung neu; alle anderen werden nur skaliert.
REDRAW = ("Square", "Circle", "Ink", "Line", "Polygon", "PolyLine", "FreeText")

KINDS = {"Text": "Notiz", "FreeText": "Textfeld", "Highlight": "Markierung", "Underline": "Unterstreichung",
         "StrikeOut": "Durchstreichung", "Squiggly": "Wellenlinie", "Square": "Rechteck", "Circle": "Ellipse",
         "Ink": "Freihand", "Line": "Linie/Pfeil", "Polygon": "Vieleck", "PolyLine": "Linienzug",
         "Stamp": "Stempel", "FileAttachment": "Dateianhang", "Redact": "Schwärzungsvormerkung",
         "Caret": "Einfügemarke"}

NUM = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)")


def _numbers(doc, xref, key):
    kind, val = doc.xref_get_key(xref, key)
    return [float(x) for x in NUM.findall(val)] if kind == "array" else []


def _raw(nums):
    return "[%s]" % " ".join("%.4f" % n for n in nums)


def change_rect(doc, page, xref, old, new, resized):
    """Passt Rechteck und Punktlisten einer Anmerkung an (old/new: ungedrehte Seitenkoordinaten).

    Gerechnet wird nur mit Unterschieden direkt auf den Rohdaten, damit Seitendrehung und
    Zuschnitt keine Rolle spielen. Beim reinen Verschieben bleibt die Darstellung unangetastet.
    """
    a = next((x for x in page.annots() if x.xref == xref), None)
    if a is None:
        return
    kind = a.type[1]
    r = _numbers(doc, xref, "Rect")
    r = [min(r[0], r[2]), min(r[1], r[3]), max(r[0], r[2]), max(r[1], r[3])]
    redraw = resized and kind in REDRAW
    arrays = {k: v for k, v in ((k, _numbers(doc, xref, k)) for k in ("L", "Vertices", "CL")) if v}
    t, val = doc.xref_get_key(xref, "InkList")
    strokes = [[float(x) for x in NUM.findall(p)] for p in re.findall(r"\[([^\[\]]*)\]", val)] if t == "array" else []
    flat = [v for nums in list(arrays.values()) + strokes for v in nums]

    dx0, dx1, dy0, dy1 = new.x0 - old.x0, new.x1 - old.x1, old.y1 - new.y1, old.y0 - new.y0
    # Punkte über ihren eigenen Umriss umrechnen: der Rand für Strichstärke/Pfeilspitze wächst nicht mit
    b = [min(flat[::2]), min(flat[1::2]), max(flat[::2]), max(flat[1::2])] if flat else r
    bw, bh = b[2] - b[0], b[3] - b[1]
    sx = max(1, bw + dx1 - dx0) / bw if bw >= 0.5 else 1
    sy = max(1, bh + dy1 - dy0) / bh if bh >= 0.5 else 1

    def points(nums):
        return [b[0] + dx0 + (v - b[0]) * sx if k % 2 == 0 else b[1] + dy0 + (v - b[1]) * sy
                for k, v in enumerate(nums)]

    for key, nums in arrays.items():
        doc.xref_set_key(xref, key, _raw(points(nums)))
    if strokes:
        doc.xref_set_key(xref, "InkList", "[%s]" % "".join(_raw(points(s)) for s in strokes if s))
    n = [r[0] + dx0, r[1] + dy0, r[2] + dx1, r[3] + dy1]
    n[2], n[3] = max(n[2], n[0] + 1), max(n[3], n[1] + 1)
    doc.xref_set_key(xref, "Rect", _raw(n))
    if redraw:
        a.update()


class SelectionBox(QGraphicsRectItem):
    """Rahmen mit Anfassern um die ausgewählte Anmerkung."""

    def __init__(self, rect, parent, resizable, movable):
        super().__init__(rect, parent)
        self.resizable = resizable
        self.movable = movable
        pen = QPen(QColor(0, 120, 255), 0, Qt.DashLine)
        pen.setWidthF(1.4)
        pen.setCosmetic(True)
        self.setPen(pen)
        self.setZValue(10)

    def spots(self):
        r = self.rect()
        if not self.resizable:
            return {}
        x, y = (r.left(), r.center().x(), r.right()), (r.top(), r.center().y(), r.bottom())
        return {(i, j): QPointF(x[i], y[j]) for i in range(3) for j in range(3) if (i, j) != (1, 1)}

    def handle_at(self, p, tol):
        best = None
        for key, q in self.spots().items():
            d = max(abs(p.x() - q.x()), abs(p.y() - q.y()))
            if d <= tol and (best is None or d < best[0]):
                best = (d, key)
        return best[1] if best else None

    def boundingRect(self):
        return self.rect().adjusted(-20, -20, 20, 20)

    def paint(self, painter, option, widget=None):
        painter.setPen(self.pen())
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(self.rect())
        s = 3.5 / max(0.05, abs(painter.worldTransform().m11()) or 1)
        painter.setPen(QPen(QColor(0, 120, 255), 0))
        painter.setBrush(Qt.white)
        for q in self.spots().values():
            painter.drawRect(QRectF(q.x() - s, q.y() - s, 2 * s, 2 * s))


CURSORS = {(0, 0): Qt.SizeFDiagCursor, (2, 2): Qt.SizeFDiagCursor, (2, 0): Qt.SizeBDiagCursor,
           (0, 2): Qt.SizeBDiagCursor, (1, 0): Qt.SizeVerCursor, (1, 2): Qt.SizeVerCursor,
           (0, 1): Qt.SizeHorCursor, (2, 1): Qt.SizeHorCursor}


class AnnotMixin:
    """Auswahl im Werkzeug „Auswählen“ (Anmerkungen) bzw. „Felder anordnen“ (Formularfelder)."""

    def selected_annot(self):
        return self.annot_sel

    def deselect_annot(self):
        box, self.annot_box = self.annot_box, None
        self.annot_sel = None
        if box is not None:
            try:
                if box.scene():
                    box.scene().removeItem(box)
            except RuntimeError:
                pass  # Szene wurde schon neu aufgebaut
        if hasattr(self, "a_del_annot"):
            self.a_del_annot.setEnabled(False)

    def _find_object(self, page, xref):
        a = next((x for x in page.annots() if x.xref == xref), None)
        if a is not None:
            return a, False
        return next((x for x in page.widgets() if x.xref == xref), None), True

    def select_annot(self, i, xref):
        self.deselect_annot()
        if not (0 <= i < len(self.page_items)):
            return
        page = self.doc[i]
        a, is_field = self._find_object(page, xref)
        if a is None:
            return
        kind = "Widget" if is_field else a.type[1]
        movable = kind not in TEXT_MARKUP
        r = self.to_disp_rect(page, a.rect)
        self.annot_sel = (i, xref)
        self.annot_box = SelectionBox(r, self.page_items[i], movable and kind not in FIXED_SIZE, movable)
        self.a_del_annot.setEnabled(True)
        what = "Formularfeld" if is_field else KINDS.get(kind, "Anmerkung")
        hint = "ziehen zum Verschieben, Entf zum Löschen" if movable else "Entf zum Löschen"
        self.statusBar().showMessage("%s ausgewählt – %s" % (what, hint), 4000)

    def object_at(self, i, lp):
        """xref der obersten Anmerkung bzw. des Feldes unter dem Punkt (je nach Werkzeug)."""
        page = self.doc[i]
        up = self.to_unrot_pt(page, lp)
        items = page.widgets() if self.tool == "field_edit" else page.annots()
        hit = None
        for a in items:
            if (fitz.Rect(a.rect) + (-3, -3, 3, 3)).contains(up):
                hit = (a.xref, "Widget" if self.tool == "field_edit" else a.type[1])
        return hit

    def annot_press(self, item, lp):
        """True, wenn der Klick eine Anmerkung verschiebt/vergrößert statt Text auszuwählen."""
        i = item.index
        tol = 6 / max(self.zoom, 0.05)
        if self.annot_sel and self.annot_sel[0] == i and self.annot_box is not None:
            h = self.annot_box.handle_at(lp, tol)
            if h or (self.annot_box.movable and self.annot_box.rect().contains(lp)
                     and (self.object_at(i, lp) or (0,))[0] == self.annot_sel[1]):
                self.drag = {"item": item, "start": lp, "tool": "annot", "temp": None, "w0": None,
                             "handle": h, "rect": QRectF(self.annot_box.rect())}
                return True
        hit = self.object_at(i, lp)
        if hit is None:
            self.deselect_annot()
            return self.tool == "field_edit"
        if hit[1] in TEXT_MARKUP:
            # ein Klick wählt die Markierung, Ziehen wählt weiterhin den Text darunter
            self.deselect_annot()
            self.drag = {"item": item, "start": lp, "tool": "select", "temp": None,
                         "w0": self.word_index_at(i, lp), "click_annot": hit[0]}
            self.clear_selection()
            return True
        self.clear_selection()
        self.select_annot(i, hit[0])
        self.drag = {"item": item, "start": lp, "tool": "annot", "temp": None, "w0": None,
                     "handle": None, "rect": QRectF(self.annot_box.rect())}
        return True

    def annot_drag_rect(self, d, lp):
        r = QRectF(d["rect"])
        it = d["item"]
        dx, dy = lp.x() - d["start"].x(), lp.y() - d["start"].y()
        h = d["handle"]
        if h is None:
            dx = max(-r.left(), min(dx, it.w - r.right())) if r.width() < it.w else 0
            dy = max(-r.top(), min(dy, it.h - r.bottom())) if r.height() < it.h else 0
            return r.translated(dx, dy)
        small = 6
        if h[0] == 0:
            r.setLeft(min(r.left() + dx, r.right() - small))
        elif h[0] == 2:
            r.setRight(max(r.right() + dx, r.left() + small))
        if h[1] == 0:
            r.setTop(min(r.top() + dy, r.bottom() - small))
        elif h[1] == 2:
            r.setBottom(max(r.bottom() + dy, r.top() + small))
        return r

    def annot_drag_end(self, d, lp):
        new = self.annot_drag_rect(d, lp)
        old = d["rect"]
        moved = abs(new.x() - old.x()) + abs(new.y() - old.y()) + abs(new.right() - old.right()) \
            + abs(new.bottom() - old.bottom())
        if moved < 1.5 or not self.annot_sel:
            if self.annot_box is not None:
                self.annot_box.setRect(old)
            return
        i, xref = self.annot_sel
        self.apply_annot_rect(i, xref, old, new, d["handle"] is not None)

    def apply_annot_rect(self, i, xref, old, new, resized):
        self.checkpoint(light=True)
        page = self.doc[i]
        a, is_field = self._find_object(page, xref)
        if a is not None:
            if is_field:
                a.rect = self.to_unrot_rect(page, new)
                a.update()
            else:
                change_rect(self.doc, page, xref, self.to_unrot_rect(page, old),
                            self.to_unrot_rect(page, new), resized)
        self.refresh_page(i)
        self.select_annot(i, xref)

    def delete_selected_annot(self):
        if not self.annot_sel:
            return
        i, xref = self.annot_sel
        self.deselect_annot()
        page = self.doc[i]
        a, is_field = self._find_object(page, xref)
        if a is None:
            return
        if is_field:
            self.delete_field(i, xref)
        else:
            self.delete_annot_xref(i, xref)

    def update_hover_cursor(self, sp):
        """Mauszeiger über Anfassern, Anmerkungen und Links anpassen."""
        if self.tool not in ("select", "field_edit", "hand") or self.drag:
            return
        it = self.page_at(sp)
        base = {"select": Qt.IBeamCursor, "hand": Qt.OpenHandCursor}.get(self.tool, Qt.ArrowCursor)
        cur = base
        if it is not None:
            lp = it.mapFromScene(sp)
            if self.annot_box is not None and self.annot_sel and self.annot_sel[0] == it.index:
                h = self.annot_box.handle_at(lp, 6 / max(self.zoom, 0.05))
                if h:
                    cur = CURSORS[h]
                elif self.annot_box.movable and self.annot_box.rect().contains(lp):
                    cur = Qt.SizeAllCursor
            if cur == base and self.tool != "field_edit" and self.link_at(it.index, lp):
                cur = Qt.PointingHandCursor
        vp = self.view.viewport()
        if vp.cursor().shape() != cur:
            vp.setCursor(cur)
