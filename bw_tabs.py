# -*- coding: utf-8 -*-
"""Mehrere Dokumente in Tabs.

Alles, was zu einem einzelnen Dokument gehört, liegt in einem DocState. Das Hauptfenster
greift wie bisher über self.doc, self.zoom usw. darauf zu – gemeint ist immer der sichtbare Tab.
"""

import os
from collections import deque

from PySide6.QtCore import QTimer


class DocState:
    def __init__(self, view):
        self.view = view
        self.doc = None
        self.path = None
        self.password = None
        self.protection = None       # None = Schutz wie in der Datei, sonst dict (siehe bw_security)
        self.owner_auth = False      # Passwort für alle Rechte wurde richtig eingegeben
        self.modified = False
        self.was_modified = False
        self.undo_stack = []
        self.redo_stack = []
        self.open_step = None
        self.page_items = []
        self.page_tops = []
        self.cached = deque()
        self.words_cache = {}
        self.links_cache = {}
        self.fields_cache = {}
        self.comments_cache = {}
        self.annot_sel = None
        self.annot_box = None
        self.zoom = 1.0
        self.drag = None
        self.hand_press = None
        self.selection = []          # [(page_index, [word tuples])]
        self.sel_items = []
        self.search_term = ""
        self.search_hits = []        # [(page_index, QRectF)]
        self.search_pos = -1
        self.search_items = []


def _delegate(name):
    return property(lambda self: getattr(self.st, name), lambda self, v: setattr(self.st, name, v))


class TabMixin:
    """Erwartet: self.tabs (QTabWidget), self.st (aktueller DocState), self.states (je Tab einer)."""

    def init_tabs(self):
        self.st = self.new_state()
        self.states = [self.st]
        self.tabs.addTab(self.st.view, "Start")
        self.tabs.currentChanged.connect(self.on_tab_changed)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.tabBar().tabMoved.connect(self.on_tab_moved)

    def new_state(self):
        view = self.make_view()
        return DocState(view)

    def later(self, func):
        """Wie QTimer.singleShot(0), aber nur, wenn dann noch derselbe Tab sichtbar ist."""
        st = self.st
        QTimer.singleShot(0, lambda: func() if st is self.st and st.doc is not None else None)

    def open_tab(self):
        """Tab für ein neues Dokument: den leeren Starttab wiederverwenden oder einen neuen anlegen."""
        if self.st.doc is None:
            return
        st = self.new_state()
        self.states.append(st)
        self.tabs.addTab(st.view, "")
        self.tabs.setCurrentWidget(st.view)

    def on_tab_moved(self, a, b):
        self.states.insert(b, self.states.pop(a))

    def on_tab_changed(self, index):
        if not (0 <= index < len(self.states)) or self.states[index] is self.st:
            return
        self.leave_document()
        for it in self.st.cached:    # nur der sichtbare Tab behält gerenderte Seiten
            it.cache = None
        self.st.cached.clear()
        self.st = self.states[index]
        self.enter_document()

    def close_tab(self, index=None):
        """Schließt einen Tab; False, wenn der Nutzer abbricht."""
        if index is None or isinstance(index, bool):
            index = self.tabs.currentIndex()
        if self.states[index] is not self.st:
            self.tabs.setCurrentIndex(index)
        if not self.maybe_save():
            return False
        self.leave_document()
        self.drop_document()
        if len(self.states) > 1:
            view = self.st.view
            self.states.pop(index)
            self.tabs.blockSignals(True)
            self.tabs.removeTab(index)
            self.tabs.blockSignals(False)
            self.st = self.states[self.tabs.currentIndex()]
            view.deleteLater()
        self.enter_document()
        return True

    def update_tab_titles(self):
        for k, st in enumerate(self.states):
            name = "Start" if st.doc is None else os.path.basename(st.path) if st.path else "Unbenannt"
            self.tabs.setTabText(k, name.replace("&", "&&") + (" •" if st.modified else ""))
            self.tabs.setTabToolTip(k, st.path or "")

    def find_open(self, path):
        real = os.path.realpath(path)
        return next((k for k, st in enumerate(self.states) if st.path and os.path.realpath(st.path) == real), None)


for _name in vars(DocState(None)):
    setattr(TabMixin, _name, _delegate(_name))
