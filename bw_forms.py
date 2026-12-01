# -*- coding: utf-8 -*-
"""Formulare: Felder direkt auf der Seite ausfüllen, anlegen, anordnen, löschen."""

import fitz
from PySide6.QtCore import Qt, QObject, QEvent, QRectF, QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QFormLayout, QLineEdit, QPlainTextEdit, QComboBox, QCheckBox,
                               QDoubleSpinBox, QMessageBox)

from bw_base import APP_NAME, ok_cancel

READONLY, MULTILINE, PASSWORD, EDITABLE_COMBO = 1, 1 << 12, 1 << 13, 1 << 18

FIELD_TOOLS = {"field_text": "Textfeld", "field_check": "Kontrollkästchen", "field_combo": "Auswahlliste"}


class FieldDialog(QDialog):
    def __init__(self, parent, tool, name):
        super().__init__(parent)
        self.setWindowTitle(FIELD_TOOLS[tool] + " anlegen")
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.name = QLineEdit(name)
        self.name.setMinimumWidth(240)
        form.addRow("Name des Feldes:", self.name)
        self.multiline = QCheckBox("Mehrere Zeilen erlauben")
        self.size = QDoubleSpinBox()
        self.size.setRange(0, 72)
        self.size.setSpecialValueText("automatisch")
        self.size.setValue(0)
        self.choices = QPlainTextEdit()
        self.choices.setPlaceholderText("Eine Möglichkeit pro Zeile")
        self.choices.setMaximumHeight(120)
        if tool == "field_text":
            form.addRow("", self.multiline)
        if tool != "field_check":
            form.addRow("Schriftgröße:", self.size)
        if tool == "field_combo":
            form.addRow("Auswahl:", self.choices)
        lay.addLayout(form)
        ok_cancel(self, lay)

    def values(self):
        return {"name": self.name.text().strip(), "multiline": self.multiline.isChecked(), "size": self.size.value(),
                "choices": [c.strip() for c in self.choices.toPlainText().split("\n") if c.strip()]}


class FieldEditor(QObject):
    """Eingabefeld, das genau über dem Formularfeld auf der Seite liegt."""

    def __init__(self, win, i, w, rect):
        super().__init__(win)
        self.win, self.i, self.xref, self.rect = win, i, w.xref, rect
        self.combo = w.field_type in (fitz.PDF_WIDGET_TYPE_COMBOBOX, fitz.PDF_WIDGET_TYPE_LISTBOX)
        self.start = w.field_value if isinstance(w.field_value, str) else ""
        self.fontsize = w.text_fontsize or 0
        vp = win.view.viewport()
        if self.combo:
            self.pairs = [(c[0], c[1]) if isinstance(c, (list, tuple)) else (c, c) for c in (w.choice_values or [])]
            e = QComboBox(vp)
            e.setEditable(bool(w.field_flags & EDITABLE_COMBO))
            e.addItems([p[1] for p in self.pairs])
            k = next((n for n, p in enumerate(self.pairs) if self.start in p), -1)
            e.setCurrentIndex(k)
            if e.isEditable() and k < 0:
                e.setEditText(self.start)
            e.activated.connect(lambda *_: QTimer.singleShot(0, win.finish_editor))
        elif w.field_flags & MULTILINE:
            e = QPlainTextEdit(self.start.replace("\r\n", "\n").replace("\r", "\n"), vp)
        else:
            e = QLineEdit(self.start, vp)
            e.setFrame(False)
            if w.text_maxlen:
                e.setMaxLength(w.text_maxlen)
            if w.field_flags & PASSWORD:
                e.setEchoMode(QLineEdit.Password)
        self.multiline = isinstance(e, QPlainTextEdit)
        self.widget = e
        e.setToolTip(w.field_label or w.field_name or "")
        e.setStyleSheet("QLineEdit,QPlainTextEdit{background:#eef4ff;color:black;border:1px solid #0078ff;padding:0}")
        e.installEventFilter(self)
        self.place()
        e.show()
        e.setFocus()
        if isinstance(e, QLineEdit):
            e.selectAll()

    def place(self):
        """An Zoom und Bildlauf anpassen."""
        item = self.win.page_items[self.i]
        r = self.win.view.mapFromScene(item.mapRectToScene(self.rect)).boundingRect()
        self.widget.setGeometry(r.adjusted(0, 0, 0, 12 if self.combo and r.height() < 14 else 0))
        size = self.fontsize or (11 if self.multiline else min(12, self.rect.height() * 0.65))
        f = QFont(self.widget.font())
        f.setPixelSize(max(7, int(size * self.win.zoom)))
        self.widget.setFont(f)

    def value(self):
        if self.combo:
            k = self.widget.findText(self.widget.currentText())
            return self.pairs[k][0] if k >= 0 else self.widget.currentText()
        return self.widget.toPlainText() if self.multiline else self.widget.text()

    def eventFilter(self, obj, e):
        if e.type() == QEvent.ShortcutOverride and e.key() == Qt.Key_Escape:
            e.accept()
        if e.type() == QEvent.KeyPress:
            if e.key() == Qt.Key_Escape:
                self.win.finish_editor(cancel=True)
                return True
            if e.key() in (Qt.Key_Tab, Qt.Key_Backtab):
                here = (self.i, self.xref)
                back = e.key() == Qt.Key_Backtab
                self.win.finish_editor()
                self.win.next_field(here, back)
                return True
            if e.key() in (Qt.Key_Return, Qt.Key_Enter) and not self.multiline:
                self.win.finish_editor()
                return True
        if e.type() == QEvent.FocusOut and e.reason() not in (Qt.PopupFocusReason, Qt.ActiveWindowFocusReason,
                                                              Qt.MenuBarFocusReason):
            if not self.combo:  # bei Auswahllisten nimmt das Aufklappen selbst den Fokus weg
                QTimer.singleShot(0, lambda: self.win.finish_editor(only=self))
        return False


class FormMixin:
    # ------------------------------------------------------------------ Ausfüllen
    def field_rects(self, i):
        if i not in self.fields_cache:
            try:
                page = self.doc[i]
                self.fields_cache[i] = [self.to_disp_rect(page, w.rect) for w in page.widgets()]
            except Exception:
                self.fields_cache[i] = []   # beschädigte Felder dürfen das Anzeigen nicht stören
        return self.fields_cache[i]

    def _widget_by_xref(self, page, xref):
        return next((w for w in page.widgets() if w.xref == xref), None)

    def field_at(self, i, lp):
        page = self.doc[i]
        up = self.to_unrot_pt(page, lp)
        hit = None
        for w in page.widgets():
            if fitz.Rect(w.rect).contains(up):
                hit = w
        return page, hit

    def try_form_field(self, i, lp):
        page, w = self.field_at(i, lp)
        return w is not None and self.activate_field(i, w.xref)

    def activate_field(self, i, xref):
        """Feld anklicken: Kästchen umschalten oder Eingabe öffnen. False = kein ausfüllbares Feld."""
        self.finish_editor()
        page = self.doc[i]
        w = self._widget_by_xref(page, xref)
        if w is None or (w.field_flags or 0) & READONLY:
            return False
        t = w.field_type
        if t == fitz.PDF_WIDGET_TYPE_CHECKBOX:
            on = w.field_value not in (False, "Off", "", None)
            self.set_field(i, xref, "Off" if on else (w.on_state() or True))
        elif t == fitz.PDF_WIDGET_TYPE_RADIOBUTTON:
            self.set_field(i, xref, w.on_state() or True)
        elif t in (fitz.PDF_WIDGET_TYPE_TEXT, fitz.PDF_WIDGET_TYPE_COMBOBOX, fitz.PDF_WIDGET_TYPE_LISTBOX):
            self.clear_selection()
            self.deselect_annot()
            self.editor = FieldEditor(self, i, w, self.to_disp_rect(page, w.rect))
            if self.editor.combo:
                self.editor.widget.showPopup()
        else:
            return False
        return True

    def set_field(self, i, xref, value):
        self.checkpoint(light=True)
        page = self.doc[i]
        w = self._widget_by_xref(page, xref)
        try:
            w.field_value = value
            w.update()
        except Exception as ex:
            self.abort_checkpoint()
            QMessageBox.warning(self, APP_NAME, "Das Feld konnte nicht ausgefüllt werden:\n%s" % ex)
            return
        self.refresh_page(i)

    def finish_editor(self, cancel=False, only=None):
        """Offene Eingabe übernehmen (oder verwerfen)."""
        ed = self.editor
        if ed is None or (only is not None and ed is not only):
            return
        self.editor = None
        value = ed.value()
        ed.widget.removeEventFilter(ed)
        ed.widget.hide()
        ed.widget.deleteLater()
        ed.deleteLater()
        if not cancel and self.doc is not None and value != ed.start:
            self.set_field(ed.i, ed.xref, value)

    def next_field(self, here, back=False):
        order = []
        for i in range(self.doc.page_count):
            if not self.field_rects(i):
                continue
            page = self.doc[i]
            for w in page.widgets():
                if not (w.field_flags or 0) & READONLY and w.field_type in (
                        fitz.PDF_WIDGET_TYPE_TEXT, fitz.PDF_WIDGET_TYPE_COMBOBOX, fitz.PDF_WIDGET_TYPE_LISTBOX):
                    order.append((i, w.xref))
        if here not in order or len(order) < 2:
            return
        i, xref = order[(order.index(here) + (-1 if back else 1)) % len(order)]
        page = self.doc[i]
        w = self._widget_by_xref(page, xref)
        r = self.page_items[i].mapRectToScene(self.to_disp_rect(page, w.rect))
        self.view.ensureVisible(r, 60, 80)
        self.activate_field(i, xref)

    # ------------------------------------------------------------------ Anlegen
    def field_names(self):
        names = set()
        for i in range(self.doc.page_count):
            page = self.doc[i]
            names.update(w.field_name for w in page.widgets())
        return names

    def unique_field_name(self, base):
        names = self.field_names()
        n = 1
        while "%s %d" % (base, n) in names:
            n += 1
        return "%s %d" % (base, n)

    def ask_field(self, i, tool, rect, big):
        if tool == "field_check":
            if not big:
                rect = QRectF(rect.x() - 7, rect.y() - 7, 14, 14)
        elif not big:
            rect = QRectF(rect.x(), rect.y() - 10, 160, 20)
        dlg = FieldDialog(self, tool, self.unique_field_name(FIELD_TOOLS[tool]))
        if dlg.exec() == QDialog.Accepted:
            self.add_field(i, tool, rect, **dlg.values())

    def add_field(self, i, tool, rect, name, multiline=False, size=0, choices=()):
        name = name.replace(".", "_")   # Punkte trennen in PDF-Feldnamen Ebenen
        if not name or name in self.field_names():
            name = self.unique_field_name(name or FIELD_TOOLS[tool])
        if tool == "field_combo" and not choices:
            QMessageBox.information(self, APP_NAME, "Bitte mindestens eine Möglichkeit für die Auswahl angeben.")
            return
        self.checkpoint()
        page = self.doc[i]
        w = fitz.Widget()
        w.field_type = {"field_text": fitz.PDF_WIDGET_TYPE_TEXT, "field_check": fitz.PDF_WIDGET_TYPE_CHECKBOX,
                        "field_combo": fitz.PDF_WIDGET_TYPE_COMBOBOX}[tool]
        w.field_name = name
        w.rect = self.to_unrot_rect(page, rect)
        w.text_fontsize = size
        w.border_color = (0.45, 0.45, 0.45)
        w.border_width = 1
        if tool == "field_text":
            w.field_value = ""
            w.field_flags = MULTILINE if multiline else 0
        elif tool == "field_check":
            w.field_value = False
        else:
            w.choice_values = list(choices)
            w.field_value = ""
        page.add_widget(w)
        if page.rotation:
            # damit die Eingabe auf gedrehten Seiten aufrecht steht
            page = self.doc[i]
            w = next(x for x in page.widgets() if x.field_name == name)
            xref = w.xref
            self.doc.xref_set_key(xref, "MK/R", str(page.rotation))
            page = self.doc[i]
            w = self._widget_by_xref(page, xref)
            w.update()
        self.refresh_page(i)

    def delete_field(self, i, xref):
        self.checkpoint()
        page = self.doc[i]
        w = self._widget_by_xref(page, xref)
        if w is not None:
            page.delete_widget(w)
        self.refresh_page(i)
