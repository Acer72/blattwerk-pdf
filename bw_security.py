# -*- coding: utf-8 -*-
"""Dokumentschutz (Passwörter, Berechtigungen) und Dokumenteigenschaften."""

import os
import secrets

import fitz
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QFormLayout, QLineEdit, QCheckBox, QGroupBox, QLabel,
                               QMessageBox, QInputDialog, QPushButton)

from bw_base import APP_NAME, ok_cancel

PERMS = [
    ("print", "Drucken", fitz.PDF_PERM_PRINT | fitz.PDF_PERM_PRINT_HQ),
    ("copy", "Text und Bilder kopieren", fitz.PDF_PERM_COPY),
    ("modify", "Inhalt und Seiten ändern", fitz.PDF_PERM_MODIFY | fitz.PDF_PERM_ASSEMBLE),
    ("annotate", "Kommentieren", fitz.PDF_PERM_ANNOTATE),
    ("form", "Formulare ausfüllen", fitz.PDF_PERM_FORM),
]
ALL_PERMS = -4


def permission_bits(allowed):
    bits = ALL_PERMS & ~fitz.PDF_PERM_ACCESSIBILITY
    for key, _, mask in PERMS:
        if key not in allowed:
            bits &= ~mask
    return bits | fitz.PDF_PERM_ACCESSIBILITY   # Vorlesen für Blinde bleibt immer erlaubt


class ProtectDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Dokument schützen")
        lay = QVBoxLayout(self)
        g = QGroupBox("Passwort zum Öffnen (leer = jeder darf öffnen)")
        f = QFormLayout(g)
        self.user = self._pw()
        self.user2 = self._pw()
        f.addRow("Passwort:", self.user)
        f.addRow("Wiederholen:", self.user2)
        lay.addWidget(g)
        g = QGroupBox("Erlaubt ist")
        v = QVBoxLayout(g)
        self.checks = {}
        for key, label, _ in PERMS:
            c = QCheckBox(label)
            c.setChecked(True)
            self.checks[key] = c
            v.addWidget(c)
        f = QFormLayout()
        self.owner = self._pw()
        self.owner2 = self._pw()
        f.addRow("Passwort für alle Rechte:", self.owner)
        f.addRow("Wiederholen:", self.owner2)
        v.addLayout(f)
        hint = QLabel("Hinweis: Berechtigungen sind eine Bitte an das jeweilige Programm, kein sicherer Schutz. "
                      "Wirklich verschlüsselt ist das Dokument nur mit einem Passwort zum Öffnen.\n"
                      "Vergessene Passwörter lassen sich nicht wiederherstellen.")
        hint.setWordWrap(True)
        v.addWidget(hint)
        lay.addWidget(g)
        ok_cancel(self, lay, "Schützen")

    @staticmethod
    def _pw():
        e = QLineEdit()
        e.setEchoMode(QLineEdit.Password)
        e.setMinimumWidth(220)
        return e

    def values(self):
        return {"user": self.user.text(), "owner": self.owner.text(),
                "allowed": {k for k, c in self.checks.items() if c.isChecked()}}

    def problem(self):
        v = self.values()
        if self.user.text() != self.user2.text() or self.owner.text() != self.owner2.text():
            return "Die Passwörter stimmen nicht überein."
        if not v["user"] and len(v["allowed"]) == len(PERMS):
            return "Bitte ein Passwort zum Öffnen angeben oder mindestens eine Berechtigung abwählen."
        if len(v["allowed"]) < len(PERMS) and v["owner"] == v["user"] and v["owner"]:
            return "Die beiden Passwörter müssen verschieden sein, sonst gelten die Einschränkungen nicht."
        if len((v["user"] or v["owner"]).encode()) > 127:
            return "Das Passwort ist zu lang."
        return None

    def accept(self):
        p = self.problem()
        if p:
            QMessageBox.warning(self, APP_NAME, p)
            return
        super().accept()


class PropertiesDialog(QDialog):
    FIELDS = (("title", "Titel"), ("author", "Verfasser"), ("subject", "Thema"), ("keywords", "Stichwörter"))

    def __init__(self, parent, meta, facts):
        super().__init__(parent)
        self.setWindowTitle("Dokumenteigenschaften")
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.edits = {}
        for key, label in self.FIELDS:
            e = QLineEdit(meta.get(key) or "")
            e.setMinimumWidth(340)
            self.edits[key] = e
            form.addRow(label + ":", e)
        lay.addLayout(form)
        form = QFormLayout()
        for label, value in facts:
            l = QLabel(str(value))
            l.setWordWrap(True)
            form.addRow(label + ":", l)
        lay.addLayout(form)
        self.strip = False
        b = QPushButton("Alle Angaben entfernen")
        b.setToolTip("Löscht Titel, Verfasser, Programmnamen, Datumsangaben und versteckte XML-Metadaten")
        b.clicked.connect(self.clear_all)
        lay.addWidget(b)
        ok_cancel(self, lay)

    def clear_all(self):
        self.strip = True
        for e in self.edits.values():
            e.clear()

    def values(self):
        return {k: e.text().strip() for k, e in self.edits.items()}


class SecurityMixin:
    def encrypt_options(self):
        """Optionen zum Speichern: eigener Schutz, kein Schutz oder wie im Original."""
        p = self.protection
        if p is None:
            return {"encryption": fitz.PDF_ENCRYPT_KEEP}
        if not p:
            return {"encryption": fitz.PDF_ENCRYPT_NONE}
        return {"encryption": fitz.PDF_ENCRYPT_AES_256, "user_pw": p["user"], "owner_pw": p["owner"],
                "permissions": p["permissions"]}

    def is_protected(self):
        if self.protection is not None:
            return bool(self.protection)
        return bool(self.doc.metadata.get("encryption"))

    def owner_allowed(self):
        """Schutz ändern darf nur, wer das Dokument uneingeschränkt öffnen kann."""
        if self.protection is not None or not self.is_protected():
            return True
        if self.password and self.owner_auth:
            return True
        test = fitz.open(stream=self.doc.tobytes(encryption=fitz.PDF_ENCRYPT_KEEP), filetype="pdf")
        if self.password and test.authenticate(self.password) & 4:
            return True
        pw, ok = QInputDialog.getText(self, "Passwort", "Der Schutz dieses Dokuments wurde von jemandem festgelegt.\n"
                                      "Passwort für alle Rechte:", QLineEdit.Password)
        if not ok:
            return False
        if test.authenticate(pw) & 4:
            self.owner_auth = True
            return True
        QMessageBox.warning(self, APP_NAME, "Das Passwort ist nicht richtig. Der Schutz wurde nicht geändert.")
        return False

    def protect_dialog(self):
        self.commit()
        if not self.owner_allowed():
            return
        dlg = ProtectDialog(self)
        if dlg.exec() == QDialog.Accepted:
            self.set_protection(**dlg.values())

    def set_protection(self, user, owner, allowed):
        self.commit()
        # Ohne eigenes Rechte-Passwort ein zufälliges nehmen: sonst hätte jeder, der öffnen darf, alle Rechte
        if not owner:
            owner = user if len(allowed) == len(PERMS) else secrets.token_urlsafe(24)
        self.protection = {"user": user, "owner": owner, "permissions": permission_bits(allowed)}
        self.modified = True
        self.update_ui_state()
        self.statusBar().showMessage("Der Schutz gilt ab dem nächsten Speichern.", 6000)

    def unprotect(self):
        self.commit()
        if not self.is_protected():
            QMessageBox.information(self, APP_NAME, "Dieses Dokument ist nicht geschützt.")
            return
        if not self.owner_allowed():
            return
        if QMessageBox.question(self, APP_NAME, "Passwort und Einschränkungen beim nächsten Speichern entfernen?") \
                != QMessageBox.Yes:
            return
        self.protection = {}
        self.modified = True
        self.update_ui_state()
        self.statusBar().showMessage("Der Schutz wird beim nächsten Speichern entfernt.", 6000)

    def protection_text(self):
        if not self.is_protected():
            return "keiner"
        if self.protection:
            pw, perms = bool(self.protection["user"]), self.protection["permissions"]
            extra = " (gilt ab dem Speichern)" if self.modified else ""
        else:
            pw, perms, extra = bool(self.password), self.doc.permissions, ""
        denied = [label for key, label, mask in PERMS if not perms & mask]
        return ("Passwort zum Öffnen" if pw else "ohne Passwort zu öffnen") \
            + ("; nicht erlaubt: " + ", ".join(denied) if denied else "; alles erlaubt") + extra

    def properties_dialog(self):
        self.commit()
        meta = self.doc.metadata or {}
        r = self.doc[self.current_page()].rect
        size = "%.1f KB" % (os.path.getsize(self.path) / 1024) if self.path and os.path.exists(self.path) else "–"
        fonts = sorted({f[3].split("+")[-1] for i in range(min(50, self.doc.page_count))
                        for f in self.doc.get_page_fonts(i)})
        facts = [("Datei", self.path or "noch nicht gespeichert"), ("Dateigröße", size),
                 ("Seiten", self.doc.page_count),
                 ("Seitengröße", "%.0f × %.0f mm" % (r.width * 25.4 / 72, r.height * 25.4 / 72)),
                 ("PDF-Version", meta.get("format") or "–"), ("Erstellt mit", meta.get("creator") or "–"),
                 ("PDF erzeugt mit", meta.get("producer") or "–"),
                 ("Erstellt", self.pdf_date(meta.get("creationDate"))),
                 ("Geändert", self.pdf_date(meta.get("modDate"))), ("Schutz", self.protection_text()),
                 ("Schriften", ", ".join(fonts) or "–")]
        dlg = PropertiesDialog(self, meta, facts)
        if dlg.exec() == QDialog.Accepted:
            self.set_properties(dlg.values(), dlg.strip)

    @staticmethod
    def pdf_date(s):
        s = (s or "").replace("D:", "")
        return "%s.%s.%s %s:%s" % (s[6:8], s[4:6], s[:4], s[8:10], s[10:12]) if len(s) >= 12 and s[:12].isdigit() else "–"

    def set_properties(self, values, strip=False):
        meta = self.doc.metadata or {}
        same = all((meta.get(k) or "") == v for k, v in values.items())
        if same and not strip:
            return
        self.checkpoint()
        if strip:
            self.doc.set_metadata({k: v for k, v in values.items() if v})
        else:
            keep = {k: meta.get(k) or "" for k in ("creator", "producer", "creationDate", "modDate", "trapped")}
            self.doc.set_metadata(dict(keep, **values))
        # Die XML-Metadaten wiederholen dieselben Angaben und würden sonst die alten weiter zeigen
        self.doc.del_xml_metadata()
        self.refresh_page(self.current_page())
        self.statusBar().showMessage("Dokumenteigenschaften geändert.", 4000)
