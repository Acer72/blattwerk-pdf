# -*- coding: utf-8 -*-
"""Gemeinsame Grundlagen: Name, Farben, Umrechnungen, kleine Helfer."""

import fitz
from PySide6.QtCore import QRectF
from PySide6.QtWidgets import QDialogButtonBox

APP_NAME = "Blattwerk PDF"


def rgb(c):
    return (c.redF(), c.greenF(), c.blueF())


def int_to_rgb(v):
    return (((v >> 16) & 255) / 255.0, ((v >> 8) & 255) / 255.0, (v & 255) / 255.0)


def qrect_to_fitz(r):
    return fitz.Rect(r.left(), r.top(), r.right(), r.bottom())


def fitz_to_qrect(r):
    return QRectF(r.x0, r.y0, r.width, r.height)


def ok_cancel(dialog, layout, ok_text="OK"):
    bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    bb.button(QDialogButtonBox.Ok).setText(ok_text)
    bb.button(QDialogButtonBox.Cancel).setText("Abbrechen")
    bb.accepted.connect(dialog.accept)
    bb.rejected.connect(dialog.reject)
    layout.addWidget(bb)
    return bb
