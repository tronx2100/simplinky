"""Dialoge: Empfehlungen, Sicherheits-Bestätigung, Info."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QDialog, QFrame, QHBoxLayout, QLabel, QPushButton,
                               QScrollArea, QVBoxLayout, QWidget)

from ..fsutil import human
from ..i18n import _, language
from ..recommended import Suggestion
from .widgets import SizeService


def _header(lay: QVBoxLayout, eyebrow: str, title: str, text: str = "") -> None:
    e = QLabel(eyebrow)
    e.setObjectName("eyebrow")
    t = QLabel(title)
    t.setObjectName("cardTitle")
    lay.addWidget(e)
    lay.addWidget(t)
    if text:
        m = QLabel(text)
        m.setObjectName("muted")
        m.setWordWrap(True)
        lay.addWidget(m)


def _buttons(lay: QVBoxLayout, ok_text: str, dlg: QDialog, ok_name: str = "primary") -> QPushButton:
    row = QHBoxLayout()
    row.addStretch(1)
    cancel = QPushButton(_("Abbrechen"))
    cancel.clicked.connect(dlg.reject)
    ok = QPushButton(ok_text)
    ok.setObjectName(ok_name)
    ok.clicked.connect(dlg.accept)
    row.addWidget(cancel)
    row.addWidget(ok)
    lay.addLayout(row)
    cancel.setDefault(True)
    return ok


class RecommendDialog(QDialog):
    """Zeigt bekannte Performance-Ordner zur Auswahl."""

    def __init__(self, items: list[tuple[Suggestion, str]], sizes: SizeService, parent=None):
        super().__init__(parent)
        self.setWindowTitle(_("Empfohlene Ordner"))
        self.setMinimumWidth(560)
        self.sizes = sizes
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(10)
        _header(lay, _("EMPFOHLEN"), _("Diese Ordner profitieren vom schnellen Laufwerk"),
                _("Gefunden in deinem Home-Ordner. Häkchen setzen, was verschoben werden soll."))
        self.checks: list[tuple[QCheckBox, str, QLabel]] = []
        body = QWidget()
        bl = QVBoxLayout(body)
        bl.setContentsMargins(0, 6, 0, 6)
        bl.setSpacing(6)
        if not items:
            lb = QLabel(_("Keine bekannten Ordner gefunden – oder sie sind bereits verlinkt. 🎉"))
            lb.setObjectName("muted")
            bl.addWidget(lb)
        for sug, path in items:
            row = QFrame()
            row.setObjectName("selRow")
            rl = QHBoxLayout(row)
            rl.setContentsMargins(12, 8, 12, 8)
            cb = QCheckBox()
            cb.setChecked(sug.default)
            text = QLabel(f"<b>{_(sug.title)}</b> &nbsp;<span style='opacity:.7'>{path}</span><br>"
                          f"<small>{_(sug.why)}</small>")
            text.setTextFormat(Qt.RichText)
            size = QLabel(human(sizes.get(path)))
            size.setObjectName("muted")
            rl.addWidget(cb)
            rl.addWidget(text, 1)
            rl.addWidget(size)
            bl.addWidget(row)
            self.checks.append((cb, path, size))
        bl.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidget(body)
        scroll.setMinimumHeight(min(420, 70 * max(1, len(items)) + 20))
        lay.addWidget(scroll)
        ok = _buttons(lay, _("Auswahl übernehmen"), self)
        ok.setEnabled(bool(items))
        sizes.sizeReady.connect(self._size)

    def _size(self, path: str, size) -> None:
        for _cb, p, lb in self.checks:
            if p == path:
                lb.setText(human(size))

    def selected(self) -> list[str]:
        return [p for cb, p, _ in self.checks if cb.isChecked()]


class ConfirmDialog(QDialog):
    """Zusammenfassung vor dem Start – mit allen Sicherheitsinfos."""

    def __init__(self, eyebrow: str, title: str, rows: list[tuple[str, str]], facts: list[str],
                 warnings: list[str], ok_text: str, deep: bool, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(600)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(10)
        _header(lay, eyebrow, title)

        body = QWidget()
        bl = QVBoxLayout(body)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(4)
        for left, right in rows:
            r = QFrame()
            r.setObjectName("selRow")
            rl = QHBoxLayout(r)
            rl.setContentsMargins(12, 7, 12, 7)
            a = QLabel(left)
            a.setTextFormat(Qt.RichText)
            b = QLabel(right)
            b.setObjectName("muted")
            rl.addWidget(a, 1)
            rl.addWidget(b)
            bl.addWidget(r)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidget(body)
        scroll.setMaximumHeight(260)
        scroll.setMinimumHeight(min(260, 44 * len(rows) + 4))
        lay.addWidget(scroll)

        for f in facts:
            lb = QLabel("✓ &nbsp;" + f)
            lb.setTextFormat(Qt.RichText)
            lb.setWordWrap(True)
            lay.addWidget(lb)
        for w in warnings:
            lb = QLabel("⚠ &nbsp;" + w)
            lb.setTextFormat(Qt.RichText)
            lb.setWordWrap(True)
            lb.setObjectName("badgeWarn")
            lay.addWidget(lb)

        self.deep = QCheckBox(_("Gründlich prüfen – Prüfsummen über alle Dateien (sicherer, etwas langsamer)"))
        self.deep.setChecked(deep)
        lay.addSpacing(6)
        lay.addWidget(self.deep)
        lay.addSpacing(4)
        _buttons(lay, ok_text, self)


def about_text(version: str) -> str:
    if language() == "en":
        return _("ABOUT_HTML", version=version)
    return (f"<h2>Simplinky {version}</h2>"
            "<p>Verschiebt Ordner auf ein schnelleres Laufwerk und hinterlässt am Ursprung "
            "einen Link – Programme merken keinen Unterschied, laden aber schneller.</p>"
            "<p><b>Sicherheit:</b> Erst wird kopiert und verglichen, dann das Original umbenannt "
            "und verlinkt. Gelöscht wird das Original erst, wenn der Link nachweislich auf die "
            "geprüfte Kopie zeigt. Unterbrochene Vorgänge werden beim nächsten Start "
            "automatisch sicher aufgelöst.</p>"
            "<p>Alle verschobenen Ordner liegen im Ziel unter <code>Simplinky/</code> und lassen "
            "sich jederzeit per <b>Zurückholen</b> an den Ursprung zurückbringen.</p>"
            "<p>Lizenz: PolyForm Noncommercial 1.0.0</p>")
