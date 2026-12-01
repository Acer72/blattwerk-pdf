"""Tests mit echten Mausereignissen. Start: python -m unittest discover tests"""
import os, sys, tempfile, time, unittest
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import fitz
import blattwerk as B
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
        self.w.modified = False; self.w.close(); self.w.deleteLater(); pump(.02)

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
            self.w.doc[1].set_rotation(rot); self.w.rebuild(); pump(.05)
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
        self.w.run_search("Zeile 3"); self.w.set_selection(0, 0, 3); self.w.close_doc()
        self.w.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Escape, Qt.NoModifier))
        self.w.clear_selection()

    def test_undo_memory_limited(self):
        s = [b"x" * 100] * 80
        B.MainWindow.trim_history(s); self.assertEqual(len(s), B.MAX_UNDO)
        old, B.UNDO_BUDGET = B.UNDO_BUDGET, 1000
        try:
            s = [b"x" * 400] * 9; B.MainWindow.trim_history(s); self.assertEqual(len(s), 2)
        finally:
            B.UNDO_BUDGET = old

    def test_undo_redo(self):
        self.w.add_shape(0, "rect", QRectF(50, 50, 50, 50)); self.w.undo()
        self.assertEqual(self.annots(), []); self.w.redo(); self.assertEqual(self.annots(), ["Square"])

    def test_failed_checkpoint_aborts(self):
        class Boom:
            def __getattr__(s, n): return getattr(d, n)
            def __getitem__(s, i): return d[i]
            def tobytes(s, **k): raise RuntimeError("x")
        d = self.w.doc; self.w.doc = Boom()
        with self.assertRaises(RuntimeError): self.w.add_shape(0, "rect", QRectF(50, 50, 50, 50))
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


if __name__ == "__main__":
    unittest.main()
