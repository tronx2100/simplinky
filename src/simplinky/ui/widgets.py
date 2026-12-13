"""Eigene Widgets: Speicherbalken, Laufwerkskarten, Logo, Größenberechnung."""

from __future__ import annotations

import os
import threading

from PySide6.QtCore import (QObject, QPointF, QRectF, QRunnable, QSize, Qt, QThreadPool,
                            Signal)
from PySide6.QtGui import (QBrush, QColor, QLinearGradient, QPainter, QPainterPath, QPen)
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget)

from ..drives import Drive
from ..fsutil import Cancelled, human, tree_size
from ..i18n import _, decimal
from .theme import Theme


# ------------------------------------------------------------------ Logo

def paint_logo(p: QPainter, r: QRectF, t: Theme) -> None:
    """Zwei Knoten, verbunden durch einen geschwungenen Link."""
    p.setRenderHint(QPainter.Antialiasing)
    g = QLinearGradient(r.topLeft(), r.bottomRight())
    g.setColorAt(0, QColor(t.a))
    g.setColorAt(1, QColor(t.b))
    path = QPainterPath()
    path.addRoundedRect(r, r.width() * 0.28, r.width() * 0.28)
    p.fillPath(path, QBrush(g))
    w = r.width()
    c = QColor(t.on_accent)
    pen = QPen(c, w * 0.09, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    a = QPointF(r.left() + w * 0.28, r.top() + w * 0.68)
    b = QPointF(r.left() + w * 0.72, r.top() + w * 0.32)
    curve = QPainterPath(a)
    curve.cubicTo(QPointF(r.left() + w * 0.28, r.top() + w * 0.30),
                  QPointF(r.left() + w * 0.72, r.top() + w * 0.70), b)
    p.drawPath(curve)
    p.setPen(Qt.NoPen)
    p.setBrush(c)
    p.drawEllipse(a, w * 0.11, w * 0.11)
    p.drawEllipse(b, w * 0.11, w * 0.11)


class Logo(QWidget):
    def __init__(self, theme: Theme, size: int = 44, parent=None):
        super().__init__(parent)
        self.theme = theme
        self.setFixedSize(size, size)

    def set_theme(self, t: Theme) -> None:
        self.theme = t
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        paint_logo(p, QRectF(self.rect()).adjusted(1, 1, -1, -1), self.theme)


# ------------------------------------------------------------------ Speicherbalken

class SpaceBar(QWidget):
    """Belegung eines Laufwerks plus geplante Änderung (gestreift).

    mode="add":  Ziel – delta wird zusätzlich belegt
    mode="free": Quelle – delta wird frei
    """

    def __init__(self, theme: Theme, parent=None):
        super().__init__(parent)
        self.theme = theme
        self.total = 0
        self.free = 0
        self.delta = 0
        self.mode = "add"
        self.setMinimumHeight(14)
        self.setMaximumHeight(14)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_theme(self, t: Theme) -> None:
        self.theme = t
        self.update()

    def set_values(self, total: int, free: int, delta: int = 0, mode: str = "add") -> None:
        self.total, self.free, self.delta, self.mode = total, free, max(0, delta), mode
        self.update()

    @property
    def overflow(self) -> bool:
        return self.mode == "add" and self.delta > self.free

    def paintEvent(self, _e):
        t = self.theme
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        rad = r.height() / 2
        track = QPainterPath()
        track.addRoundedRect(r, rad, rad)
        p.fillPath(track, QColor(t.track))
        if self.total <= 0:
            return
        p.setClipPath(track)
        used = self.total - self.free
        frac = lambda n: max(0.0, min(1.0, n / self.total)) * r.width()  # noqa: E731

        def stripes(x0: float, x1: float, color: str) -> None:
            if x1 <= x0:
                return
            area = QRectF(r.left() + x0, r.top(), x1 - x0, r.height())
            c = QColor(color)
            c.setAlphaF(0.35)
            p.fillRect(area, c)
            pen = QPen(QColor(color), 2)
            p.setPen(pen)
            p.save()
            p.setClipRect(area)
            step = 7
            x = area.left() - r.height()
            while x < area.right():
                p.drawLine(QPointF(x, area.bottom()), QPointF(x + r.height(), area.top()))
                x += step
            p.restore()

        g = QLinearGradient(r.topLeft(), r.topRight())
        g.setColorAt(0, QColor(t.used))
        g.setColorAt(1, QColor(t.used).lighter(115))
        if self.mode == "free":
            keep = max(0, used - self.delta)
            p.fillRect(QRectF(r.left(), r.top(), frac(keep), r.height()), g)
            stripes(frac(keep), frac(used), t.ok)
        else:
            p.fillRect(QRectF(r.left(), r.top(), frac(used), r.height()), g)
            color = t.danger if self.overflow else t.a
            stripes(frac(used), frac(min(self.total, used + self.delta)), color)


def space_text(total: int, free: int, delta: int, mode: str) -> str:
    base = _("<b>{free}</b> frei von {total}", free=human(free), total=human(total))
    if delta <= 0:
        return base
    if mode == "free":
        return base + _(" &nbsp;→&nbsp; danach <b>{n}</b> frei", n=human(free + delta))
    after = free - delta
    if after < 0:
        return base + _(" &nbsp;→&nbsp; <span style='color:#f87171'><b>{n} zu wenig</b></span>", n=human(-after))
    return base + _(" &nbsp;→&nbsp; danach <b>{n}</b> frei", n=human(after))


def badge(text: str, kind: str = "badge", tip: str = "") -> QLabel:
    lb = QLabel(text)
    lb.setObjectName(kind)
    if tip:
        lb.setToolTip(tip)
    return lb


# ------------------------------------------------------------------ Laufwerkskarte

class DriveCard(QFrame):
    clicked = Signal(object)

    def __init__(self, drive: Drive, theme: Theme, fastest: bool, same_as_source: bool,
                 custom_path: str | None = None, parent=None):
        super().__init__(parent)
        self.drive = drive
        self.custom_path = custom_path
        self.setObjectName("driveCard")
        self.setCursor(Qt.PointingHandCursor)
        self.problem = None
        if not drive.supported:
            self.problem = _("Dateisystem {fs} nicht geeignet", fs=drive.fstype or "?")
        elif same_as_source:
            self.problem = _("Gleiches Laufwerk wie die Quelle")
        self.setProperty("disabled", "true" if self.problem else "false")
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setMinimumWidth(320)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(7)
        top = QHBoxLayout()
        top.setSpacing(8)
        title = QLabel(f"<b>{drive.title}</b>")
        title.setTextFormat(Qt.RichText)
        top.addWidget(title)
        top.addStretch(1)
        if fastest and not self.problem:
            top.addWidget(badge(_("⚡ SCHNELLSTES"), "badgeFast"))
        if drive.throttled:
            top.addWidget(badge(_("GEDROSSELT"), "badgeWarn",
                                _("Diese NVMe läuft langsamer, als sie könnte – typisch für den "
                                  "Chipsatz-M.2-Slot auf B550-Boards.")))
        lay.addLayout(top)

        row = QHBoxLayout()
        row.setSpacing(6)
        where = custom_path or drive.mountpoint
        mp = QLabel(f"{where}  ·  {drive.fstype or '?'}")
        mp.setObjectName("small")
        row.addWidget(mp)
        row.addStretch(1)
        row.addWidget(badge(drive.link_text, "badge"))
        if drive.est_gbps:
            row.addWidget(badge(decimal(f"≈ {drive.est_gbps:.1f} GB/s"), "badge",
                                _("Theoretische Bandbreite der Anbindung")))
        lay.addLayout(row)

        self.bar = SpaceBar(theme)
        lay.addWidget(self.bar)
        self.info = QLabel()
        self.info.setObjectName("small")
        self.info.setTextFormat(Qt.RichText)
        lay.addWidget(self.info)
        if self.problem:
            self.bar.hide()
            self.info.hide()
            lay.setContentsMargins(14, 8, 14, 8)
            row.insertWidget(1, badge("✕ " + self.problem, "badgeBad"))
        self.set_delta(0)

    def set_delta(self, delta: int) -> None:
        d = self.drive
        self.bar.set_values(d.total, d.free, delta, "add")
        self.info.setText(space_text(d.total, d.free, delta, "add"))

    def set_selected(self, on: bool) -> None:
        self.setProperty("selected", "true" if on else "false")
        self.style().unpolish(self)
        self.style().polish(self)

    def set_theme(self, t: Theme) -> None:
        self.bar.set_theme(t)

    @property
    def target_root(self) -> str:
        return self.custom_path or self.drive.mountpoint

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and not self.problem:
            self.clicked.emit(self)
        super().mouseReleaseEvent(e)

    def sizeHint(self) -> QSize:
        return QSize(360, 120)


# ------------------------------------------------------------------ Größen im Hintergrund

class _SizeSignals(QObject):
    done = Signal(str, object)


class _SizeJob(QRunnable):
    def __init__(self, path: str, signals: _SizeSignals, stop: threading.Event):
        super().__init__()
        self.path = path
        self.signals = signals
        self.stop = stop
        self.setAutoDelete(True)

    def run(self):
        try:
            size = tree_size(self.path, self.stop.is_set)
        except (OSError, Cancelled):
            size = None
        if self.stop.is_set():
            return
        try:
            self.signals.done.emit(self.path, size)
        except RuntimeError:   # Anwendung wird gerade beendet
            pass


class SizeService(QObject):
    """Berechnet Ordnergrößen parallel im Hintergrund und cached sie."""

    sizeReady = Signal(str, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(max(2, min(6, (os.cpu_count() or 4) // 2)))
        self.cache: dict[str, int | None] = {}
        self.pending: set[str] = set()
        self.signals = _SizeSignals()
        self.signals.done.connect(self._done)
        self.stop = threading.Event()

    def shutdown(self) -> None:
        self.stop.set()
        self.pool.clear()
        self.pool.waitForDone(3000)

    def get(self, path: str) -> int | None:
        if path in self.cache:
            return self.cache[path]
        if path not in self.pending:
            self.pending.add(path)
            self.pool.start(_SizeJob(path, self.signals, self.stop))
        return None

    def known(self, path: str) -> bool:
        return path in self.cache

    def invalidate(self, paths=None) -> None:
        if paths is None:
            self.cache.clear()
            return
        for p in paths:
            for k in list(self.cache):
                if k == p or k.startswith(p + "/") or p.startswith(k + "/"):
                    self.cache.pop(k, None)

    def _done(self, path: str, size) -> None:
        self.pending.discard(path)
        self.cache[path] = size
        self.sizeReady.emit(path, size)
