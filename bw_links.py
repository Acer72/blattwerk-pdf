# -*- coding: utf-8 -*-
"""Links: anklicken, anlegen, löschen."""

import fitz
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QFormLayout, QRadioButton, QLineEdit, QSpinBox,
                               QMessageBox)

from bw_base import APP_NAME, fitz_to_qrect, ok_cancel

SAFE_SCHEMES = ("http", "https", "mailto", "tel")


class LinkDialog(QDialog):
    def __init__(self, parent, pages):
        super().__init__(parent)
        self.setWindowTitle("Link einfügen")
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.r_page = QRadioButton("Zu Seite:")
        self.page = QSpinBox()
        self.page.setRange(1, pages)
        self.r_url = QRadioButton("Zu Internetadresse:")
        self.url = QLineEdit("https://")
        self.url.setMinimumWidth(280)
        self.url.textEdited.connect(lambda *_: self.r_url.setChecked(True))
        self.page.valueChanged.connect(lambda *_: self.r_page.setChecked(True))
        self.r_page.setChecked(True)
        form.addRow(self.r_page, self.page)
        form.addRow(self.r_url, self.url)
        lay.addLayout(form)
        ok_cancel(self, lay)

    def target(self):
        """("page", Index) oder ("url", Text)"""
        if self.r_url.isChecked():
            return ("url", self.url.text().strip())
        return ("page", self.page.value() - 1)


class LinkMixin:
    def get_links(self, i):
        """[(QRectF in Anzeige-Koordinaten, Link-Daten)] einer Seite"""
        if i not in self.links_cache:
            page = self.doc[i]
            self.links_cache[i] = [(fitz_to_qrect(fitz.Rect(l["from"]).normalize()), l) for l in page.get_links()]
        return self.links_cache[i]

    def link_at(self, i, lp):
        try:
            return next((l for r, l in reversed(self.get_links(i)) if r.contains(lp)), None)
        except Exception:
            return None  # kaputte Links im Dokument dürfen die Bedienung nicht stören

    def follow_link(self, link):
        kind = link.get("kind")
        page = link.get("page", -1)
        if kind in (fitz.LINK_GOTO, fitz.LINK_NAMED) and isinstance(page, int) and 0 <= page < self.doc.page_count:
            to = link.get("to")
            y = None
            if isinstance(to, fitz.Point) and to.y > 0:
                p = self.doc[page]
                y = (to * p.rotation_matrix).y
            self.goto_page(page, y)
            return
        if kind == fitz.LINK_URI:
            self.open_url(link.get("uri", ""))
            return
        if kind in (fitz.LINK_GOTOR, fitz.LINK_LAUNCH):
            QMessageBox.information(self, APP_NAME, "Dieser Link öffnet eine andere Datei:\n%s\n\nDas ist aus "
                                    "Sicherheitsgründen abgeschaltet." % (link.get("file") or link.get("uri") or "?"))
            return
        self.statusBar().showMessage("Das Ziel dieses Links wurde nicht gefunden.", 4000)

    def open_url(self, url):
        q = QUrl(url)
        if q.scheme().lower() not in SAFE_SCHEMES:
            QMessageBox.information(self, APP_NAME, "Dieser Link wird aus Sicherheitsgründen nicht geöffnet:\n%s" % url)
            return
        box = QMessageBox(QMessageBox.Question, "Link öffnen", "Diese Adresse im Browser bzw. in der passenden "
                          "App öffnen?", QMessageBox.NoButton, self)
        # Die tatsächliche Adresse zeigen (als reiner Text), nicht die Beschriftung im Dokument
        box.setInformativeText(url)
        box.setTextFormat(Qt.PlainText)
        yes = box.addButton("Öffnen", QMessageBox.AcceptRole)
        box.setDefaultButton(box.addButton("Abbrechen", QMessageBox.RejectRole))
        box.exec()
        if box.clickedButton() is yes:
            QDesktopServices.openUrl(q)

    def ask_link(self, i, rect):
        dlg = LinkDialog(self, self.doc.page_count)
        if dlg.exec() == QDialog.Accepted:
            self.add_link(i, rect, *dlg.target())

    def add_link(self, i, rect, kind, target):
        if kind == "url":
            if "://" not in target and not target.startswith(("mailto:", "tel:")):
                target = "https://" + target
            if QUrl(target).scheme().lower() not in SAFE_SCHEMES or len(target) < 10:
                QMessageBox.warning(self, APP_NAME, "Das ist keine gültige Internetadresse.")
                return
            link = {"kind": fitz.LINK_URI, "uri": target}
        else:
            link = {"kind": fitz.LINK_GOTO, "page": target, "to": fitz.Point(0, 0)}
        self.checkpoint()
        page = self.doc[i]
        link["from"] = self.to_unrot_rect(page, rect)
        page.insert_link(link)
        self.refresh_page(i)

    def delete_link(self, i, xref):
        self.checkpoint()
        page = self.doc[i]
        for l in page.get_links():
            if l.get("xref") == xref:
                page.delete_link(l)
                break
        self.refresh_page(i)
