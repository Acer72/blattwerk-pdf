# -*- coding: utf-8 -*-
"""Stempel, Bilder und Unterschrift als bewegliche Bild-Anmerkungen."""

import os
from datetime import date

import fitz
from PySide6.QtCore import Qt, QRectF, QByteArray, QBuffer, QIODevice
from PySide6.QtGui import QImage, QPainter, QPen, QColor, QFont, QFontMetricsF, QTransform, QPainterPath
from PySide6.QtWidgets import QInputDialog, QLineEdit

STAMPS = [("GENEHMIGT", "#1a7f37"), ("ENTWURF", "#b26a00"), ("VERTRAULICH", "#c62828"), ("BEZAHLT", "#1a7f37"),
          ("ERLEDIGT", "#1a7f37"), ("ABGELEHNT", "#c62828"), ("KOPIE", "#1f4e9c"), ("ORIGINAL", "#1f4e9c"),
          ("EINGEGANGEN {datum}", "#1f4e9c")]


def encode(img):
    """Fotos als JPEG (klein), alles mit Durchsichtigkeit als PNG."""
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    if img.hasAlphaChannel() or img.width() * img.height() < 250000:
        img.save(buf, "PNG")
    else:
        img.save(buf, "JPG", 92)
    buf.close()
    return bytes(ba)


def stamp_image(text, color):
    """Stempel als Bild: abgerundeter Rahmen, fette Großbuchstaben."""
    f = QFont("Helvetica")
    f.setPixelSize(96)
    f.setBold(True)
    m = QFontMetricsF(f)
    w, h = m.horizontalAdvance(text) + 110, m.height() + 56
    img = QImage(int(w), int(h), QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
    p.setPen(QPen(QColor(color), 10))
    p.drawRoundedRect(QRectF(8, 8, w - 16, h - 16), 22, 22)
    path = QPainterPath()
    path.addText((w - m.horizontalAdvance(text)) / 2, (h + m.ascent() - m.descent()) / 2, f, text)
    p.fillPath(path, QColor(color))
    p.end()
    return img


class StampMixin:
    def place_image_annot(self, i, rect, img, title=""):
        """Bild (QImage) als bewegliche Anmerkung in den Anzeige-Bereich rect setzen."""
        self.checkpoint()
        page = self.doc[i]
        if page.rotation:
            img = img.transformed(QTransform().rotate(-page.rotation))
        r = self.to_unrot_rect(page, rect)
        data = encode(img)
        try:
            a = page.add_stamp_annot(r, stamp=data)
            if title:
                a.set_info(content=title)
            xref = a.xref
        except Exception:
            # ältere PyMuPDF-Versionen kennen keine Bildstempel: fest in die Seite einfügen
            page.insert_image(r, stream=data)
            xref = None
        self.refresh_page(i)
        return xref

    def choose_stamp(self, text, color):
        if text is None:
            text, ok = QInputDialog.getText(self, "Eigener Stempel", "Text des Stempels:", QLineEdit.Normal, "")
            if not ok or not text.strip():
                return
            text = text.strip()[:60]
        self.stamp = (text.replace("{datum}", date.today().strftime("%d.%m.%Y")), color)
        self.set_tool("stamp")
        self.statusBar().showMessage("Auf die Seite klicken, um „%s“ zu stempeln." % self.stamp[0], 5000)

    def place_stamp(self, i, lp):
        text, color = self.stamp
        img = stamp_image(text, color)
        it = self.page_items[i]
        h = 34.0
        w = h * img.width() / img.height()
        if w > it.w * 0.8:
            w, h = it.w * 0.8, h * it.w * 0.8 / w
        self.place_centered(i, lp, w, h, img, text)

    def place_centered(self, i, lp, w, h, img, title):
        it = self.page_items[i]
        x = max(0, min(lp.x() - w / 2, it.w - w))
        y = max(0, min(lp.y() - h / 2, it.h - h))
        xref = self.place_image_annot(i, QRectF(x, y, w, h), img, title)
        self.set_tool("select")
        if xref:
            self.select_annot(i, xref)

    def place_picture(self, i, rect, path):
        img = QImage(path)
        if img.isNull():
            raise ValueError("Das Bildformat wird nicht unterstützt.")
        # in den aufgezogenen Bereich einpassen, Seitenverhältnis behalten
        k = min(rect.width() / img.width(), rect.height() / img.height())
        w, h = img.width() * k, img.height() * k
        r = QRectF(rect.center().x() - w / 2, rect.center().y() - h / 2, w, h)
        xref = self.place_image_annot(i, r, img, os.path.basename(path))
        self.set_tool("select")
        if xref:
            self.select_annot(i, xref)
