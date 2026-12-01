# -*- coding: utf-8 -*-
"""Seitenleiste: Lesezeichen und Kommentarliste."""

import fitz
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (QTreeWidget, QTreeWidgetItem, QListWidget, QListWidgetItem, QWidget, QVBoxLayout,
                               QHBoxLayout, QToolButton, QLabel, QMenu, QInputDialog, QLineEdit, QMessageBox,
                               QAbstractItemView)

from bw_annots import KINDS, TEXT_MARKUP
from bw_base import APP_NAME


def outline_span(toc, k):
    """Index hinter dem letzten Untereintrag von Eintrag k."""
    n = k + 1
    while n < len(toc) and toc[n][0] > toc[k][0]:
        n += 1
    return n


class PanelMixin:
    def build_panels(self):
        # Lesezeichen
        self.toc_tree = QTreeWidget()
        self.toc_tree.setHeaderHidden(True)
        self.toc_tree.setEditTriggers(QAbstractItemView.EditKeyPressed)
        self.toc_tree.itemClicked.connect(lambda it, c: self.goto_bookmark(it))
        self.toc_tree.itemChanged.connect(self.on_toc_item_changed)
        self.toc_tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.toc_tree.customContextMenuRequested.connect(self.toc_menu)
        add = self._small_button("＋ Neu", "Lesezeichen für die aktuelle Seite anlegen", self.add_bookmark)
        ren = self._small_button("Umbenennen", "Ausgewähltes Lesezeichen umbenennen", self.rename_bookmark)
        rem = self._small_button("Löschen", "Ausgewähltes Lesezeichen löschen", self.delete_bookmark)
        self.toc_empty = QLabel("Keine Lesezeichen vorhanden.\n„＋ Neu“ legt eines für die\naktuelle Seite an.")
        self.toc_empty.setAlignment(Qt.AlignCenter)
        self.toc_buttons = [add, ren, rem]
        self.toc_page = self._panel([add, ren, rem], self.toc_empty, self.toc_tree)
        # Kommentare
        self.comment_list = QListWidget()
        self.comment_list.setWordWrap(True)
        self.comment_list.setAlternatingRowColors(True)
        self.comment_list.itemClicked.connect(self.goto_comment)
        self.comment_list.itemDoubleClicked.connect(self.edit_comment)
        self.comment_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.comment_list.customContextMenuRequested.connect(self.comment_menu)
        self.comment_count = QLabel("")
        self.comment_page = self._panel([], self.comment_count, self.comment_list)
        self.side.addTab(self.thumbs, "Seiten")
        self.side.addTab(self.toc_page, "Lesezeichen")
        self.side.addTab(self.comment_page, "Kommentare")
        self.panel_timer = QTimer(self)
        self.panel_timer.setSingleShot(True)
        self.panel_timer.setInterval(60)
        self.panel_timer.timeout.connect(self.fill_panels)
        self.side.currentChanged.connect(lambda *_: self.fill_panels())

    def _small_button(self, text, tip, slot):
        b = QToolButton()
        b.setText(text)
        b.setToolTip(tip)
        b.clicked.connect(lambda *_: slot())
        return b

    def _panel(self, buttons, label, widget):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(4, 4, 4, 4)
        if buttons:
            row = QHBoxLayout()
            for b in buttons:
                row.addWidget(b)
            row.addStretch(1)
            lay.addLayout(row)
        lay.addWidget(label)
        lay.addWidget(widget, 1)
        return w

    def update_panels(self):
        """Nach Änderungen aufrufen; gefüllt wird nur, was gerade sichtbar ist."""
        self.panel_timer.start()

    def fill_panels(self):
        page = self.side.currentWidget()
        if page is self.toc_page:
            self.fill_toc()
        elif page is self.comment_page:
            self.fill_comments()

    # ------------------------------------------------------------------ Lesezeichen
    def fill_toc(self):
        tree = self.toc_tree
        tree.blockSignals(True)
        tree.clear()
        toc = self.doc.get_toc(simple=False) if self.doc else []
        parents = []
        for k, (lvl, title, page, dest) in enumerate(toc):
            it = QTreeWidgetItem([title or " "])
            it.setFlags(it.flags() | Qt.ItemIsEditable)
            it.setData(0, Qt.UserRole, k)
            it.setData(0, Qt.UserRole + 1, title)
            if dest.get("kind") == fitz.LINK_URI:
                it.setToolTip(0, dest.get("uri", ""))
            elif page > 0:
                it.setToolTip(0, "Seite %d" % page)
            else:
                it.setToolTip(0, "Das Ziel gibt es nicht mehr")
                it.setForeground(0, QBrush(QColor(140, 140, 140)))
            del parents[lvl - 1:]
            if parents:
                parents[-1].addChild(it)
            else:
                tree.addTopLevelItem(it)
            parents.append(it)
        if len(toc) <= 200:
            tree.expandAll()
        tree.blockSignals(False)
        self.toc_empty.setVisible(not toc)
        for b in self.toc_buttons:
            b.setEnabled(self.doc is not None)

    def _toc_index(self):
        it = self.toc_tree.currentItem()
        return None if it is None else it.data(0, Qt.UserRole)

    def goto_bookmark(self, item):
        toc = self.doc.get_toc(simple=False)
        k = item.data(0, Qt.UserRole)
        if k is None or k >= len(toc):
            return
        page, dest = toc[k][2], toc[k][3]
        if dest.get("kind") == fitz.LINK_URI:
            self.open_url(dest.get("uri", ""))
        elif page > 0:
            self.goto_page(page - 1, self.dest_y(page - 1, dest.get("to")))
        else:
            self.statusBar().showMessage("Das Ziel dieses Lesezeichens gibt es nicht mehr.", 4000)

    def dest_y(self, i, to):
        if not isinstance(to, fitz.Point) or to.y <= 40 or not 0 <= i < self.doc.page_count:
            return None
        return max(0, min((to * self.doc[i].rotation_matrix).y, self.page_items[i].h - 40))

    def add_bookmark(self):
        if not self.doc:
            return
        words = self.selected_text().replace("\n", " ").strip()
        title, ok = QInputDialog.getText(self, "Neues Lesezeichen", "Name:", QLineEdit.Normal,
                                         words[:80] or "Seite %d" % (self.current_page() + 1))
        if not ok or not title.strip():
            return
        page = self.selection[0][0] if self.selection else self.current_page()
        toc = self.doc.get_toc(simple=False)
        # hinter dem letzten Eintrag einsortieren, der nicht weiter hinten im Dokument liegt
        pos = next((k for k, e in enumerate(toc) if e[0] == 1 and e[2] > page + 1), len(toc))
        toc.insert(pos, [1, title.strip(), page + 1])
        self.checkpoint()
        self.doc.set_toc(toc, collapse=0)
        self.fill_toc()

    def rename_bookmark(self):
        if self.toc_tree.currentItem() is not None:
            self.toc_tree.editItem(self.toc_tree.currentItem(), 0)
        else:
            self.statusBar().showMessage("Bitte zuerst ein Lesezeichen anklicken.", 4000)

    def on_toc_item_changed(self, item, column):
        new = item.text(0).strip()
        old = item.data(0, Qt.UserRole + 1)
        if not new or new == old:
            self.update_panels()
            return
        toc = self.doc.get_toc(simple=False)
        k = item.data(0, Qt.UserRole)
        if k is None or k >= len(toc):
            return
        self.checkpoint()
        # nur den Namen ändern, damit Ziel, Farbe und Aufklappzustand erhalten bleiben
        self.doc.xref_set_key(toc[k][3]["xref"], "Title", fitz.get_pdf_str(new))
        self.update_panels()

    def delete_bookmark(self):
        k = self._toc_index()
        toc = self.doc.get_toc(simple=False) if self.doc else []
        if k is None or k >= len(toc):
            self.statusBar().showMessage("Bitte zuerst ein Lesezeichen anklicken.", 4000)
            return
        n = outline_span(toc, k) - k
        if n > 1 and QMessageBox.question(self, APP_NAME, "Das Lesezeichen und seine %d Untereinträge löschen?"
                                          % (n - 1)) != QMessageBox.Yes:
            return
        self.checkpoint()
        del toc[k:k + n]
        self.doc.set_toc(toc, collapse=0)
        self.fill_toc()

    def toc_menu(self, pos):
        if not self.doc:
            return
        m = QMenu(self)
        m.addAction("Neues Lesezeichen für die aktuelle Seite …", self.add_bookmark)
        if self.toc_tree.itemAt(pos) is not None:
            self.toc_tree.setCurrentItem(self.toc_tree.itemAt(pos))
            m.addAction("Umbenennen", self.rename_bookmark)
            m.addAction("Löschen", self.delete_bookmark)
        m.exec(self.toc_tree.viewport().mapToGlobal(pos))

    # ------------------------------------------------------------------ Kommentare
    def page_comments(self, i):
        """[(xref, Art, Text)] – je Seite gemerkt, damit große Dokumente flüssig bleiben"""
        if i not in self.comments_cache:
            out = []
            page = self.doc[i]
            if page.annot_xrefs():
                for a in page.annots():
                    kind = a.type[1]
                    text = (a.info.get("content") or "").strip()
                    if not text and kind in TEXT_MARKUP:
                        r = self.to_disp_rect(page, a.rect)
                        text = " ".join(w[1] for w in self.get_words(i) if r.contains(w[0].center()))
                    out.append((a.xref, KINDS.get(kind, kind), text, a.info.get("title") or ""))
            self.comments_cache[i] = out
        return self.comments_cache[i]

    def fill_comments(self):
        lst = self.comment_list
        lst.clear()
        n = 0
        for i in range(self.doc.page_count if self.doc else 0):
            for xref, kind, text, author in self.page_comments(i):
                head = "Seite %d · %s%s" % (i + 1, kind, " · " + author if author else "")
                it = QListWidgetItem(head + ("\n" + text[:200] if text else ""))
                it.setData(Qt.UserRole, (i, xref))
                it.setToolTip(text[:1000])
                lst.addItem(it)
                n += 1
        self.comment_count.setText("%d Kommentar%s" % (n, "" if n == 1 else "e") if n else
                                   "Keine Kommentare oder\nMarkierungen vorhanden.")

    def goto_comment(self, item):
        i, xref = item.data(Qt.UserRole)
        page = self.doc[i]
        a = self._annot_by_xref(page, xref)
        if a is None:
            return
        r = self.to_disp_rect(page, a.rect)
        self.set_tool("select")
        self.goto_page(i, max(0, r.top() - 80))
        self.select_annot(i, xref)

    def edit_comment(self, item):
        self.edit_annot_text(*item.data(Qt.UserRole))

    def comment_menu(self, pos):
        it = self.comment_list.itemAt(pos)
        if it is None:
            return
        i, xref = it.data(Qt.UserRole)
        m = QMenu(self)
        m.addAction("Anzeigen", lambda: self.goto_comment(it))
        m.addAction("Text bearbeiten …", lambda: self.edit_annot_text(i, xref))
        m.addAction("Löschen", lambda: self.delete_annot_xref(i, xref))
        m.exec(self.comment_list.viewport().mapToGlobal(pos))
