# -*- coding: utf-8 -*-
"""Dialoge und Menübefehle für Gestalten, Export, Schwärzen und Vergleichen."""

import os

import fitz
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QGridLayout, QLabel, QLineEdit,
                               QSpinBox, QDoubleSpinBox, QComboBox, QCheckBox, QRadioButton, QPushButton,
                               QColorDialog, QFileDialog, QMessageBox, QInputDialog, QListWidget, QListWidgetItem,
                               QProgressDialog, QApplication, QGraphicsRectItem)

import bw_tools as T
from bw_base import APP_NAME, ok_cancel, rgb


def size_text(n):
    return "%.2f MB" % (n / 1048576) if n >= 1048576 else "%.0f KB" % (n / 1024)


class HeaderFooterDialog(QDialog):
    CELLS = [(v, h) for v in ("oben", "unten") for h in ("links", "mitte", "rechts")]

    def __init__(self, parent, numbers=False):
        super().__init__(parent)
        self.setWindowTitle("Seitenzahlen" if numbers else "Kopf- und Fußzeile")
        lay = QVBoxLayout(self)
        grid = QGridLayout()
        for c, t in enumerate(("links", "Mitte", "rechts")):
            grid.addWidget(QLabel(t), 0, c + 1)
        self.edits = {}
        for k, (v, h) in enumerate(self.CELLS):
            row = 1 + k // 3
            if k % 3 == 0:
                grid.addWidget(QLabel("Kopfzeile:" if v == "oben" else "Fußzeile:"), row, 0)
            e = QLineEdit()
            e.setMinimumWidth(200)
            self.edits[(v, h)] = e
            grid.addWidget(e, row, k % 3 + 1)
        if numbers:
            self.edits[("unten", "mitte")].setText("Seite {seite} von {seiten}")
        lay.addLayout(grid)
        hint = QLabel("Platzhalter: {seite}  {seiten}  {datum}  {datei}")
        hint.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(hint)
        form = QFormLayout()
        self.pages = QLineEdit()
        self.pages.setPlaceholderText("alle – oder z. B. 2-10, 12")
        self.start = QSpinBox()
        self.start.setRange(1, 99999)
        self.size = QDoubleSpinBox()
        self.size.setRange(4, 48)
        self.size.setValue(10)
        self.margin = QSpinBox()
        self.margin.setRange(3, 60)
        self.margin.setValue(10)
        self.margin.setSuffix(" mm")
        form.addRow("Seiten:", self.pages)
        form.addRow("Erste Seitenzahl:", self.start)
        form.addRow("Schriftgröße:", self.size)
        form.addRow("Abstand zum Rand:", self.margin)
        lay.addLayout(form)
        ok_cancel(self, lay, "Einfügen")

    def values(self):
        return {"texts": {k: e.text() for k, e in self.edits.items() if e.text().strip()},
                "pages": self.pages.text(), "start": self.start.value(), "size": self.size.value(),
                "margin": self.margin.value() * 72 / 25.4}


class WatermarkDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Wasserzeichen")
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.text = QComboBox()
        self.text.setEditable(True)
        self.text.addItems(["ENTWURF", "VERTRAULICH", "KOPIE", "MUSTER"])
        self.size = QSpinBox()
        self.size.setRange(0, 300)
        self.size.setSpecialValueText("automatisch")
        self.angle = QComboBox()
        for t, a in (("schräg nach oben", 45), ("waagerecht", 0), ("schräg nach unten", -45), ("senkrecht", 90)):
            self.angle.addItem(t, a)
        self.opacity = QSpinBox()
        self.opacity.setRange(5, 100)
        self.opacity.setValue(30)
        self.opacity.setSuffix(" % Deckkraft")
        self.color = QColor(150, 150, 150)
        self.color_btn = QPushButton("Farbe wählen …")
        self.color_btn.clicked.connect(self.pick)
        self.behind = QCheckBox("hinter den Seiteninhalt legen")
        self.pages = QLineEdit()
        self.pages.setPlaceholderText("alle – oder z. B. 2-10, 12")
        form.addRow("Text:", self.text)
        form.addRow("Richtung:", self.angle)
        form.addRow("Schriftgröße:", self.size)
        form.addRow("Stärke:", self.opacity)
        form.addRow("Farbe:", self.color_btn)
        form.addRow("Seiten:", self.pages)
        form.addRow("", self.behind)
        lay.addLayout(form)
        ok_cancel(self, lay, "Einfügen")

    def pick(self):
        c = QColorDialog.getColor(self.color, self, "Farbe wählen")
        if c.isValid():
            self.color = c
            self.color_btn.setStyleSheet("background:%s" % c.name())

    def values(self):
        return {"text": self.text.currentText().strip(), "size": self.size.value(), "angle": self.angle.currentData(),
                "opacity": self.opacity.value() / 100.0, "color": rgb(self.color), "pages": self.pages.text(),
                "overlay": not self.behind.isChecked()}


class ShrinkDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("PDF verkleinern")
        lay = QVBoxLayout(self)
        self.radios = {}
        for key, label in (("gut", "Wenig verkleinern – gute Bildqualität (150 dpi)"),
                           ("mittel", "Ausgewogen (110 dpi)"),
                           ("klein", "Möglichst klein – Bilder sichtbar gröber (72 dpi)")):
            r = QRadioButton(label)
            self.radios[key] = r
            lay.addWidget(r)
        self.radios["mittel"].setChecked(True)
        hint = QLabel("Das Ergebnis wird als neue Datei gespeichert, Ihr Original bleibt unverändert. "
                      "Am meisten bringt es bei Dokumenten mit Bildern und Scans.")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        ok_cancel(self, lay, "Weiter …")

    def level(self):
        return next(k for k, r in self.radios.items() if r.isChecked())


class SplitDialog(QDialog):
    def __init__(self, parent, pages, has_toc):
        super().__init__(parent)
        self.setWindowTitle("PDF aufteilen")
        lay = QVBoxLayout(self)
        self.r_each = QRadioButton("Nach jeweils so vielen Seiten teilen:")
        self.each = QSpinBox()
        self.each.setRange(1, max(1, pages))
        self.r_range = QRadioButton("In diese Bereiche (je Bereich eine Datei):")
        self.ranges = QLineEdit()
        self.ranges.setPlaceholderText("z. B. 1-3, 4-10, 11-")
        self.ranges.textEdited.connect(lambda *_: self.r_range.setChecked(True))
        self.r_toc = QRadioButton("An den Lesezeichen der obersten Ebene")
        self.r_toc.setEnabled(has_toc)
        self.r_each.setChecked(True)
        form = QFormLayout()
        form.addRow(self.r_each, self.each)
        form.addRow(self.r_range, self.ranges)
        form.addRow(self.r_toc)
        lay.addLayout(form)
        ok_cancel(self, lay, "Ordner wählen …")

    def values(self):
        if self.r_range.isChecked():
            return "bereiche", self.ranges.text()
        if self.r_toc.isChecked():
            return "lesezeichen", None
        return "jede", self.each.value()


class ImagesDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Seiten als Bilder exportieren")
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.fmt = QComboBox()
        self.fmt.addItem("PNG (verlustfrei)", "png")
        self.fmt.addItem("JPEG (kleiner)", "jpg")
        self.dpi = QComboBox()
        for d, t in ((96, "96 dpi – Bildschirm"), (150, "150 dpi – normal"), (300, "300 dpi – Druck")):
            self.dpi.addItem(t, d)
        self.dpi.setCurrentIndex(1)
        self.pages = QLineEdit()
        self.pages.setPlaceholderText("alle – oder z. B. 2-10, 12")
        form.addRow("Format:", self.fmt)
        form.addRow("Auflösung:", self.dpi)
        form.addRow("Seiten:", self.pages)
        lay.addLayout(form)
        ok_cancel(self, lay, "Ordner wählen …")


class DiffDialog(QDialog):
    def __init__(self, win, diffs, name):
        super().__init__(win)
        self.win = win
        self.setWindowTitle("Vergleich mit %s" % name)
        self.resize(460, 520)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("%d Unterschied%s im Text. Anklicken springt zur Stelle." %
                             (len(diffs), "" if len(diffs) == 1 else "e") if diffs else
                             "Der Text beider Dokumente ist gleich."))
        self.list = QListWidget()
        self.list.setWordWrap(True)
        self.list.setAlternatingRowColors(True)
        for d in diffs:
            t = "Seite %d – %s" % (d["page"] + 1, d["kind"])
            if d["old"]:
                t += "\nvorher: " + d["old"][:200]
            if d["new"]:
                t += "\njetzt: " + d["new"][:200]
            it = QListWidgetItem(t)
            it.setData(Qt.UserRole, d)
            self.list.addItem(it)
        self.list.itemClicked.connect(lambda it: win.show_diff(it.data(Qt.UserRole)))
        lay.addWidget(self.list)
        hint = QLabel("Verglichen wird nur der Text, nicht Bilder, Grafiken oder Formatierung.")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        b = QPushButton("Schließen")
        b.clicked.connect(self.close)
        lay.addWidget(b)


class ToolsMixin:
    def base_name(self):
        return os.path.splitext(os.path.basename(self.path or "Dokument"))[0]

    def fail(self, text):
        QMessageBox.warning(self, APP_NAME, text)

    def progress(self, title, total):
        dlg = QProgressDialog(title, "Abbrechen", 0, total, self)
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setMinimumDuration(600)

        def step(done, all_):
            dlg.setValue(done)
            QApplication.processEvents()
            return not dlg.wasCanceled()
        step.close = dlg.close
        step.canceled = dlg.wasCanceled
        return step

    def choose_folder(self, title):
        d = QFileDialog.getExistingDirectory(self, title, self.settings.value("last_dir", os.path.expanduser("~")))
        return d or None

    def busy(self, func):
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            return func()
        finally:
            QApplication.restoreOverrideCursor()

    # ------------------------------------------------------------------ Gestalten
    def header_dialog(self, numbers=False):
        dlg = HeaderFooterDialog(self, numbers)
        if dlg.exec() == QDialog.Accepted:
            self.add_header_footer(**dlg.values())

    def page_numbers_dialog(self):
        self.header_dialog(True)

    def _text_ok(self, text, font="helv"):
        bad = T.PageWriter(font).missing(text)
        if bad:
            self.fail("Diese Zeichen kann die Schrift nicht darstellen:\n%s" % " ".join(bad))
        return not bad

    def add_header_footer(self, texts, pages="", start=1, size=10, margin=28):
        try:
            sel = T.parse_pages(pages, self.doc.page_count)
        except ValueError as ex:
            return self.fail(str(ex))
        if not texts or not self._text_ok("".join(texts.values()) + self.base_name()):
            return
        self.checkpoint()
        name = os.path.basename(self.path) if self.path else "Dokument"
        self.busy(lambda: T.add_header_footer(self.doc, sel, texts, size, margin, start, name))
        self.rebuild()

    def watermark_dialog(self):
        dlg = WatermarkDialog(self)
        if dlg.exec() == QDialog.Accepted:
            self.add_watermark(**dlg.values())

    def add_watermark(self, text, pages="", **kw):
        try:
            sel = T.parse_pages(pages, self.doc.page_count)
        except ValueError as ex:
            return self.fail(str(ex))
        if not text or not self._text_ok(text, "hebo"):
            return
        self.checkpoint()
        self.busy(lambda: T.add_watermark(self.doc, sel, text, **kw))
        self.rebuild()

    def ask_crop(self, i, rect):
        box = QMessageBox(QMessageBox.Question, "Zuschneiden", "Auf diesen Bereich zuschneiden?",
                          QMessageBox.NoButton, self)
        box.setInformativeText("Der Rest wird nur ausgeblendet, nicht gelöscht. Über „Zuschnitt aufheben“ kommt er "
                               "zurück. Vertrauliches bitte schwärzen.")
        one = box.addButton("Diese Seite", QMessageBox.AcceptRole)
        every = box.addButton("Alle Seiten", QMessageBox.AcceptRole)
        box.addButton("Abbrechen", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is one:
            self.crop_pages([i], i, rect)
        elif box.clickedButton() is every:
            self.crop_pages(range(self.doc.page_count), i, rect)

    def crop_pages(self, pages, i, rect):
        """Zuschneiden mit rect (Anzeige der Seite i); andere Seiten bekommen dieselben Anzeige-Koordinaten."""
        self.checkpoint()
        skipped = 0
        for k in pages:
            page = self.doc[k]
            try:
                T.crop_page(page, self.to_unrot_rect(page, rect))
            except ValueError:
                skipped += 1
        self.rebuild(keep_page=i)
        if skipped:
            self.fail("%d Seite(n) blieben unverändert, weil der Bereich dort nicht hineinpasst." % skipped)

    def uncrop(self):
        pages = [i for i in range(self.doc.page_count) if T.is_cropped(self.doc[i])]
        if not pages:
            self.statusBar().showMessage("Es ist keine Seite zugeschnitten.", 4000)
            return
        self.checkpoint()
        for i in pages:
            T.uncrop_page(self.doc[i])
        self.rebuild()

    def flatten(self):
        if QMessageBox.question(self, APP_NAME, "Alle Kommentare, Stempel und Formularfelder fest in die Seiten "
                                "einbetten? Sie lassen sich danach nicht mehr bearbeiten oder ausfüllen.") \
                != QMessageBox.Yes:
            return
        self.checkpoint()
        self.doc.bake(annots=True, widgets=True)
        self.rebuild()

    # ------------------------------------------------------------------ Verkleinern, Aufteilen, Export
    def shrink_dialog(self):
        dlg = ShrinkDialog(self)
        if dlg.exec() != QDialog.Accepted:
            return
        start = os.path.join(os.path.dirname(self.path or self.settings.value("last_dir", "")),
                             self.base_name() + "_klein.pdf")
        f, _ = QFileDialog.getSaveFileName(self, "Verkleinerte PDF speichern", start, "PDF (*.pdf)")
        if f:
            self.shrink_to(f, dlg.level())

    def shrink_to(self, f, level):
        if not f.lower().endswith(".pdf"):
            f += ".pdf"
        if self.path and os.path.realpath(f) == os.path.realpath(self.path):
            return self.fail("Bitte einen anderen Namen wählen, damit das Original erhalten bleibt.")

        def work():
            copy = self.snapshot()
            before = len(copy.tobytes(garbage=3, deflate=True, encryption=fitz.PDF_ENCRYPT_KEEP))
            T.shrink(copy, level)
            return before, copy.tobytes(**dict(T.shrink_save_options(), **self.encrypt_options()))
        try:
            before, data = self.busy(work)
            if len(data) >= before:
                return QMessageBox.information(self, APP_NAME, "Dieses Dokument lässt sich nicht weiter verkleinern "
                                               "(%s). Es wurde keine Datei gespeichert." % size_text(before))
            with open(f, "wb") as fh:
                fh.write(data)
        except Exception as ex:
            return self.fail("Verkleinern fehlgeschlagen:\n%s" % ex)
        QMessageBox.information(self, APP_NAME, "Gespeichert: %s\nVorher %s, jetzt %s (%d %% kleiner)." % (
            f, size_text(before), size_text(len(data)), round(100 * (1 - len(data) / before))))

    def split_dialog(self):
        dlg = SplitDialog(self, self.doc.page_count, bool(self.doc.get_toc()))
        if dlg.exec() != QDialog.Accepted:
            return
        mode, value = dlg.values()
        try:
            T.split_groups(self.doc, mode, value)
        except ValueError as ex:
            return self.fail(str(ex))
        folder = self.choose_folder("Ordner für die Teile")
        if folder:
            self.split_to(folder, mode, value)

    def split_to(self, folder, mode, value):
        copy = self.snapshot()
        groups = T.split_groups(copy, mode, value)
        step = self.progress("Dokument wird aufgeteilt …", len(groups))
        opts = self.encrypt_options()
        if opts["encryption"] == fitz.PDF_ENCRYPT_KEEP:
            opts = {}
            if self.is_protected() and QMessageBox.question(
                    self, APP_NAME, "Das Dokument ist geschützt. Die einzelnen Teile werden ohne Passwort "
                    "gespeichert. Fortfahren?") != QMessageBox.Yes:
                return step.close()
        try:
            files = T.split(copy, groups, folder, self.base_name(), step, opts)
        except Exception as ex:
            return self.fail("Aufteilen fehlgeschlagen:\n%s" % ex)
        finally:
            step.close()
        self.statusBar().showMessage("%d Dateien gespeichert in %s" % (len(files), folder), 8000)

    def export_images_dialog(self):
        dlg = ImagesDialog(self)
        if dlg.exec() != QDialog.Accepted:
            return
        folder = self.choose_folder("Ordner für die Bilder")
        if folder:
            self.export_images_to(folder, dlg.pages.text(), dlg.fmt.currentData(), dlg.dpi.currentData())

    def export_images_to(self, folder, pages="", ext="png", dpi=150):
        self.commit()
        try:
            sel = T.parse_pages(pages, self.doc.page_count)
        except ValueError as ex:
            return self.fail(str(ex))
        step = self.progress("Seiten werden exportiert …", len(sel))
        try:
            files = T.export_images(self.doc, sel, folder, self.base_name(), ext, dpi, step)
        except Exception as ex:
            return self.fail("Export fehlgeschlagen:\n%s" % ex)
        finally:
            step.close()
        self.statusBar().showMessage("%d Bilder gespeichert in %s" % (len(files), folder), 8000)

    def export_text_dialog(self):
        start = os.path.join(self.settings.value("last_dir", ""), self.base_name() + ".txt")
        f, _ = QFileDialog.getSaveFileName(self, "Text exportieren", start, "Text (*.txt)")
        if f:
            self.export_text_to(f)

    def export_text_to(self, f):
        copy = self.snapshot()
        empty = [i + 1 for i in range(copy.page_count) if not copy[i].get_text().strip()]
        text = self.busy(lambda: T.export_text(copy))
        try:
            with open(f, "w", encoding="utf-8") as fh:
                fh.write(text)
        except OSError as ex:
            return self.fail("Speichern fehlgeschlagen:\n%s" % ex)
        if empty:
            QMessageBox.information(self, APP_NAME, "Gespeichert. Auf %d Seite(n) wurde kein Text gefunden – "
                                    "vermutlich eingescannte Bilder oder leere Seiten (z. B. Seite %d)." % (len(empty), empty[0]))
        else:
            self.statusBar().showMessage("Text gespeichert: %s" % f, 5000)

    # ------------------------------------------------------------------ Schwärzen
    def redact_all_dialog(self):
        t, ok = QInputDialog.getText(self, "Alle Treffer schwärzen", "Welcher Text soll überall entfernt werden?\n"
                                     "(Groß-/Kleinschreibung ist egal)", QLineEdit.Normal, self.search_term)
        if ok and t.strip():
            self.redact_all(t.strip())

    def redact_all(self, term):
        copy = self.snapshot()
        hits = self.busy(lambda: T.search_all(copy, term))
        n = sum(len(v) for v in hits.values())
        if not n:
            hidden = T.hidden_mentions(copy, term)
            QMessageBox.information(self, APP_NAME, "„%s“ kommt im Seitentext nicht vor.%s" % (
                term, "\n\nAber hier: " + ", ".join(hidden[:8]) if hidden else ""))
            return
        if QMessageBox.question(self, "Schwärzen", "%d Treffer für „%s“ auf %d Seite(n) dauerhaft entfernen?\n\n"
                                "Auch Treffer innerhalb längerer Wörter werden geschwärzt." % (n, term, len(hits))) \
                != QMessageBox.Yes:
            return
        self.checkpoint()
        done, rest = self.busy(lambda: T.redact_term(self.doc, term))
        self.clear_search()
        self.rebuild()
        copy = self.snapshot()
        hidden = T.hidden_mentions(copy, term)
        scans = [i + 1 for i in range(copy.page_count) if not copy[i].get_text().strip() and copy[i].get_images()]
        notes = []
        if rest:
            notes.append("ACHTUNG: %d Treffer konnten nicht entfernt werden. Bitte von Hand schwärzen." % rest)
        if hidden:
            notes.append("Der Begriff steht noch in: " + ", ".join(hidden[:8]))
        if scans:
            notes.append("%d Seite(n) enthalten nur Bilder (z. B. Seite %d); dort kann kein Text gesucht werden."
                         % (len(scans), scans[0]))
        msg = "%d Treffer geschwärzt. Endgültig ist es nach dem Speichern." % (done - rest)
        if notes:
            QMessageBox.warning(self, APP_NAME, msg + "\n\n" + "\n\n".join(notes))
        else:
            self.statusBar().showMessage(msg, 6000)

    # ------------------------------------------------------------------ Vergleichen
    def compare_dialog(self):
        f, _ = QFileDialog.getOpenFileName(self, "Mit welcher (älteren) Fassung vergleichen?",
                                           self.settings.value("last_dir", ""), "PDF (*.pdf)")
        if not f:
            return
        try:
            other = self._open_other(f)
            diffs = self.busy(lambda: T.compare(other, self.snapshot()))
        except Exception as ex:
            return self.fail("Vergleichen fehlgeschlagen:\n%s" % ex)
        self.diff_dialog = DiffDialog(self, diffs, os.path.basename(f))
        self.diff_state = self.st
        self.diff_dialog.show()

    def show_diff(self, d):
        if self.diff_state not in self.states or self.diff_state.doc is None:
            return
        self.tabs.setCurrentWidget(self.diff_state.view)
        i = d["page"]
        if i >= len(self.page_items):
            return
        page = self.doc[i]
        rects = [self.to_disp_rect(page, r) for r in d["rects"].get(i, [])]
        self.goto_page(i, max(0, rects[0].top() - 80) if rects else None)
        marks = []
        for r in rects:
            m = QGraphicsRectItem(r, self.page_items[i])
            m.setBrush(QColor(255, 140, 0, 90))
            m.setPen(QColor(255, 120, 0))
            marks.append(m)

        def clear():
            for m in marks:
                try:
                    if m.scene():
                        m.scene().removeItem(m)
                except RuntimeError:
                    pass
        QTimer.singleShot(2500, clear)
