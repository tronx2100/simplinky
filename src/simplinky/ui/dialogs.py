"""Dialoge: Empfehlungen, Sicherheits-Bestätigung, Info."""

from __future__ import annotations

import os
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QCheckBox, QDialog, QFrame, QHBoxLayout, QLabel, QMessageBox,
                               QPushButton, QScrollArea, QVBoxLayout, QWidget)

from .. import procs
from ..fsutil import human
from ..i18n import _, language
from ..recommended import Suggestion
from .widgets import SizeService, badge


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

        self.deep = QCheckBox(_("Gründlich prüfen – jede Datei Byte für Byte vergleichen (sicherer, etwas langsamer)"))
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


class AppsDialog(QDialog):
    """Zeigt Programme, die in den Ordnern schreiben, und beendet sie auf Wunsch sauber."""

    WAIT_SECONDS = 20

    def __init__(self, paths: list[str], parent=None):
        super().__init__(parent)
        self.paths = paths
        self.restart_cmds: list[list[str]] = []
        self.ignore_pids: set[int] = set()
        self.apps: list[procs.App] = []
        self.closing: list[procs.App] = []
        self.deadline = 0.0
        self.setWindowTitle(_("Programme schließen"))
        self.setMinimumWidth(720)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(10)
        _header(lay, _("VOR DEM KOPIEREN"), _("Diese Programme benutzen die Ordner"),
                _("Programme, die gerade schreiben, müssen geschlossen sein – sonst könnten ihre "
                  "letzten Änderungen verloren gehen. Programme, die nur lesen, stören nicht."))
        self.list_box = QVBoxLayout()
        self.list_box.setSpacing(6)
        lay.addLayout(self.list_box)
        self.status = QLabel()
        self.status.setObjectName("muted")
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.RichText)
        lay.addWidget(self.status)
        self.restart_cb = QCheckBox(_("Beendete Programme danach wieder starten"))
        self.restart_cb.setChecked(True)
        lay.addWidget(self.restart_cb)

        row = QHBoxLayout()
        self.ignore_btn = QPushButton(_("Trotzdem fortfahren"))
        self.ignore_btn.setObjectName("ghost")
        self.ignore_btn.clicked.connect(self._ignore)
        row.addWidget(self.ignore_btn)
        row.addStretch(1)
        cancel = QPushButton(_("Abbrechen"))
        cancel.clicked.connect(self.reject)
        self.recheck_btn = QPushButton(_("Erneut prüfen"))
        self.recheck_btn.clicked.connect(self.refresh)
        self.force_btn = QPushButton(_("Erzwingen"))
        self.force_btn.setObjectName("danger")
        self.force_btn.clicked.connect(self._force)
        self.force_btn.hide()
        self.close_btn = QPushButton(_("Programme beenden"))
        self.close_btn.setObjectName("primary")
        self.close_btn.clicked.connect(self._close_apps)
        for b in (cancel, self.recheck_btn, self.force_btn, self.close_btn):
            b.setMinimumWidth(b.sizeHint().width() + 24)
            row.addWidget(b)
        self.close_btn.setMinimumWidth(self.close_btn.fontMetrics().horizontalAdvance(self.close_btn.text()) + 60)
        lay.addLayout(row)

        self.timer = QTimer(self)
        self.timer.setInterval(400)
        self.timer.timeout.connect(self._poll)
        self.refresh()

    # ------------------------------------------------------------------
    def writers(self) -> list[procs.App]:
        return [a for a in self.apps if a.writes]

    def refresh(self) -> bool:
        """Neu scannen. Gibt True zurück, wenn niemand mehr schreibt."""
        self.apps = procs.group(procs.scan(self.paths))
        while self.list_box.count():
            w = self.list_box.takeAt(0).widget()
            if w:
                w.deleteLater()
        home = os.path.expanduser("~")
        for app in self.apps:
            r = QFrame()
            r.setObjectName("selRow")
            rl = QHBoxLayout(r)
            rl.setContentsMargins(12, 8, 12, 8)
            where = ", ".join(sorted("~" + p[len(home):] if p.startswith(home + "/") else p for p in app.paths))
            n = len(app.pids)
            t = QLabel(f"<b>{app.name}</b> &nbsp;<span style='opacity:.65'>"
                       f"{_('{n} Prozess(e)', n=n)}</span><br><small>{where}</small>")
            t.setTextFormat(Qt.RichText)
            rl.addWidget(t, 1)
            if app.writes and app.protected:
                rl.addWidget(badge(_("SYSTEMDIENST · SCHREIBT"), "badgeBad",
                                   _("Gehört zur Desktop-Sitzung und wird nicht automatisch beendet.")))
            elif app.writes:
                rl.addWidget(badge(_("SCHREIBT"), "badgeWarn"))
            else:
                rl.addWidget(badge(_("LIEST NUR · UNKRITISCH"), "badge"))
            self.list_box.addWidget(r)

        writers = self.writers()
        closable = [a for a in writers if not a.protected]
        protected = [a for a in writers if a.protected]
        self.close_btn.setEnabled(bool(closable) and not self.closing)
        self.ignore_btn.setVisible(bool(writers))
        if not writers:
            self.status.setText("✓ " + _("Kein Programm schreibt mehr in die Ordner."))
            return True
        if protected:
            self.status.setText("⚠ " + _("Ein Systemdienst schreibt in den Ordner und wird nicht automatisch beendet. "
                                         "Bei reinen Caches ist „Trotzdem fortfahren“ meist unproblematisch."))
        else:
            self.status.setText(_("„Programme beenden“ schließt sie sauber (Browser speichern dabei ihre Sitzung)."))
        return False

    def _close_apps(self) -> None:
        self.closing = [a for a in self.writers() if not a.protected]
        for app in self.closing:
            for cmd in procs.terminate(app):
                if cmd not in self.restart_cmds:
                    self.restart_cmds.append(cmd)
        self.deadline = time.monotonic() + self.WAIT_SECONDS
        self.close_btn.setEnabled(False)
        self.recheck_btn.setEnabled(False)
        self.status.setText(_("Warte, bis die Programme beendet sind: {apps} …",
                              apps=", ".join(a.name for a in self.closing)))
        self.timer.start()

    def _poll(self) -> None:
        still = [a for a in self.closing if procs.alive(a)]
        if not still:
            self.timer.stop()
            self.closing = []
            self.recheck_btn.setEnabled(True)
            if self.refresh():
                self.accept()
            return
        if time.monotonic() > self.deadline:
            self.timer.stop()
            self.recheck_btn.setEnabled(True)
            self.force_btn.show()
            self.status.setText("⚠ " + _("{apps} reagiert nicht. „Erzwingen“ beendet sofort – ungespeicherte "
                                         "Daten in diesem Programm gehen dabei verloren.",
                                         apps=", ".join(a.name for a in still)))

    def _force(self) -> None:
        if QMessageBox.question(self, _("Erzwingen"),
                                _("Programme sofort beenden? Ungespeicherte Daten gehen verloren.")) \
                != QMessageBox.Yes:
            return
        for app in self.closing:
            procs.terminate(app, force=True)
        self.force_btn.hide()
        self.deadline = time.monotonic() + 5
        self.timer.start()

    def _ignore(self) -> None:
        if QMessageBox.question(
                self, _("Trotzdem fortfahren"),
                _("Diese Programme laufen weiter. Ändern sie während des Kopierens etwas, bricht Simplinky "
                  "sicher ab. Was sie nach dem Umschalten noch in bereits geöffnete Dateien schreiben, "
                  "kann verloren gehen. Nur für Caches empfehlenswert. Fortfahren?")) != QMessageBox.Yes:
            return
        self.ignore_pids = {pid for a in self.writers() for pid in a.pids}
        self.accept()

    def result_restart(self) -> list[list[str]]:
        return self.restart_cmds if self.restart_cb.isChecked() else []
