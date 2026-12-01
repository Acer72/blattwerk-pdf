# -*- coding: utf-8 -*-
"""PDF-Funktionen ohne Oberfläche: Kopfzeilen, Wasserzeichen, Zuschnitt, Verkleinern, Aufteilen, Export,
Schwärzen, Vergleich. Alle Funktionen arbeiten auf einem fitz.Document."""

import difflib
import math
import os
import re
from datetime import date

import fitz


def parse_ranges(text, count):
    """"1-3, 5, 8-" → [[0,1,2],[4],[7,…]] (je Angabe eine Gruppe). ValueError bei Unsinn."""
    groups = []
    for part in re.split(r"[,;]", text):
        part = part.strip()
        if not part:
            continue
        m = re.match(r"^(\d*)\s*(?:([-–])\s*(\d*))?$", part)
        if not m or not (m.group(1) or m.group(3)):
            raise ValueError("„%s“ ist keine gültige Seitenangabe." % part)
        a = int(m.group(1) or 1)
        b = a if not m.group(2) else int(m.group(3) or count)
        if not 1 <= a <= b <= count:
            raise ValueError("„%s“ passt nicht – das Dokument hat %d Seite%s." % (part, count, "" if count == 1 else "n"))
        groups.append(list(range(a - 1, b)))
    if not groups:
        raise ValueError("Bitte Seiten angeben, zum Beispiel 1-3, 5")
    return groups


def parse_pages(text, count):
    """Wie parse_ranges, aber als eine Liste; leer oder „alle“ = alle Seiten."""
    if not text.strip() or text.strip().lower() == "alle":
        return list(range(count))
    return sorted({p for g in parse_ranges(text, count) for p in g})


# ---------------------------------------------------------------------------- Text auf Seiten

class PageWriter:
    """Schreibt Text mit eingebetteter Schrift (Umlaute, €, Anführungszeichen) auf viele Seiten."""

    def __init__(self, font="helv"):
        self.font = fitz.Font(font)
        self.name = "BW" + font
        self.buffer = self.font.buffer

    def missing(self, text):
        return sorted({c for c in text if c not in "\n\t" and not self.font.has_glyph(ord(c))})

    def width(self, text, size):
        return self.font.text_length(text, fontsize=size)

    def write(self, page, pt, text, size, color=(0, 0, 0), opacity=1, angle=0, overlay=True):
        """pt = Grundlinie links in Anzeige-Koordinaten; angle = Grad gegen den Uhrzeigersinn um pt."""
        page.insert_font(fontname=self.name, fontbuffer=self.buffer)
        p = fitz.Point(pt) * page.derotation_matrix
        morph = (p, fitz.Matrix(page.rotation + angle)) if (page.rotation + angle) % 360 else None
        page.insert_text(p, text, fontsize=size, fontname=self.name, color=color, morph=morph,
                         fill_opacity=opacity, stroke_opacity=opacity, overlay=overlay)


def fill_placeholders(text, number, total, filename, day=None):
    day = day or date.today()
    return (text.replace("{seite}", str(number)).replace("{seiten}", str(total))
            .replace("{datum}", day.strftime("%d.%m.%Y")).replace("{datei}", filename))


def add_header_footer(doc, pages, texts, size=10, margin=28, start=1, filename="", color=(0, 0, 0)):
    """texts: {("oben"|"unten", "links"|"mitte"|"rechts"): Text mit Platzhaltern}"""
    w = PageWriter()
    total = start + len(pages) - 1
    for n, i in enumerate(pages):
        page = doc[i]
        r = page.rect
        for (v, h), text in texts.items():
            t = fill_placeholders(text, start + n, total, filename)
            if not t.strip():
                continue
            tw = w.width(t, size)
            x = {"links": margin, "mitte": (r.width - tw) / 2, "rechts": r.width - margin - tw}[h]
            y = margin if v == "oben" else r.height - margin + size * 0.7
            w.write(page, (x, y), t, size, color)


def add_watermark(doc, pages, text, size=0, color=(0.6, 0.6, 0.6), opacity=0.3, angle=45, overlay=True):
    w = PageWriter("hebo")
    for i in pages:
        page = doc[i]
        r = page.rect
        a = math.radians(angle)
        unit = w.width(text, 1) or 1
        s = size
        if not s:   # automatisch: so groß, dass der Text die Seite gut füllt, aber nicht übersteht
            fit_w = r.width * 0.85 / max(0.01, unit * abs(math.cos(a)) + abs(math.sin(a)))
            fit_h = r.height * 0.85 / max(0.01, unit * abs(math.sin(a)) + abs(math.cos(a)))
            s = min(fit_w, fit_h, 160)
        half, up = unit * s / 2, s * 0.35
        # Textmitte auf die Seitenmitte legen (Anzeige-Koordinaten, y nach unten)
        x = r.width / 2 - half * math.cos(a) + up * math.sin(a)
        y = r.height / 2 + half * math.sin(a) + up * math.cos(a)
        w.write(page, (x, y), text, s, color, opacity, angle, overlay)


# ---------------------------------------------------------------------------- Zuschneiden

def set_raw_cropbox(page, value):
    page.parent.xref_set_key(page.xref, "CropBox", value)


def crop_page(page, unrot):
    """Sichtbaren Bereich festlegen; unrot = Rechteck in ungedrehten Koordinaten der jetzigen Ansicht."""
    cb, mb = page.cropbox, page.mediabox
    r = (fitz.Rect(unrot) + (cb.x0, cb.y0, cb.x0, cb.y0)) & cb
    if r.width < 10 or r.height < 10:
        raise ValueError("Der Bereich ist zu klein.")
    set_raw_cropbox(page, "[%g %g %g %g]" % (r.x0, mb.y1 - r.y1, r.x1, mb.y1 - r.y0))


def uncrop_page(page):
    set_raw_cropbox(page, "[%g %g %g %g]" % tuple(page.mediabox))


def is_cropped(page):
    cb, mb = page.cropbox, page.mediabox
    return abs(cb.width - mb.width) > 0.5 or abs(cb.height - mb.height) > 0.5


# ---------------------------------------------------------------------------- Verkleinern, Aufteilen, Export

LEVELS = {"gut": (200, 150, 80), "mittel": (150, 110, 65), "klein": (110, 72, 45)}   # Schwelle, Ziel-dpi, Qualität


def shrink(doc, level):
    """Verkleinert das Dokument (eine Kopie übergeben!)."""
    threshold, target, quality = LEVELS[level]
    if hasattr(doc, "rewrite_images"):
        doc.rewrite_images(dpi_threshold=threshold, dpi_target=target, quality=quality)
    try:
        doc.subset_fonts()
    except Exception:
        pass   # exotische Schriften bleiben einfach vollständig


def shrink_save_options():
    return {"garbage": 4, "deflate": True, "deflate_images": True, "deflate_fonts": True, "use_objstms": 1}


def split_groups(doc, mode, value):
    """[(Name, [Seiten])] – mode: "jede" (value = Seitenzahl je Datei), "bereiche" (Text), "lesezeichen"."""
    n = doc.page_count
    if mode == "jede":
        return [("Teil_%d" % (k // value + 1), list(range(k, min(n, k + value)))) for k in range(0, n, value)]
    if mode == "bereiche":
        return [("Seite_%d-%d" % (g[0] + 1, g[-1] + 1) if len(g) > 1 else "Seite_%d" % (g[0] + 1), g)
                for g in parse_ranges(value, n)]
    starts = [(e[1], e[2] - 1) for e in doc.get_toc() if e[0] == 1 and 1 <= e[2] <= n]
    starts.sort(key=lambda e: e[1])
    if not starts:
        raise ValueError("Das Dokument hat keine Lesezeichen, nach denen geteilt werden kann.")
    out = [("Anfang", list(range(0, starts[0][1])))] if starts[0][1] > 0 else []
    for k, (title, a) in enumerate(starts):
        b = starts[k + 1][1] if k + 1 < len(starts) else n
        if b > a:
            out.append((title, list(range(a, b))))
    return out


def safe_name(s):
    return re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "_", s).strip(" .")[:80] or "Teil"


def free_path(folder, name, ext):
    """Nie etwas überschreiben: bei Bedarf „ (2)“ anhängen."""
    path = os.path.join(folder, name + ext)
    k = 2
    while os.path.exists(path):
        path = os.path.join(folder, "%s (%d)%s" % (name, k, ext))
        k += 1
    return path


def split(doc, groups, folder, base, progress=None, options=None):
    files = []
    for k, (name, pages) in enumerate(groups):
        new = fitz.open()
        new.insert_pdf(doc, from_page=pages[0], to_page=pages[-1])   # Gruppen sind immer zusammenhängend
        path = free_path(folder, "%s_%s" % (safe_name(base), safe_name(name)), ".pdf")
        new.save(path, garbage=3, deflate=True, **(options or {}))
        new.close()
        files.append(path)
        if progress and progress(k + 1, len(groups)) is False:
            break
    return files


def export_images(doc, pages, folder, base, ext="png", dpi=150, progress=None):
    files = []
    for k, i in enumerate(pages):
        pix = doc[i].get_pixmap(dpi=dpi, alpha=False)
        path = free_path(folder, "%s_Seite_%0*d" % (safe_name(base), len(str(doc.page_count)), i + 1), "." + ext)
        pix.set_dpi(dpi, dpi)
        pix.save(path)
        files.append(path)
        if progress and progress(k + 1, len(pages)) is False:
            break
    return files


def export_text(doc):
    return "\n\n".join("--- Seite %d ---\n%s" % (i + 1, doc[i].get_text("text", sort=True).strip())
                       for i in range(doc.page_count)) + "\n"


# ---------------------------------------------------------------------------- Schwärzen

def redact_rects(page, rects, whole=False):
    """Schwärzt Rechtecke (ungedreht). whole=True: alles, was den Bereich berührt; sonst nur die Textzeile
    in der Mitte, denn Trefferrechtecke überlappen die Nachbarzeilen. Bildpunkte darunter verschwinden ganz.

    Auf zugeschnittenen und zugleich gedrehten Seiten setzt PyMuPDF die schwarze Fläche an die falsche
    Stelle. Deshalb wird ohne Drehung und Zuschnitt gearbeitet und beides danach wiederhergestellt.
    """
    doc, rot = page.parent, page.rotation
    cropped = is_cropped(page)
    kind, before = doc.xref_get_key(page.xref, "CropBox")
    dx, dy = page.cropbox.x0 - page.mediabox.x0, page.cropbox.y0
    page.set_rotation(0)
    if cropped:
        # ohne Zuschnitt verschiebt sich alles um dessen linke obere Ecke
        rects = [fitz.Rect(r) + (dx, dy, dx, dy) for r in rects]
        uncrop_page(page)
    try:
        for r in rects:
            r = fitz.Rect(r)
            pad = 0 if whole else r.height * 0.22
            page.add_redact_annot(fitz.Rect(r.x0 + 0.3, r.y0 + pad, r.x1 - 0.3, r.y1 - pad), fill=False,
                                  cross_out=False)
        page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE, graphics=fitz.PDF_REDACT_LINE_ART_NONE)
        for r in rects:
            page.add_redact_annot(fitz.Rect(r), fill=(0, 0, 0), cross_out=False)
        page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_PIXELS, text=fitz.PDF_REDACT_TEXT_NONE)
    finally:
        if cropped:
            set_raw_cropbox(page, before if kind == "array" else "null")
        page.set_rotation(rot)


def redact_area(page, rect):
    """Vom Nutzer aufgezogenen Bereich schwärzen, samt Anmerkungen und Feldern. Gibt deren Anzahl zurück."""
    rect = fitz.Rect(rect)
    gone = 0
    while True:
        a = next((x for x in page.annots() if fitz.Rect(x.rect).intersects(rect)), None)
        if a is None:
            break
        page.delete_annot(a)
        gone += 1
    while True:
        w = next((x for x in page.widgets() if fitz.Rect(x.rect).intersects(rect)), None)
        if w is None:
            break
        page.delete_widget(w)
        gone += 1
    redact_rects(page, [rect], whole=True)
    return gone


def search_all(doc, text):
    return {i: hits for i, hits in ((i, doc[i].search_for(text)) for i in range(doc.page_count)) if hits}


def redact_term(doc, text):
    """Schwärzt alle Treffer; gibt (Anzahl, übrig gebliebene Treffer) zurück."""
    hits = search_all(doc, text)
    for i, rects in hits.items():
        redact_rects(doc[i], rects)
    rest = search_all(doc, text)
    return sum(len(v) for v in hits.values()), sum(len(v) for v in rest.values())


def hidden_mentions(doc, text):
    """Wo der Begriff außerhalb des Seitentextes noch vorkommt."""
    t = text.casefold()
    found = []
    if any(t in str(v or "").casefold() for v in (doc.metadata or {}).values()):
        found.append("Dokumenteigenschaften")
    if t in (doc.get_xml_metadata() or "").casefold():
        found.append("XML-Metadaten")
    if any(t in (e[1] or "").casefold() for e in doc.get_toc()):
        found.append("Lesezeichen")
    for i in range(doc.page_count):
        page = doc[i]
        if any(t in (a.info.get("content") or "").casefold() for a in page.annots()):
            found.append("Kommentare (Seite %d)" % (i + 1))
        if any(t in str(w.field_value or "").casefold() for w in page.widgets()):
            found.append("Formularfelder (Seite %d)" % (i + 1))
        if any(t in (l.get("uri") or "").casefold() for l in page.get_links()):
            found.append("Links (Seite %d)" % (i + 1))
    if any(t in n.casefold() for n in doc.embfile_names()):
        found.append("Namen angehängter Dateien")
    return found


# ---------------------------------------------------------------------------- Vergleichen

def _words(doc):
    return [(w[4], i, fitz.Rect(w[:4])) for i in range(doc.page_count) for w in doc[i].get_text("words", sort=True)]


def compare(old, new):
    """Textvergleich. Liste von dicts: kind, page (im neuen Dokument), old, new, rects (Seite → Rechtecke)."""
    a, b = _words(old), _words(new)
    out = []
    sm = difflib.SequenceMatcher(None, [w[0] for w in a], [w[0] for w in b], autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        rects = {}
        for _, p, r in b[j1:j2]:
            rects.setdefault(p, []).append(r)
        page = b[j1][1] if j1 < j2 else (b[min(j1, len(b) - 1)][1] if b else 0)
        out.append({"kind": {"replace": "geändert", "delete": "entfernt", "insert": "neu"}[tag], "page": page,
                    "old": " ".join(w[0] for w in a[i1:i2]), "new": " ".join(w[0] for w in b[j1:j2]), "rects": rects,
                    "old_page": a[i1][1] if i1 < len(a) else None})
    return out
