"""Tests mit echten Mausereignissen. Start: python -m unittest discover tests"""
import os, sys, tempfile, time, unittest
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import fitz
import blattwerk as B
import bw_undo as U
from PySide6.QtCore import Qt, QPointF, QRectF, QSettings, QByteArray, QEvent
from PySide6.QtGui import QImage, QKeyEvent
from PySide6.QtWidgets import QMessageBox, QDialog
from PySide6.QtTest import QTest

TMP = tempfile.mkdtemp()
B.QSettings = lambda *a: QSettings(os.path.join(TMP, "cfg.ini"), QSettings.IniFormat)
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
MESSAGES = []
for _n in ("warning", "critical", "information"):
    setattr(QMessageBox, _n, staticmethod(lambda *a, **k: MESSAGES.append(a[2])))
app = B.App([])


class FakeText:
    value = "Text"
    def __init__(self, *a, **k):
        self.size = type("S", (), {"value": lambda s: 12.0})()
        self.edit = type("E", (), {"setMinimumSize": lambda *a: None})()
    def exec(self): return QDialog.Accepted
    def text(self): return FakeText.value


B.TextDialog = FakeText


def pump(t=.15):
    end = time.time() + t
    while time.time() < end:
        app.processEvents()
        time.sleep(.005)


def make(name, n=3, **kw):
    d = fitz.open()
    for i in range(n):
        p = d.new_page()
        for k in range(20):
            p.insert_text((60, 60 + k * 16), "Seite %d Zeile %d Lorem ipsum" % (i + 1, k), fontsize=11)
    path = os.path.join(TMP, name)
    d.save(path, **kw)
    return path


class T(unittest.TestCase):
    def setUp(self):
        MESSAGES.clear()
        self.w = B.MainWindow(); self.w.resize(1280, 860); self.w.show()
        self.w.open_file(make("s.pdf"), ask=False); pump(); self.w.fit_page(); pump(.05)

    def tearDown(self):
        for st in self.w.states: st.modified = False
        self.w.close(); self.w.deleteLater(); pump(.02)

    def at(self, pg, x, y):
        return self.w.view.mapFromScene(self.w.page_items[pg].mapToScene(QPointF(x, y)))

    def drag(self, a, b, pg=0):
        vp, p, q = self.w.view.viewport(), self.at(pg, *a), self.at(pg, *b)
        QTest.mousePress(vp, Qt.LeftButton, Qt.NoModifier, p)
        for k in range(1, 6):
            QTest.mouseMove(vp, p + (q - p) * k / 5); app.processEvents()
        QTest.mouseRelease(vp, Qt.LeftButton, Qt.NoModifier, q); app.processEvents()

    def click(self, x, y):
        QTest.mouseClick(self.w.view.viewport(), Qt.LeftButton, Qt.NoModifier, self.at(0, x, y))

    def annots(self, i=0):
        p = self.w.doc[i]
        return [a.type[1] for a in p.annots()]

    def test_mouse_annotations(self):
        for tool, kind in (("highlight", "Highlight"), ("underline", "Underline"), ("strike", "StrikeOut"),
                           ("rect", "Square"), ("ellipse", "Circle"), ("line", "Line"), ("arrow", "Line"), ("ink", "Ink")):
            self.w.set_tool(tool); n = len(self.annots()); self.drag((70, 100), (200, 160))
            self.assertEqual(self.annots()[n:], [kind])

    def test_eraser(self):
        self.w.add_shape(0, "rect", QRectF(300, 500, 80, 80))
        self.w.set_tool("eraser"); self.click(340, 540)
        self.assertEqual(self.annots(), [])

    def test_image_and_signature(self):
        img = QImage(300, 100, QImage.Format_ARGB32); img.fill(Qt.blue)
        f = os.path.join(TMP, "i.png"); img.save(f)
        B.QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (f, ""))
        self.w.set_tool("image"); self.drag((300, 400), (400, 500))
        self.assertEqual(len(self.w.doc[0].get_images()), 1)
        self.w.settings.setValue("signature", QByteArray(B.fitz.Pixmap(f).tobytes("png")))
        self.w.set_tool("signature"); self.click(300, 700)
        self.assertEqual(self.w.render_page(0, 1).pixelColor(300, 700).name(), "#0000ff")

    def test_edit_text_unicode(self):
        FakeText.value = "Äöüß 12 € – „Zitat“ Привет"
        self.w.set_tool("edittext"); self.click(80, 57)
        t = self.w.doc[0].get_text()
        self.assertIn(FakeText.value, t)
        self.assertNotIn("Seite 1 Zeile 0 ", t)
        self.assertIn("Seite 1 Zeile 1 ", t)

    def test_edit_text_missing_glyph_changes_nothing(self):
        FakeText.value = "漢字"; before = self.w.doc[0].get_text()
        self.w.edit_existing_text(0, QPointF(80, 57))
        self.assertEqual(self.w.doc[0].get_text(), before)
        self.assertEqual(len(MESSAGES), 1); self.assertFalse(self.w.modified)

    def test_textbox_fits_page_edges_all_rotations(self):
        FakeText.value = "Langer Testtext mit € und „Zitat“"
        for rot in (0, 90, 180, 270):
            self.w.rotate_pages(90 if rot else 0, [1]); pump(.05)
            it = self.w.page_items[1]
            self.w.add_text_box(1, QPointF(it.w - 5, it.h - 5))
            p = self.w.doc[1]; a = list(p.annots())[-1]
            r = self.w.to_disp_rect(p, a.rect)
            self.assertTrue(QRectF(-1, -1, it.w + 2, it.h + 2).contains(r), (rot, r))
            # einzeilig: Darstellung des Feldes enthält Zeichen bis zum Textende
            self.assertIn("Zitat", a.get_text("text").replace("\n", " "))
            self.assertEqual(len(a.get_text("text").strip().split("\n")), 1)

    def test_password_kept(self):
        f = make("pw.pdf", encryption=fitz.PDF_ENCRYPT_AES_256, user_pw="geheim", owner_pw="o")
        B.QInputDialog.getText = staticmethod(lambda *a, **k: ("geheim", True))
        self.w.open_file(f, ask=False); self.w.add_shape(0, "rect", QRectF(50, 50, 50, 50)); self.w.undo(); self.w.redo()
        self.assertTrue(self.w.save())
        d = fitz.open(f); self.assertTrue(d.needs_pass); self.assertTrue(d.authenticate("geheim")); self.assertEqual(d.page_count, 3)
        self.w.open_file(make("s2.pdf"), ask=False); self.w.save()
        self.assertFalse(fitz.open(self.w.path).needs_pass)

    def test_close_with_selection(self):
        self.w.run_search("Zeile 3"); self.w.set_selection(0, 0, 3); self.w.modified = False; self.w.close_doc()
        self.w.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Escape, Qt.NoModifier))
        self.w.clear_selection()

    def test_undo_memory_limited(self):
        s = [b"x" * 100] * 80
        B.MainWindow.trim_history(s); self.assertEqual(len(s), U.MAX_UNDO)
        old, U.UNDO_BUDGET = U.UNDO_BUDGET, 1000
        try:
            s = [b"x" * 400] * 9; B.MainWindow.trim_history(s); self.assertEqual(len(s), 2)
        finally:
            U.UNDO_BUDGET = old

    def test_undo_redo(self):
        self.w.add_shape(0, "rect", QRectF(50, 50, 50, 50)); self.w.undo()
        self.assertEqual(self.annots(), []); self.w.redo(); self.assertEqual(self.annots(), ["Square"])

    def test_failed_checkpoint_aborts(self):
        class Boom:
            def __getattr__(s, n): return getattr(d, n)
            def __getitem__(s, i): return d[i]
            def tobytes(s, **k): raise RuntimeError("x")
            def journal_is_enabled(s): raise RuntimeError("x")
        d = self.w.doc; self.w.doc = Boom()
        with self.assertRaises(RuntimeError): self.w.add_shape(0, "rect", QRectF(50, 50, 50, 50))
        with self.assertRaises(RuntimeError): self.w.insert_blank()
        self.w.doc = d; self.assertEqual(self.annots(), [])

    def test_reorder(self):
        f = B.ThumbList.moved_order
        self.assertEqual(f(4, [0], 4), [1, 2, 3, 0]); self.assertEqual(f(4, [3], 0), [3, 0, 1, 2])
        self.assertEqual(f(5, [1, 3], 5), [0, 2, 4, 1, 3]); self.assertEqual(f(3, [1], 1), [0, 1, 2])
        class Drop:
            def source(s): return tl
            def position(s): return QPointF(20, tl.visualItemRect(tl.item(2)).bottom() - 2)
            def setDropAction(s, a): pass
            def accept(s): pass
        tl = self.w.thumbs; tl.resize(200, 800); pump(.05); tl.setCurrentRow(0)
        tl.dropEvent(Drop()); pump()
        self.assertEqual([self.w.doc[i].get_text()[:7] for i in range(3)], ["Seite 2", "Seite 3", "Seite 1"])
        self.assertEqual(tl.count(), 3)

    def test_thumbs_lazy(self):
        self.w.open_file(make("big.pdf", 200), ask=False); pump(.6)
        self.assertTrue(0 < len(self.w.thumb_done) < 40, len(self.w.thumb_done))
        self.w.thumbs.scrollToBottom(); pump(.5); self.assertIn(199, self.w.thumb_done)

    def test_render_cache_limited(self):
        old, B.RENDER_BUDGET = B.RENDER_BUDGET, 1
        try:
            for it in self.w.page_items: it.cache = (1, self.w.render_page(it.index, 1)); self.w.note_cached(it)
            self.assertLessEqual(len(self.w.cached), 2)
        finally:
            B.RENDER_BUDGET = old

    def test_rotate_given_page(self):
        self.w.rotate_pages(90, [2]); self.assertEqual([p.rotation for p in self.w.doc], [0, 0, 90])

    def test_redact_removes_whiteout_keeps(self):
        self.w.redact(0, QRectF(50, 48, 300, 14)); self.assertNotIn("Zeile 0 ", self.w.doc[0].get_text())
        self.w.whiteout(1, QRectF(50, 48, 300, 14)); self.assertIn("Zeile 0 ", self.w.doc[1].get_text())

    def state(self):
        d = self.w.doc
        return [(hash(p.get_pixmap(dpi=40).samples), p.rotation, [a.type[1] for a in p.annots()]) for p in d]

    def test_undo_mixed_steps(self):
        """Kleine (Journal) und große (Kopie) Schritte gemischt, komplett zurück und wieder vor."""
        import random
        w = self.w; rnd = random.Random(7); R = QRectF
        other = fitz.open(); other.new_page().insert_text((50, 50), "fremd")
        FakeText.value = "Neu € text"
        def red(): w.checkpoint(); p = w.doc[0]; p.add_redact_annot((50, 48, 300, 62), fill=(0, 0, 0)); p.apply_redactions(); w.refresh_page(0)
        def ins(): w.checkpoint(); w.doc.insert_pdf(other, start_at=1); w.rebuild()
        ops = [lambda: w.add_shape(0, "rect", R(rnd.randint(50, 300), 400, 60, 60)),
               lambda: w.add_ink(0, [QPointF(10, 10), QPointF(99, 90)]), lambda: w.whiteout(0, R(60, 60, 40, 40)),
               lambda: w.rotate_pages(90, [0]), lambda: w.add_text_box(0, QPointF(90, 300)),
               lambda: w.delete_annot_xref(0, w.doc[0].annot_xrefs()[0][0]) if w.doc[0].annot_xrefs() else w.insert_blank(),
               lambda: w.edit_existing_text(0, QPointF(80, 57)), lambda: w.add_line(0, QPointF(9, 9), QPointF(99, 200), True),
               red, ins, w.insert_blank, lambda: w.doc.page_count > 1 and w.delete_pages([1]), lambda: w.move_page(1)]
        hist = [self.state()]
        for k in range(45):
            n = len(w.undo_stack); rnd.choice(ops)()
            if len(w.undo_stack) > n: hist.append(self.state())
        self.assertEqual(len(hist), len(w.undo_stack) + 1); self.assertGreater(len(hist), 30)
        kinds = {type(e).__name__ for e in w.undo_stack}; self.assertEqual(kinds, {"Snap", "Step"})
        for rounds in range(2):
            for h in reversed(hist[:-1]): w.undo(); self.assertEqual(self.state(), h)
            self.assertFalse(w.undo_stack)
            for h in hist[1:]: w.redo(); self.assertEqual(self.state(), h)
            self.assertFalse(w.redo_stack)
        # neuer Schritt nach Rückgängig verwirft das Wiederholen; Speichern stört den Verlauf nicht
        w.undo(); w.undo(); w.add_shape(0, "ellipse", R(90, 500, 60, 60)); self.assertFalse(w.redo_stack)
        w.path = os.path.join(TMP, "u.pdf"); self.assertTrue(w.save()); w.undo(); self.assertEqual(self.state(), hist[-3])
        self.assertEqual(fitz.open(w.path).page_count, w.doc.page_count)

    def test_reading_rotated_page_with_journal(self):
        w = self.w; plain = [x[1] for x in w.get_words(0)]; hit = w.page_search(0, "Zeile 4")[0]
        for k in range(4):
            w.rotate_pages(90, [0]); self.assertTrue(w.doc.journal_is_enabled())
            self.assertEqual([x[1] for x in w.get_words(0)], plain)
            r = w.page_search(0, "Zeile 4")[0]; p = w.doc[0]
            back = B.fitz_to_qrect(w.to_unrot_rect(p, r)); self.assertLess(abs(back.x() - hit.x()) + abs(back.y() - hit.y()), 2)
            u = w.get_words(0)[0][4]; self.assertLess(abs(u.x0 - 60), 2)
            list(p.widgets()); p.get_links(); self.annots(0)
            FakeText.value = "gedreht%d" % k; c = w.page_search(0, "Seite 1 Zeile 1 ")[0].center(); n = len(w.undo_stack)
            w.edit_existing_text(0, c); self.assertIn(FakeText.value, w.snapshot()[0].get_text()); w.undo()
        f = os.path.join(TMP, "ex.pdf"); B.QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (f, ""))
        w.rotate_pages(90, [0]); w.extract_pages(); self.assertEqual(fitz.open(f).page_count, 1)

    def test_light_step_is_fast_on_big_documents(self):
        self.w.open_file(make("big8.pdf", 800), ask=False); pump(.3)
        self.w.add_shape(0, "rect", QRectF(50, 50, 50, 50))
        t = time.time()
        for k in range(10): self.w.add_shape(0, "rect", QRectF(50, 50, 50, 50))
        for k in range(10): self.w.undo()
        self.assertLess((time.time() - t) / 20, .1)

    def test_protection_kept_incl_owner_password(self):
        f = make("own.pdf", encryption=fitz.PDF_ENCRYPT_AES_256, user_pw="u", owner_pw="o", permissions=4)
        B.QInputDialog.getText = staticmethod(lambda *a, **k: ("u", True))
        self.w.open_file(f, ask=False); self.w.insert_blank(); self.w.add_shape(0, "rect", QRectF(50, 50, 50, 50)); self.w.save()
        d = fitz.open(f); self.assertEqual(d.authenticate("o"), 4); self.assertEqual(d.page_count, 4)
        d = fitz.open(f); d.authenticate("u"); self.assertFalse(d.permissions & fitz.PDF_PERM_MODIFY)

    def test_annots_move_resize_delete(self):
        """Auswählen, ziehen, Größe ändern, Entf, rückgängig – alle Arten, alle Drehungen."""
        w = self.w; Rc = QRectF(200, 400, 80, 60); FakeText.value = "Hallo"
        make_ = {"Square": lambda: w.add_shape(0, "rect", Rc), "Circle": lambda: w.add_shape(0, "ellipse", Rc),
                 "Line": lambda: w.add_line(0, Rc.topLeft(), Rc.bottomRight(), True),
                 "Ink": lambda: w.add_ink(0, [Rc.topLeft(), QPointF(240, 460), Rc.bottomRight()]),
                 "FreeText": lambda: w.add_text_box(0, QPointF(200, 420)), "Text": lambda: w.add_note(0, Rc.center())}
        e = fitz.open(); e.new_page(); f = os.path.join(TMP, "leer.pdf"); e.save(f); w.open_file(f, ask=False); pump(.05); w.fit_page()
        w.set_tool("select")
        for rot in range(4):
            for kind, f in make_.items():
                f(); p = w.doc[0]; a = list(p.annots())[-1]; self.assertEqual(a.type[1], kind); x = a.xref
                r0 = w.to_disp_rect(p, a.rect); c = r0.center(); before = self.state(); n = len(w.undo_stack)
                self.click(c.x(), c.y()); self.assertEqual(w.annot_sel, (0, x)); self.assertEqual(len(w.undo_stack), n)
                self.drag((c.x(), c.y()), (c.x() + 60, c.y() + 40))
                p = w.doc[0]; a = w._annot_by_xref(p, x); r1 = w.to_disp_rect(p, a.rect)
                for u, v in ((r1.x() - r0.x(), 60), (r1.y() - r0.y(), 40), (r1.width(), r0.width()), (r1.height(), r0.height())):
                    self.assertAlmostEqual(u, v, delta=2, msg=(rot, kind))
                # an der neuen Stelle sichtbar, an der alten nicht mehr
                def ink(r):
                    pm = w.doc[0].get_pixmap(clip=B.qrect_to_fitz(r)); return len(set(pm.samples)) > 1
                self.assertTrue(ink(r1), (rot, kind)); self.assertFalse(ink(QRectF(r0.x(), r0.y(), 55, 35) & r0), (rot, kind))
                self.assertEqual(len(w.undo_stack), n + 1)
                if kind != "Text":
                    self.drag((r1.right(), r1.bottom()), (r1.right() + 50, r1.bottom() + 30))
                    p = w.doc[0]; a = w._annot_by_xref(p, x); r2 = w.to_disp_rect(p, a.rect)
                    self.assertAlmostEqual(r2.width(), r1.width() + 50, delta=3, msg=(rot, kind))
                    self.assertAlmostEqual(r2.height(), r1.height() + 30, delta=3, msg=(rot, kind))
                    for k in range(3):  # mehrfaches Ändern darf die Form nicht wachsen lassen
                        w.apply_annot_rect(0, x, r2, r2, True)
                    p = w.doc[0]; a = w._annot_by_xref(p, x); r3 = w.to_disp_rect(p, a.rect)
                    self.assertAlmostEqual(r3.width(), r2.width(), delta=1, msg=(rot, kind))
                    for k in range(4): w.undo()
                w.undo(); self.assertEqual(self.state(), before, (rot, kind))
                w.select_annot(0, x); QTest.keyClick(w.view.viewport(), Qt.Key_Delete); pump(.02)
                self.assertNotIn(x, [a[0] for a in w.doc[0].annot_xrefs()], (rot, kind))
            w.rotate_pages(90, [0]); w.fit_page(); pump(.05)

    def test_annot_on_cropped_page_moves(self):
        w = self.w; w.doc[0].set_cropbox(fitz.Rect(80, 90, 500, 700)); w.rebuild(); w.add_shape(0, "rect", QRectF(100, 400, 60, 60))
        w.rotate_pages(90, [0]); p = w.doc[0]; a = next(p.annots()); x = a.xref; r = w.to_disp_rect(p, a.rect)
        w.apply_annot_rect(0, x, r, r.translated(30, 20), False); p = w.doc[0]; r2 = w.to_disp_rect(p, next(p.annots()).rect)
        self.assertAlmostEqual(r2.x() - r.x(), 30, delta=.1); self.assertAlmostEqual(r2.y() - r.y(), 20, delta=.1)

    def test_foreign_stamp_keeps_look(self):
        w = self.w; pix = fitz.Pixmap(fitz.csRGB, (0, 0, 40, 20)); pix.clear_with(90)
        p = w.doc[0]; x = p.add_stamp_annot((300, 400, 400, 450), stamp=pix).xref; w.rebuild(); r = w.to_disp_rect(p, w._annot_by_xref(p, x).rect)
        w.apply_annot_rect(0, x, r, QRectF(300, 500, 200, 100), True)
        self.assertEqual(w.render_page(0, 1).pixelColor(400, 550).red(), 90)

    def test_highlight_click_selects_drag_selects_text(self):
        w = self.w; w.add_markup(0, "highlight", [fitz.Rect(60, 48, 200, 62)]); w.set_tool("select")
        self.click(100, 56); self.assertIsNotNone(w.annot_sel)
        self.drag((70, 56), (150, 56)); self.assertIn("Seite", w.selected_text()); self.assertEqual(self.annots(), ["Highlight"])
        self.click(100, 56); w.delete_selected_annot(); self.assertEqual(self.annots(), [])

    def test_links(self):
        w = self.w; w.set_tool("select"); asked = []
        for rot in (0, 1):
            w.add_link(0, QRectF(300, 300, 80, 20), "page", 2); self.click(340, 310); pump(.05)
            self.assertEqual(w.current_page(), 2); w.goto_page(0); pump(.05)
            w.add_link(0, QRectF(300, 350, 80, 20), "url", "example.org/a"); w.open_url = asked.append
            self.click(340, 360); self.assertEqual(asked[-1], "https://example.org/a")
            for l in list(w.get_links(0)): w.delete_link(0, l[1]["xref"])
            self.assertEqual(w.get_links(0), []); w.rotate_pages(90, [0]); w.fit_page(); pump(.05)
        del w.open_url; opened = []
        B.LinkMixin.open_url.__globals__["QDesktopServices"] = type("D", (), {"openUrl": staticmethod(opened.append)})
        w.open_url("file:///etc/passwd"); w.open_url("javascript:alert(1)"); self.assertEqual(len(MESSAGES), 2); self.assertEqual(opened, [])
        w.follow_link({"kind": fitz.LINK_LAUNCH, "file": "x.exe"}); self.assertEqual(len(MESSAGES), 3)

    def test_tabs(self):
        w = self.w; w.add_shape(0, "rect", QRectF(50, 50, 50, 50)); w.run_search("Zeile 3"); z = w.zoom
        self.assertTrue(w.open_file(make("zwei.pdf", 2))); pump(); self.assertEqual(w.tabs.count(), 2)
        self.assertEqual((w.doc.page_count, w.thumbs.count(), w.undo_stack, w.search_term, w.search_edit.text()), (2, 2, [], "", ""))
        w.insert_blank(); self.assertEqual(w.doc.page_count, 3); w.rotate_pages(90, [0])
        w.tabs.setCurrentIndex(0); pump(.05)
        self.assertEqual((w.doc.page_count, len(w.undo_stack), w.search_edit.text(), w.zoom), (3, 1, "Zeile 3", z))
        self.assertTrue(w.tabs.tabText(0).endswith("•")); w.undo(); self.assertEqual(self.annots(), [])
        w.open_file(os.path.join(TMP, "zwei.pdf")); self.assertEqual((w.tabs.count(), w.tabs.currentIndex()), (2, 1))
        w.tabs.tabBar().moveTab(1, 0); self.assertIs(w.states[w.tabs.currentIndex()], w.st)
        w.undo(); w.undo(); self.assertEqual(w.doc.page_count, 2)
        old = QMessageBox.question; QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Cancel)
        try: self.assertFalse(w.close_tab()); self.assertEqual(w.tabs.count(), 2)
        finally: QMessageBox.question = old
        w.modified = False; self.assertTrue(w.close_tab()); self.assertEqual((w.tabs.count(), w.doc.page_count), (1, 3)); pump(.05)
        w.modified = False; self.assertTrue(w.close_tab()); self.assertIsNone(w.doc); self.assertFalse(w.a_save.isEnabled())
        w.open_file(make("drei.pdf", 1)); pump(.05); self.assertEqual((w.tabs.count(), w.doc.page_count), (1, 1))

    def test_bookmarks(self):
        w = self.w; w.side.setCurrentWidget(w.toc_page); w.add_shape(0, "rect", QRectF(50, 50, 50, 50)); w.rotate_pages(90, [1]); pump(.05); w.goto_page(0)
        names = iter(["Kapitel – € 1", "Anhang", "Mitte"])
        B.QInputDialog.getText = staticmethod(lambda *a, **k: (next(names), True))
        w.add_bookmark(); w.goto_page(2); pump(.05); w.add_bookmark(); w.goto_page(1); pump(.05); w.add_bookmark()
        toc = lambda: [e[1:3] for e in w.doc.get_toc()]
        self.assertEqual(toc(), [["Kapitel – € 1", 1], ["Mitte", 2], ["Anhang", 3]])
        w.toc_tree.topLevelItem(1).setText(0, "Änderung"); pump(); self.assertEqual(toc()[1], ["Änderung", 2])
        w.goto_page(0); w.goto_bookmark(w.toc_tree.topLevelItem(2)); pump(.05); self.assertEqual(w.current_page(), 2)
        w.toc_tree.setCurrentItem(w.toc_tree.topLevelItem(0)); w.delete_bookmark(); self.assertEqual(len(toc()), 2)
        w.undo(); self.assertEqual(len(toc()), 3); w.undo(); self.assertEqual(toc()[1][0], "Mitte"); pump()
        self.assertEqual(w.toc_tree.topLevelItem(1).text(0), "Mitte")
        w.undo(); w.undo(); w.undo(); self.assertEqual(toc(), []); w.undo(); w.undo(); self.assertEqual(self.annots(), [])
        w.checkpoint(); w.doc.set_toc([[1, "A", 1], [2, "A1", 2], [3, "A1a", 2], [1, "B", 3]]); w.rebuild(); pump(); w.save()
        self.assertEqual(w.toc_tree.topLevelItem(0).child(0).child(0).text(0), "A1a")
        w.toc_tree.setCurrentItem(w.toc_tree.topLevelItem(0)); w.delete_bookmark(); self.assertEqual(toc(), [["B", 3]])
        w.delete_pages([2]); pump(); w.goto_bookmark(w.toc_tree.topLevelItem(0))  # Ziel fehlt: kein Absturz

    def test_comment_list(self):
        w = self.w; w.side.setCurrentWidget(w.comment_page)
        w.add_markup(2, "highlight", [fitz.Rect(60, 48, 120, 62)]); FakeText.value = "Bitte prüfen"; w.add_note(1, QPointF(300, 500)); pump()
        texts = [w.comment_list.item(k).text() for k in range(w.comment_list.count())]
        self.assertEqual(len(texts), 2); self.assertIn("Seite 2 · Notiz", texts[0]); self.assertIn("Bitte prüfen", texts[0])
        self.assertIn("Seite 3", texts[1]); self.assertIn("Seite 3 ", texts[1])
        w.goto_comment(w.comment_list.item(1)); pump(.05); self.assertEqual(w.annot_sel[0], 2); self.assertEqual(w.current_page(), 2)
        FakeText.value = "neu"; w.edit_comment(w.comment_list.item(0)); pump(); self.assertIn("neu", w.comment_list.item(0).text())
        w.delete_selected_annot(); w.undo(); w.undo(); w.undo(); w.undo(); pump(); self.assertEqual(w.comment_list.count(), 0)

    def fields(self, i=0):
        p = self.w.doc[i]; return {x.field_name: (x.field_value, B.fitz.Rect(x.rect)) for x in p.widgets()}

    def test_forms_create_fill_arrange(self):
        w = self.w
        for rot in range(4):
            w.add_field(0, "field_text", QRectF(300, 420, 150, 20), name="Name")
            w.add_field(0, "field_text", QRectF(300, 450, 150, 60), name="Text", multiline=True)
            w.add_field(0, "field_check", QRectF(300, 520, 16, 16), name="Ja")
            w.add_field(0, "field_combo", QRectF(300, 545, 150, 20), name="Wahl", choices=["Rot", "Grün"])
            w.set_tool("select"); self.click(380, 430); pump(.03)
            self.assertIsNotNone(w.editor); QTest.keyClicks(w.editor.widget, "Max"); w.zoom_by(1.2); w.zoom_by(1 / 1.2)
            QTest.keyClick(w.editor.widget, Qt.Key_Tab); pump(.03)
            self.assertEqual(self.fields()["Name"][0], "Max"); self.assertTrue(w.editor.multiline)
            w.editor.widget.setPlainText("Zeile 1\nZeile € 2"); self.click(308, 528); pump(.03)
            self.assertEqual(self.fields()["Text"][0].replace("\r", "\n"), "Zeile 1\nZeile € 2"); self.assertEqual(self.fields()["Ja"][0], "Yes")
            self.click(308, 528); self.assertEqual(self.fields()["Ja"][0], "Off")
            self.click(380, 555); pump(.03); w.editor.widget.setCurrentIndex(1); w.editor.widget.hidePopup(); w.finish_editor()
            self.assertEqual(self.fields()["Wahl"][0], "Grün")
            w.undo(); self.assertNotEqual(self.fields()["Wahl"][0], "Grün"); w.redo(); self.assertEqual(self.fields()["Wahl"][0], "Grün")
            self.click(380, 430); pump(.03); QTest.keyClicks(w.editor.widget, "x"); QTest.keyClick(w.editor.widget, Qt.Key_Escape)
            self.assertEqual(self.fields()["Name"][0], "Max")
            w.set_tool("field_edit"); self.click(380, 430); self.assertIsNotNone(w.annot_sel); self.drag((380, 430), (400, 440))
            p = w.doc[0]; r = w.to_disp_rect(p, self.fields()["Name"][1]); self.assertAlmostEqual(r.x(), 320, delta=2); self.assertAlmostEqual(r.y(), 430, delta=2)
            w.delete_selected_annot(); self.assertNotIn("Name", self.fields())
            f = os.path.join(TMP, "form%d.pdf" % rot); w.path = f; self.assertTrue(w.save()); d = fitz.open(f)
            self.assertEqual([(x.field_name, x.field_value) for p in d for x in p.widgets()][1:], [("Ja", "Off"), ("Wahl", "Grün")])
            for k in range(len(w.undo_stack)): w.undo()
            self.assertEqual(self.fields(), {})
            for k in range(rot + 1): w.doc[0].rotation
            w.rotate_pages(90 * (rot + 1), [0]); w.fit_page(); pump(.05)
            w.undo_stack.clear()

    def test_pending_input_saved(self):
        w = self.w; w.add_field(0, "field_text", QRectF(300, 420, 150, 20), name="N"); w.save(); w.set_tool("select")
        self.click(380, 430); pump(.03); w.editor.widget.setText("offen"); self.assertTrue(w.save())
        d = fitz.open(w.path); self.assertEqual([x.field_value for p in d for x in p.widgets()], ["offen"])

    def test_radio_exclusive(self):
        w = self.w
        for k in range(2): w.add_field(0, "field_check", QRectF(300, 420 + 30 * k, 16, 16), name="r%d" % k)
        w.checkpoint(); d = w.doc; p = d[0]; xs = [x.xref for x in p.widgets()]; par = d.get_new_xref()
        d.update_object(par, "<</FT/Btn/Ff 49152/T(r)/V/Off/Kids[%d 0 R %d 0 R]>>" % tuple(xs))
        for k, x in enumerate(xs):
            on, off = d.xref_get_key(x, "AP/N/Yes")[1], d.xref_get_key(x, "AP/N/Off")[1]
            d.xref_set_key(x, "AP", "<</N<</o%d %s/Off %s>>>>" % (k, on, off)); d.xref_set_key(x, "Parent", "%d 0 R" % par)
            for key in ("T", "FT", "Ff", "V"): d.xref_set_key(x, key, "null")
        w.rebuild(); w.set_tool("select"); self.click(308, 428); self.click(308, 458)
        p = w.doc[0]; self.assertEqual([x.field_value for x in p.widgets()], ["Off", "o1"])

    def test_protection_set_change_remove(self):
        w = self.w; w.add_shape(0, "rect", QRectF(50, 50, 50, 50))
        w.set_protection("auf", "chef", {"print", "copy"}); self.assertTrue(w.save()); w.add_shape(0, "rect", QRectF(50, 50, 50, 50)); w.save()
        d = fitz.open(w.path); self.assertEqual(d.authenticate("auf"), 2); pm = d.permissions
        self.assertTrue(pm & fitz.PDF_PERM_PRINT and pm & fitz.PDF_PERM_COPY); self.assertFalse(pm & fitz.PDF_PERM_MODIFY or pm & fitz.PDF_PERM_ANNOTATE)
        self.assertEqual(fitz.open(w.path).authenticate("chef"), 4)
        # nur mit dem Rechte-Passwort änderbar
        f = w.path; w.close_tab(); B.QInputDialog.getText = staticmethod(lambda *a, **k: ("auf", True)); w.open_file(f); pump(.05)
        self.assertIn("nicht erlaubt", w.protection_text()); w.unprotect(); self.assertIsNone(w.protection); self.assertEqual(len(MESSAGES), 1)
        B.QInputDialog.getText = staticmethod(lambda *a, **k: ("chef", True)); w.unprotect(); self.assertEqual(w.protection, {}); w.save()
        self.assertFalse(fitz.open(f).needs_pass); self.assertEqual(fitz.open(f).page_count, 3)
        # nur Einschränkungen: öffnet ohne Passwort, niemand bekommt automatisch alle Rechte
        w.set_protection("", "", {"print"}); w.save(); d = fitz.open(f); self.assertFalse(d.needs_pass); self.assertFalse(d.permissions & fitz.PDF_PERM_COPY)

    def test_protect_dialog_checks(self):
        from bw_security import ProtectDialog
        d = ProtectDialog(self.w); self.assertIsNotNone(d.problem()); d.user.setText("a"); self.assertIn("überein", d.problem())
        d.user2.setText("a"); self.assertIsNone(d.problem()); d.checks["copy"].setChecked(False); d.owner.setText("a"); d.owner2.setText("a")
        self.assertIn("verschieden", d.problem())

    def test_properties(self):
        w = self.w; w.add_shape(0, "rect", QRectF(50, 50, 50, 50))
        w.set_properties({"title": "Täst – €", "author": "Wir", "subject": "", "keywords": ""}); self.assertEqual(w.doc.metadata["title"], "Täst – €")
        self.assertEqual(self.annots(), ["Square"]); w.undo(); self.assertFalse(w.doc.metadata["title"]); w.redo(); w.save()
        self.assertEqual(fitz.open(w.path).metadata["author"], "Wir")
        w.set_properties({"title": "", "author": "", "subject": "", "keywords": ""}, strip=True); w.save()
        self.assertFalse(any(v for k, v in fitz.open(w.path).metadata.items() if k not in ("format",)))
        dlg = []; import bw_security as S; old = S.PropertiesDialog.exec; S.PropertiesDialog.exec = lambda s: dlg.append(s) or 0
        try: w.properties_dialog(); self.assertEqual(len(dlg), 1)
        finally: S.PropertiesDialog.exec = old


if __name__ == "__main__":
    unittest.main()
