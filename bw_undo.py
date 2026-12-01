# -*- coding: utf-8 -*-
"""Rückgängig/Wiederholen.

Zwei Arten von Schritten, weil PyMuPDF nicht jede Änderung mitschreiben kann:

* Step: kleine Änderungen (Anmerkungen, Feldwerte, Drehen) laufen über das PDF-Journal.
  Kostet Millisekunden, auch bei sehr großen Dokumenten.
* Snap: große Änderungen (Seiten, Text, Bilder, Schwärzen, Gliederung, Metadaten). Vor der
  Änderung wird auf einer Kopie weitergearbeitet; das alte Dokument bleibt samt seinem
  Journal unverändert liegen und wird beim Rückgängigmachen einfach wieder eingesetzt.
"""

import fitz

from bw_base import fitz_to_qrect

MAX_UNDO = 50
UNDO_BUDGET = 300 * 1024 * 1024    # Speicherobergrenze je Verlauf (Rückgängig/Wiederholen)
MIN_UNDO = 2                       # so viele Schritte bleiben immer erhalten


class Snap:
    """Ein komplettes Dokument vor einer großen Änderung."""

    def __init__(self, doc, size):
        self.doc = doc
        self.size = size

    def __len__(self):
        return self.size


class Step:
    """Eine Journal-Position; pages = betroffene Seiten (None = alles neu aufbauen)."""

    def __init__(self, pos):
        self.pos = pos
        self.pages = set()

    def __len__(self):
        return 0


def clone(doc, password):
    """Unabhängige Kopie, die Verschlüsselung und Rechte des Originals behält."""
    data = doc.tobytes(encryption=fitz.PDF_ENCRYPT_KEEP)
    new = fitz.open(stream=data, filetype="pdf")
    if new.needs_pass and not new.authenticate(password or ""):
        raise RuntimeError("Das geschützte Dokument konnte nicht kopiert werden.")
    return new, len(data)


class UndoMixin:
    def _journal(self):
        """Journal einschalten; False, wenn dieses Dokument das nicht kann."""
        try:
            if not self.doc.journal_is_enabled():
                self.doc.journal_enable()
            return True
        except Exception:
            return False

    # Lesen: PyMuPDF dreht gedrehte Seiten zum Textlesen kurz zurück und ergänzt beim Kopieren
    # von Seiten Einträge im Quelldokument. Beides verbietet das Journal außerhalb eines Schritts.
    def _read_only(self, page):
        return bool(page.rotation) and self.doc.journal_is_enabled()

    @staticmethod
    def _text(page, flags):
        tp = page.get_displaylist(annots=0).get_textpage(flags)
        return tp if isinstance(tp, fitz.TextPage) else fitz.TextPage(tp)  # je nach PyMuPDF-Version

    def page_words(self, i):
        """[(Rechteck, Wort, Block, Zeile, Rechteck ungedreht)] einer Seite."""
        page = self.doc[i]
        if self._read_only(page):
            tp = self._text(page, fitz.TEXTFLAGS_WORDS)
            m = page.derotation_matrix
            return [(fitz_to_qrect(fitz.Rect(w[:4])), w[4], w[5], w[6], (fitz.Rect(w[:4]) * m).normalize())
                    for w in tp.extractWORDS()]
        m = page.rotation_matrix
        return [(fitz_to_qrect((fitz.Rect(w[:4]) * m).normalize()), w[4], w[5], w[6], fitz.Rect(w[:4]))
                for w in page.get_text("words")]

    def page_search(self, i, text):
        """Treffer einer Seite als Rechtecke in Anzeige-Koordinaten."""
        page = self.doc[i]
        if self._read_only(page):
            tp = self._text(page, fitz.TEXTFLAGS_SEARCH)
            return [fitz_to_qrect(fitz.Rect(r)) for r in tp.search(text, quads=False)]
        m = page.rotation_matrix
        return [fitz_to_qrect((fitz.Rect(r) * m).normalize()) for r in page.search_for(text)]

    def snapshot(self):
        """Kopie ohne Journal, um ganze Seiten zu lesen oder zu kopieren."""
        self.commit()
        return clone(self.doc, self.password)[0]

    def read_page(self, i):
        page = self.doc[i]
        if not self._read_only(page):
            return page
        copy = self.snapshot()
        page = copy[i]
        page.keep_alive = copy
        return page

    def commit(self):
        """Offene Eingabe übernehmen und laufenden Journal-Schritt abschließen; leere verschwinden."""
        self.finish_editor()
        step, self.open_step = self.open_step, None
        if step is None:
            return
        self.doc.journal_stop_op()
        if self.doc.journal_position()[0] == step.pos and step in self.undo_stack:
            self.undo_stack.remove(step)

    def checkpoint(self, light=False):
        """Vor jeder Änderung aufrufen. light=True nur für Änderungen, die das Journal kann.

        Danach Seiten neu über self.doc[i] holen: bei großen Änderungen ist self.doc eine
        Kopie. Schlägt die Sicherung fehl, wird die Änderung abgebrochen (siehe show_exception).
        """
        self.commit()
        if light and self._journal():
            step = Step(self.doc.journal_position()[0])
            self.doc.journal_start_op("Blattwerk")
            self.open_step = step
            self.undo_stack.append(step)
        else:
            new, size = clone(self.doc, self.password)
            self.undo_stack.append(Snap(self.doc, size))
            self.doc = new
        self.trim_history(self.undo_stack)
        self.redo_stack.clear()
        self.was_modified = self.modified
        self.modified = True
        self.update_ui_state()

    def abort_checkpoint(self):
        """Letzten checkpoint() verwerfen, weil die Änderung nicht geklappt hat."""
        step = self.open_step
        if step is not None:
            self.commit()
            if self.undo_stack and self.undo_stack[-1] is step:
                self.undo()
                self.redo_stack.clear()
        elif self.undo_stack and isinstance(self.undo_stack[-1], Snap):
            self.doc = self.undo_stack.pop().doc
        self.modified = self.was_modified
        self.rebuild()
        self.update_ui_state()

    def touched(self, i):
        """Merkt sich, welche Seiten der laufende Schritt geändert hat (None = alle)."""
        step = self.open_step
        if step is None:
            return
        if i is None:
            step.pages = None
        elif step.pages is not None:
            step.pages.add(i)

    @staticmethod
    def trim_history(stack):
        total = sum(len(d) for d in stack)
        while len(stack) > MIN_UNDO and (len(stack) > MAX_UNDO or total > UNDO_BUDGET):
            total -= len(stack.pop(0))

    def _travel(self, source, target, forward):
        self.commit()
        if not source:
            return
        entry = source.pop()
        if isinstance(entry, Snap):
            target.append(Snap(self.doc, entry.size))
            self.doc = entry.doc
            pages = None
        else:
            here = Step(self.doc.journal_position()[0])
            here.pages = pages = entry.pages
            while self.doc.journal_position()[0] != entry.pos:
                before = self.doc.journal_position()[0]
                (self.doc.journal_redo if forward else self.doc.journal_undo)()
                if self.doc.journal_position()[0] == before:
                    break
            target.append(here)
        self.trim_history(target)
        self.modified = True
        self.after_travel(pages)
        self.update_ui_state()

    def undo(self):
        if self.undo_stack:
            self._travel(self.undo_stack, self.redo_stack, False)

    def redo(self):
        if self.redo_stack:
            self._travel(self.redo_stack, self.undo_stack, True)

    def after_travel(self, pages):
        if not pages:
            self.rebuild(keep_page=min(self.current_page(), self.doc.page_count - 1))
        else:
            for i in pages:
                self.refresh_page(i)
