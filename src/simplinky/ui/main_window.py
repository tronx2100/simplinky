"""Hauptfenster: Quelle links, Ziel rechts, Aktionen in der Mitte."""

from __future__ import annotations

import os
import time

from PySide6.QtCore import QSettings, Qt, QThread, QTimer
from PySide6.QtGui import QAction, QActionGroup, QCursor, QIcon, QPixmap, QPainter
from PySide6.QtWidgets import (QApplication, QCheckBox, QFileDialog, QFrame, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QMainWindow, QMenu, QMessageBox, QPlainTextEdit, QProgressBar,
                               QPushButton, QScrollArea, QToolButton, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout, QWidget)

from .. import __version__
from .. import operations as O
from .. import recommended
from .. import state as S
from ..drives import Drive, drive_for_path, list_drives
from ..fsutil import disk_free, human
from ..i18n import LANGUAGES, _, set_language
from .. import procs, protect
from .dialogs import AppsDialog, ConfirmDialog, RecommendDialog, about_text
from .theme import ACCENTS, Theme, ThemeManager
from .widgets import DriveCard, Logo, SizeService, SpaceBar, badge, paint_logo, space_text
from .worker import OpWorker

SIZE_ROLE = Qt.UserRole + 1
PATH_ROLE = Qt.UserRole + 2


class SortItem(QTreeWidgetItem):
    def __lt__(self, other):
        col = self.treeWidget().sortColumn() if self.treeWidget() else 0
        if col == 1:
            a, b = self.data(1, SIZE_ROLE), other.data(1, SIZE_ROLE)
            return (a if a is not None else -1) < (b if b is not None else -1)
        return self.text(col).lower() < other.text(col).lower()


def card(parent=None) -> tuple[QFrame, QVBoxLayout]:
    f = QFrame(parent)
    f.setObjectName("card")
    lay = QVBoxLayout(f)
    lay.setContentsMargins(20, 18, 20, 18)
    lay.setSpacing(10)
    return f, lay


def label(text: str, name: str = "", rich: bool = False) -> QLabel:
    lb = QLabel(text)
    if name:
        lb.setObjectName(name)
    if rich:
        lb.setTextFormat(Qt.RichText)
    return lb


def divider() -> QFrame:
    d = QFrame()
    d.setObjectName("divider")
    return d


def app_icon(theme: Theme) -> QIcon:
    icon = QIcon()
    for s in (16, 32, 48, 64, 128, 256):
        pm = QPixmap(s, s)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        from PySide6.QtCore import QRectF
        paint_logo(p, QRectF(0, 0, s, s), theme)
        p.end()
        icon.addPixmap(pm)
    return icon


class MainWindow(QMainWindow):
    def __init__(self, themes: ThemeManager, registry: S.Registry, notes: list[str]):
        super().__init__()
        self.themes = themes
        self.theme = themes.apply(QApplication.instance())
        self.registry = registry
        self.settings = QSettings("simplinky", "simplinky")
        self.sizes = SizeService(self)
        self.sizes.sizeReady.connect(self._on_size)
        self.selected: dict[str, None] = {}          # geordnete Menge
        self.drives: list[Drive] = []
        self.cards: list[DriveCard] = []
        self.target: DriveCard | None = None
        self.custom_target: str | None = self.settings.value("target/custom", None) or None
        self.source_path = os.path.expanduser("~")
        self.thread: QThread | None = None
        self.worker: OpWorker | None = None
        self.phase_total = 0
        self.phase_t0 = 0.0
        self.deep = self.settings.value("verify/deep", True, type=bool)

        self.setWindowTitle("Simplinky")
        self.setWindowIcon(app_icon(self.theme))
        self.resize(1360, 860)
        self.setMinimumSize(1100, 700)
        self._build()
        self.refresh_drives()
        self.navigate(self.source_path)
        self.refresh_managed()
        if notes:
            self.show_banner(_("Unterbrochene Vorgänge wurden sicher aufgelöst:") + "<br>• " + "<br>• ".join(notes))
            for n in notes:
                self.log(n)
        self._check_health()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(15000)
        try:
            QApplication.styleHints().colorSchemeChanged.connect(self._system_scheme_changed)
        except AttributeError:
            pass

    # ================================================================== Aufbau
    def _build(self) -> None:
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(22, 16, 22, 18)
        outer.setSpacing(14)

        # ---- Kopfzeile
        head = QHBoxLayout()
        head.setSpacing(12)
        self.logo = Logo(self.theme, 42)
        head.addWidget(self.logo)
        words = QVBoxLayout()
        words.setSpacing(0)
        words.addWidget(label("simplinky", "wordmark"))
        words.addWidget(label(_("Ordner aufs schnelle Laufwerk – sicher verlinkt, jederzeit zurückholbar."), "tagline"))
        head.addLayout(words)
        head.addStretch(1)
        self.theme_btn = QToolButton()
        self.theme_btn.setText(_("◐  Darstellung"))
        self.theme_btn.setPopupMode(QToolButton.InstantPopup)
        self.theme_btn.setMenu(self._theme_menu())
        head.addWidget(self.theme_btn)
        log_btn = QPushButton(_("Protokoll"))
        log_btn.setObjectName("ghost")
        log_btn.clicked.connect(lambda: self.log_view.setVisible(not self.log_view.isVisible()))
        head.addWidget(log_btn)
        info_btn = QPushButton(_("Info"))
        info_btn.setObjectName("ghost")
        info_btn.clicked.connect(lambda: QMessageBox.about(self, _("Über Simplinky"), about_text(__version__)))
        head.addWidget(info_btn)
        outer.addLayout(head)

        # ---- Hinweisbanner
        self.banner = QFrame()
        self.banner.setObjectName("banner")
        bl = QHBoxLayout(self.banner)
        bl.setContentsMargins(14, 10, 10, 10)
        self.banner_text = label("", "bannerText", rich=True)
        self.banner_text.setWordWrap(True)
        bl.addWidget(self.banner_text, 1)
        close = QPushButton("✕")
        close.setObjectName("ghost")
        close.clicked.connect(self.banner.hide)
        bl.addWidget(close, 0, Qt.AlignTop)
        self.banner.hide()
        outer.addWidget(self.banner)

        # ---- Hauptbereich
        body = QHBoxLayout()
        body.setSpacing(16)
        body.addWidget(self._build_source(), 11)
        body.addLayout(self._build_center(), 0)
        body.addWidget(self._build_target(), 11)
        outer.addLayout(body, 1)

        # ---- Fortschritt
        outer.addWidget(self._build_progress())
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumHeight(170)
        self.log_view.hide()
        outer.addWidget(self.log_view)

    def _theme_menu(self) -> QMenu:
        m = QMenu(self)
        m.addSection(_("Modus"))
        g = QActionGroup(m)
        for key, text in (("auto", _("Automatisch (System)")), ("light", _("Hell")), ("dark", _("Dunkel"))):
            a = QAction(text, m, checkable=True)
            a.setChecked(self.themes.mode == key)
            a.triggered.connect(lambda _checked=False, k=key: self.set_theme(mode=k))
            g.addAction(a)
            m.addAction(a)
        m.addSection(_("Akzentfarbe"))
        g2 = QActionGroup(m)
        for key, acc in ACCENTS.items():
            pm = QPixmap(14, 14)
            pm.fill(Qt.transparent)
            p = QPainter(pm)
            p.setRenderHint(QPainter.Antialiasing)
            from PySide6.QtGui import QColor, QLinearGradient
            gr = QLinearGradient(0, 0, 14, 14)
            gr.setColorAt(0, QColor(acc.a))
            gr.setColorAt(1, QColor(acc.b))
            p.setBrush(gr)
            p.setPen(Qt.NoPen)
            p.drawEllipse(0, 0, 14, 14)
            p.end()
            a = QAction(QIcon(pm), acc.name, m, checkable=True)
            a.setChecked(self.themes.accent == key)
            a.triggered.connect(lambda _checked=False, k=key: self.set_theme(accent=k))
            g2.addAction(a)
            m.addAction(a)
        m.addSection(_("Sprache"))
        g3 = QActionGroup(m)
        current = self.settings.value("ui/language", "auto")
        for key, text in (("auto", _("Automatisch")), *LANGUAGES.items()):
            a = QAction(text, m, checkable=True)
            a.setChecked(current == key)
            a.triggered.connect(lambda _checked=False, k=key: self.switch_language(k))
            g3.addAction(a)
            m.addAction(a)
        return m

    def _build_source(self) -> QFrame:
        f, lay = card()
        lay.addWidget(label(_("QUELLE"), "eyebrow"))
        top = QHBoxLayout()
        top.addWidget(label(_("Was soll umziehen?"), "cardTitle"))
        top.addStretch(1)
        self.src_drive_badge = badge("", "badge")
        top.addWidget(self.src_drive_badge)
        lay.addLayout(top)
        self.src_bar = SpaceBar(self.theme)
        lay.addWidget(self.src_bar)
        self.src_space = label("", "small", rich=True)
        lay.addWidget(self.src_space)

        row = QHBoxLayout()
        row.setSpacing(6)
        up = QPushButton("↑")
        up.setToolTip(_("Eine Ebene höher"))
        up.clicked.connect(lambda: self.navigate(os.path.dirname(self.source_path)))
        home = QPushButton("⌂")
        home.setToolTip(_("Home-Ordner"))
        home.clicked.connect(lambda: self.navigate(os.path.expanduser("~")))
        self.path_edit = QLineEdit()
        self.path_edit.returnPressed.connect(lambda: self.navigate(os.path.expanduser(self.path_edit.text())))
        browse = QPushButton(_("Wählen…"))
        browse.clicked.connect(self._browse_source)
        for w in (up, home):
            w.setFixedWidth(40)
        row.addWidget(up)
        row.addWidget(home)
        row.addWidget(self.path_edit, 1)
        row.addWidget(browse)
        lay.addLayout(row)

        tools = QHBoxLayout()
        rec = QPushButton(_("★  Empfohlen"))
        rec.setObjectName("pill")
        rec.setToolTip(_("Bekannte Performance-Bremsen finden: .cache, .lmstudio, Browser-Profile …"))
        rec.clicked.connect(self.on_recommend)
        tools.addWidget(rec)
        self.filter_edit = QLineEdit()
        self.filter_edit.setPlaceholderText(_("Filtern…"))
        self.filter_edit.textChanged.connect(self._apply_filter)
        tools.addWidget(self.filter_edit, 1)
        self.hidden_cb = QCheckBox(_("Versteckte"))
        self.hidden_cb.setChecked(True)
        self.hidden_cb.toggled.connect(lambda: self.navigate(self.source_path))
        tools.addWidget(self.hidden_cb)
        lay.addLayout(tools)

        self.tree = QTreeWidget()
        self.tree.setColumnCount(3)
        self.tree.setHeaderLabels([_("ORDNER"), _("GRÖSSE"), _("STATUS")])
        self.tree.setRootIsDecorated(False)
        self.tree.setSortingEnabled(True)
        self.tree.sortByColumn(0, Qt.AscendingOrder)
        self.tree.setUniformRowHeights(True)
        hh = self.tree.header()
        hh.setSectionResizeMode(0, QHeaderView.Stretch)
        hh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.tree.itemChanged.connect(self._on_item_changed)
        self.tree.itemDoubleClicked.connect(self._on_item_double)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._tree_menu)
        lay.addWidget(self.tree, 1)

        lay.addWidget(divider())
        srow = QHBoxLayout()
        self.sel_label = label("", rich=True)
        srow.addWidget(self.sel_label)
        srow.addStretch(1)
        clear = QPushButton(_("Auswahl leeren"))
        clear.setObjectName("ghost")
        clear.clicked.connect(self.clear_selection)
        srow.addWidget(clear)
        lay.addLayout(srow)
        self.sel_list = QListWidget()
        self.sel_list.setMaximumHeight(140)
        self.sel_list.setMinimumHeight(60)
        lay.addWidget(self.sel_list)
        return f

    def _build_center(self) -> QVBoxLayout:
        col = QVBoxLayout()
        col.setSpacing(8)
        col.addStretch(2)
        self.move_btn = QPushButton(_("Verschieben  →"))
        self.move_btn.setObjectName("primary")
        self.move_btn.setMinimumWidth(190)
        self.move_btn.clicked.connect(self.on_move)
        col.addWidget(self.move_btn)
        hint = label(_("kopieren · prüfen · verlinken"), "small")
        hint.setAlignment(Qt.AlignCenter)
        col.addWidget(hint)
        col.addSpacing(26)
        self.restore_btn = QPushButton(_("←  Zurückholen"))
        self.restore_btn.setObjectName("secondary")
        self.restore_btn.clicked.connect(self.on_restore)
        col.addWidget(self.restore_btn)
        hint2 = label(_("zurückkopieren · prüfen · Link ersetzen"), "small")
        hint2.setAlignment(Qt.AlignCenter)
        hint2.setWordWrap(True)
        col.addWidget(hint2)
        col.addStretch(3)
        return col

    def _build_target(self) -> QFrame:
        f, lay = card()
        lay.addWidget(label(_("ZIEL"), "eyebrow"))
        top = QHBoxLayout()
        top.addWidget(label(_("Wohin?"), "cardTitle"))
        top.addStretch(1)
        reload_btn = QPushButton("⟳")
        reload_btn.setToolTip(_("Laufwerke neu einlesen"))
        reload_btn.setFixedWidth(40)
        reload_btn.clicked.connect(self.refresh_drives)
        top.addWidget(reload_btn)
        other = QPushButton(_("Anderer Ordner…"))
        other.clicked.connect(self._browse_target)
        top.addWidget(other)
        lay.addLayout(top)

        self.cards_box = QVBoxLayout()
        self.cards_box.setSpacing(8)
        self.cards_box.setContentsMargins(0, 0, 6, 0)
        cw = QWidget()
        cw.setLayout(self.cards_box)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidget(cw)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setMinimumHeight(260)
        lay.addWidget(scroll, 3)
        self.target_label = label("", "small", rich=True)
        self.target_label.setWordWrap(True)
        lay.addWidget(self.target_label)

        lay.addWidget(divider())
        mrow = QHBoxLayout()
        self.managed_label = label("", rich=True)
        mrow.addWidget(self.managed_label)
        mrow.addStretch(1)
        lay.addLayout(mrow)
        self.managed = QTreeWidget()
        self.managed.setColumnCount(3)
        self.managed.setHeaderLabels([_("VERSCHOBEN"), _("GRÖSSE"), _("ZUSTAND")])
        self.managed.setRootIsDecorated(False)
        mh = self.managed.header()
        mh.setSectionResizeMode(0, QHeaderView.Stretch)
        mh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        mh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.managed.itemChanged.connect(lambda *_: self._update_buttons())
        lay.addWidget(self.managed, 2)
        return f

    def _build_progress(self) -> QFrame:
        f = QFrame()
        f.setObjectName("progressCard")
        lay = QHBoxLayout(f)
        lay.setContentsMargins(18, 12, 18, 12)
        lay.setSpacing(14)
        txt = QVBoxLayout()
        txt.setSpacing(2)
        self.phase_label = label(_("Bereit."), rich=True)
        self.stats_label = label(_("Wähle links Ordner und rechts ein Ziel."), "small")
        txt.addWidget(self.phase_label)
        txt.addWidget(self.stats_label)
        lay.addLayout(txt, 2)
        self.progress = QProgressBar()
        self.progress.setRange(0, 1000)
        self.progress.setValue(0)
        self.progress.setFixedHeight(12)
        lay.addWidget(self.progress, 3)
        self.cancel_btn = QPushButton(_("Abbrechen"))
        self.cancel_btn.setObjectName("danger")
        self.cancel_btn.clicked.connect(self.on_cancel)
        self.cancel_btn.hide()
        lay.addWidget(self.cancel_btn)
        return f

    # ================================================================== Theme
    def set_theme(self, mode: str | None = None, accent: str | None = None) -> None:
        self.themes.set(mode, accent)
        self._reapply_theme()

    def _system_scheme_changed(self, *_):
        if self.themes.mode == "auto":
            self._reapply_theme()

    def _reapply_theme(self) -> None:
        self.theme = self.themes.apply(QApplication.instance())
        self.logo.set_theme(self.theme)
        self.src_bar.set_theme(self.theme)
        for c in self.cards:
            c.set_theme(self.theme)
        self.setWindowIcon(app_icon(self.theme))
        self.refresh_managed()
        self.navigate(self.source_path, keep_scroll=True)

    def switch_language(self, lang: str) -> None:
        if self.thread is not None:
            return
        self.settings.setValue("ui/language", lang)
        set_language(lang)
        geo = self.saveGeometry()
        new = MainWindow(self.themes, self.registry, [])
        new.restoreGeometry(geo)
        new.sizes.cache.update(self.sizes.cache)
        new.selected = dict(self.selected)
        for path in new.selected:
            new.sizes.get(path)
        new.refresh_selection()
        new.navigate(self.source_path)
        new.show()
        QApplication.instance()._simplinky_window = new
        self.sizes.shutdown()
        self.deleteLater()
        self.hide()

    # ================================================================== Quelle
    def _browse_source(self) -> None:
        d = QFileDialog.getExistingDirectory(self, _("Quellordner wählen"), self.source_path,
                                             QFileDialog.ShowDirsOnly | QFileDialog.DontResolveSymlinks)
        if d:
            self.navigate(d)

    def navigate(self, path: str, keep_scroll: bool = False) -> None:
        path = os.path.abspath(path)
        if not os.path.isdir(path):
            self.path_edit.setText(self.source_path)
            return
        scroll = self.tree.verticalScrollBar().value() if keep_scroll else 0
        self.source_path = path
        self.path_edit.setText(path)
        self.tree.blockSignals(True)
        self.tree.setSortingEnabled(False)
        self.tree.clear()
        show_hidden = self.hidden_cb.isChecked()
        try:
            entries = sorted(os.scandir(path), key=lambda e: e.name.lower())
        except OSError as e:
            entries = []
            self.log(_("Kann {p} nicht lesen: {err}", p=path, err=e))
        t = self.theme
        for e in entries:
            try:
                if not e.is_dir(follow_symlinks=True):
                    continue
            except OSError:
                continue
            if not show_hidden and e.name.startswith("."):
                continue
            p = e.path
            kind, status = O.link_status(p, self.registry)
            reason = None if kind == "linked" else O.check_source(p, self.registry)
            it = SortItem([("🔗 " if kind in ("linked", "link", "bad") else "") + e.name, "", ""])
            it.setData(0, PATH_ROLE, p)
            if kind == "linked":
                it.setText(2, status)
                it.setForeground(2, QColor_(t.a))
                it.setToolTip(0, _("Verlinkt nach {p}", p=self.registry.by_source(p).stored))
            elif kind == "bad":
                it.setText(2, "⚠ " + status)
                it.setForeground(2, QColor_(t.danger))
            elif reason:
                it.setText(2, reason)
                it.setForeground(2, QColor_(t.muted))
                it.setForeground(0, QColor_(t.muted))
                it.setToolTip(0, _("Nicht verschiebbar: {reason}", reason=reason))
            flags = Qt.ItemIsEnabled | Qt.ItemIsSelectable
            if not reason and kind != "linked":
                flags |= Qt.ItemIsUserCheckable
                it.setCheckState(0, Qt.Checked if p in self.selected else Qt.Unchecked)
            it.setFlags(flags)
            it.setTextAlignment(1, Qt.AlignRight | Qt.AlignVCenter)
            if kind != "linked" and not os.path.islink(p):
                size = self.sizes.get(p)
                it.setData(1, SIZE_ROLE, size)
                it.setText(1, human(size) if size is not None or self.sizes.known(p) else "…")
            self.tree.addTopLevelItem(it)
        self.tree.setSortingEnabled(True)
        self.tree.blockSignals(False)
        self._apply_filter()
        if keep_scroll:
            QTimer.singleShot(0, lambda: self.tree.verticalScrollBar().setValue(scroll))
        self._update_source_drive()

    def _apply_filter(self) -> None:
        q = self.filter_edit.text().strip().lower()
        for i in range(self.tree.topLevelItemCount()):
            it = self.tree.topLevelItem(i)
            it.setHidden(bool(q) and q not in it.text(0).lower())

    def _on_item_double(self, it: QTreeWidgetItem, _col: int) -> None:
        p = it.data(0, PATH_ROLE)
        if p and os.path.isdir(p):
            self.navigate(p)

    def _on_item_changed(self, it: QTreeWidgetItem, col: int) -> None:
        if col != 0:
            return
        p = it.data(0, PATH_ROLE)
        if it.checkState(0) == Qt.Checked:
            self.add_selection([p])
        else:
            self.remove_selection(p)

    def _tree_menu(self, pos) -> None:
        it = self.tree.itemAt(pos)
        if not it:
            return
        p = it.data(0, PATH_ROLE)
        m = QMenu(self)
        m.addAction(_("Öffnen"), lambda: self.navigate(p))
        e = self.registry.by_source(p)
        if e:
            m.addAction(_("Zurückholen…"), lambda: self.on_restore([e]))
        m.exec(QCursor.pos())

    # ================================================================== Auswahl
    def add_selection(self, paths: list[str]) -> None:
        skipped = []
        for p in paths:
            p = os.path.abspath(p)
            reason = O.check_source(p, self.registry)
            if reason:
                skipped.append(f"{p}: {reason}")
                continue
            if any(p.startswith(s + "/") for s in self.selected):
                skipped.append(f"{p}: " + _("steckt bereits in einem ausgewählten Ordner"))
                continue
            for s in [s for s in self.selected if s.startswith(p + "/")]:
                del self.selected[s]
            self.selected[p] = None
            self.sizes.get(p)
        if skipped:
            QMessageBox.information(self, _("Nicht übernommen"), "\n".join(skipped))
        self._sync_tree_checks()
        self.refresh_selection()

    def remove_selection(self, p: str) -> None:
        self.selected.pop(p, None)
        self._sync_tree_checks()
        self.refresh_selection()

    def clear_selection(self) -> None:
        self.selected.clear()
        self._sync_tree_checks()
        self.refresh_selection()

    def _sync_tree_checks(self) -> None:
        self.tree.blockSignals(True)
        for i in range(self.tree.topLevelItemCount()):
            it = self.tree.topLevelItem(i)
            if it.flags() & Qt.ItemIsUserCheckable:
                it.setCheckState(0, Qt.Checked if it.data(0, PATH_ROLE) in self.selected else Qt.Unchecked)
        self.tree.blockSignals(False)

    def selected_total(self) -> tuple[int, bool]:
        total, complete = 0, True
        for p in self.selected:
            s = self.sizes.cache.get(p)
            if s is None:
                complete = False
            else:
                total += s
        return total, complete

    def refresh_selection(self) -> None:
        self.sel_list.clear()
        home = os.path.expanduser("~")
        for p in self.selected:
            item = QListWidgetItem()
            w = QWidget()
            w.setObjectName("selRow")
            rl = QHBoxLayout(w)
            rl.setContentsMargins(10, 2, 4, 2)
            shown = "~" + p[len(home):] if p.startswith(home + "/") else p
            rl.addWidget(QLabel(shown), 1)
            rl.addWidget(label(human(self.sizes.cache.get(p)) if p in self.sizes.cache else "…", "muted"))
            x = QPushButton("✕")
            x.setObjectName("ghost")
            x.setToolTip(_("Aus der Auswahl entfernen"))
            x.clicked.connect(lambda _checked=False, pp=p: self.remove_selection(pp))
            rl.addWidget(x)
            item.setSizeHint(w.sizeHint())
            self.sel_list.addItem(item)
            self.sel_list.setItemWidget(item, w)
        total, complete = self.selected_total()
        n = len(self.selected)
        if n:
            self.sel_label.setText(_("<b>Auswahl</b> &nbsp;{n} Ordner · {size}", n=n,
                                     size=human(total) if total or complete else "…") + ("" if complete or not total else " …"))
        else:
            self.sel_label.setText(_("<b>Auswahl</b> &nbsp;<span style='opacity:.6'>Häkchen setzen oder ★ Empfohlen</span>"))
        self._update_plan()

    def _on_size(self, path: str, size) -> None:
        for i in range(self.tree.topLevelItemCount()):
            it = self.tree.topLevelItem(i)
            if it.data(0, PATH_ROLE) == path:
                it.setData(1, SIZE_ROLE, size)
                it.setText(1, human(size) if size is not None else "?")
        if path in self.selected:
            self.refresh_selection()

    def on_recommend(self) -> None:
        items = recommended.available(skip=lambda p: O.check_source(p, self.registry) is not None)
        # Verschachtelte Vorschläge (z. B. .cache/huggingface in .cache) ausblenden
        dlg = RecommendDialog(items, self.sizes, self)
        if dlg.exec():
            self.add_selection(dlg.selected())

    # ================================================================== Ziel
    def _browse_target(self) -> None:
        d = QFileDialog.getExistingDirectory(self, _("Zielordner wählen"), self.custom_target or "/media")
        if d:
            self.custom_target = d
            self.settings.setValue("target/custom", d)
            self.refresh_drives(select=d)

    def refresh_drives(self, select: str | None = None) -> None:
        prev = select or (self.target.target_root if self.target else self.settings.value("target/last", ""))
        self.drives = list_drives()
        src_drive = drive_for_path(self.source_path, self.drives)
        while self.cards_box.count():
            w = self.cards_box.takeAt(0).widget()
            if w:
                w.deleteLater()
        self.cards = []
        self.target = None
        ok = [d for d in self.drives if d.supported and d.est_gbps]
        fastest = max(ok, key=lambda d: d.est_gbps).mountpoint if ok else None
        entries: list[tuple[Drive, str | None]] = [(d, None) for d in self.drives]
        if self.custom_target and os.path.isdir(self.custom_target):
            d = drive_for_path(self.custom_target, self.drives)
            if d and self.custom_target != d.mountpoint:
                entries.insert(0, (d, self.custom_target))
        for d, custom in entries:
            same = bool(src_drive and d.disk and d.disk == src_drive.disk)
            c = DriveCard(d, self.theme, d.mountpoint == fastest, same, custom)
            c.clicked.connect(self.select_target)
            self.cards.append(c)
        # geeignete zuerst, schnellste oben
        self.cards.sort(key=lambda c: (c.problem is not None, c.custom_path is None,
                                       -(c.drive.est_gbps or 0), c.target_root))
        for c in self.cards:
            self.cards_box.addWidget(c)
        self.cards_box.addStretch(1)
        pick = next((c for c in self.cards if c.target_root == prev and not c.problem), None)
        if pick is None and not prev:
            pick = next((c for c in self.cards if not c.problem), None)
        if pick:
            self.select_target(pick)
        else:
            self._update_plan()
        self._update_source_drive()

    def select_target(self, c: DriveCard) -> None:
        self.target = c
        for x in self.cards:
            x.set_selected(x is c)
        self.settings.setValue("target/last", c.target_root)
        self._update_plan()

    def _update_source_drive(self) -> None:
        d = drive_for_path(self.source_path, self.drives) if self.drives else None
        if d:
            self.src_drive_badge.setText(f"{d.title} · {d.link_text}")
            self.src_drive_badge.setObjectName("badgeWarn" if d.throttled else "badge")
            self.src_drive_badge.setToolTip(_("Gedrosselt angebunden") if d.throttled else "")
            self.src_drive_badge.style().unpolish(self.src_drive_badge)
            self.src_drive_badge.style().polish(self.src_drive_badge)
        self._update_plan()

    def _update_plan(self) -> None:
        total = self.selected_total()[0]
        try:
            free, size = disk_free(self.source_path)
        except OSError:
            free, size = 0, 0
        src_dev = _dev(self.source_path)
        freed = sum(self.sizes.cache.get(p) or 0 for p in self.selected if _dev(p) == src_dev)
        self.src_bar.set_values(size, free, freed, "free")
        self.src_space.setText(space_text(size, free, freed, "free"))
        for c in self.cards:
            c.set_delta(total if c is self.target else 0)
        if self.target:
            text = _("Ordner werden abgelegt in &nbsp;<b>{p}</b>", p=os.path.join(self.target.target_root, "Simplinky"))
            if protect.is_locked(self.target.target_root):
                text += " &nbsp;·&nbsp; " + _("🔒 gegen Papierkorb geschützt")
            self.target_label.setText(text)
        else:
            self.target_label.setText(_("Bitte ein Ziel-Laufwerk auswählen."))
        self._update_buttons()

    # ================================================================== Verwaltete Ordner
    def refresh_managed(self) -> None:
        self.managed.blockSignals(True)
        checked = {self.managed.topLevelItem(i).data(0, PATH_ROLE) for i in range(self.managed.topLevelItemCount())
                   if self.managed.topLevelItem(i).checkState(0) == Qt.Checked}
        self.managed.clear()
        home = os.path.expanduser("~")
        t = self.theme
        for e in sorted(self.registry.entries, key=lambda e: e.source):
            shown = "~" + e.source[len(home):] if e.source.startswith(home + "/") else e.source
            health = O.entry_health(e)
            it = QTreeWidgetItem([shown, human(e.size), _("✓ verlinkt") if not health else "⚠ " + health])
            it.setData(0, PATH_ROLE, e.id)
            it.setToolTip(0, f"{e.source}\n→ {e.stored}")
            it.setTextAlignment(1, Qt.AlignRight | Qt.AlignVCenter)
            it.setForeground(2, QColor_(t.ok if not health else t.danger))
            it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsUserCheckable)
            it.setCheckState(0, Qt.Checked if e.id in checked else Qt.Unchecked)
            self.managed.addTopLevelItem(it)
        self.managed.blockSignals(False)
        n = len(self.registry.entries)
        total = sum(e.size for e in self.registry.entries)
        self.managed_label.setText(_("<b>Verschoben</b> &nbsp;{n} Ordner · {size}", n=n, size=human(total)) if n else
                                   _("<b>Verschoben</b> &nbsp;<span style='opacity:.6'>noch nichts – bereit, wenn du es bist</span>"))
        self._update_buttons()

    def _checked_entries(self) -> list[S.Entry]:
        ids = {self.managed.topLevelItem(i).data(0, PATH_ROLE) for i in range(self.managed.topLevelItemCount())
               if self.managed.topLevelItem(i).checkState(0) == Qt.Checked}
        return [e for e in self.registry.entries if e.id in ids]

    def _check_health(self) -> None:
        bad = [(e, O.entry_health(e)) for e in self.registry.entries]
        bad = [(e, h) for e, h in bad if h]
        if bad:
            self.show_banner(_("<b>Achtung:</b> ") + "<br>".join(f"{e.source}: {h}" for e, h in bad))

    # ================================================================== Aktionen
    def _update_buttons(self) -> None:
        busy = self.thread is not None
        total, complete = self.selected_total()
        can_move = bool(self.selected) and self.target is not None and not busy
        if can_move and complete and self.target:
            can_move = total + O.reserve_for(total, O.Options()) <= self.target.drive.free
        self.move_btn.setEnabled(can_move)
        self.restore_btn.setEnabled(bool(self._checked_entries()) and not busy)

    def on_move(self) -> None:
        if not self.target or not self.selected:
            return
        total, complete = self.selected_total()
        if not complete:
            QMessageBox.information(self, _("Einen Moment"), _("Die Ordnergrößen werden noch berechnet …"))
            return
        target = self.target.target_root
        try:
            free = disk_free(target)[0]
        except OSError as e:
            QMessageBox.critical(self, _("Ziel nicht erreichbar"), str(e))
            return
        reason = O.check_target(target)
        if reason:
            QMessageBox.critical(self, _("Ziel ungeeignet"), reason)
            return
        need = total + O.reserve_for(total, O.Options())
        if need > free:
            QMessageBox.critical(self, _("Zu wenig Platz"),
                                 _("Benötigt {need} (inkl. Sicherheitsreserve), frei sind {free}.", need=human(need), free=human(free)))
            return
        paths = list(self.selected)
        readers = self._readers(paths)
        home = os.path.expanduser("~")
        rows = [(f"<b>{'~' + p[len(home):] if p.startswith(home + '/') else p}</b>",
                 human(self.sizes.cache.get(p))) for p in paths]
        facts = [_("Ziel: <b>{p}</b> &nbsp;({drive}, {link})", p=os.path.join(target, "Simplinky"),
                   drive=self.target.drive.title, link=self.target.drive.link_text),
                 _("Gesamt <b>{total}</b> · danach im Ziel noch <b>{free}</b> frei", total=human(total), free=human(free - total)),
                 _("Original wird erst gelöscht, wenn Kopie geprüft und Link gesetzt ist")]
        if readers:
            facts.append(_("Nur lesend geöffnet (unkritisch): {apps}", apps=", ".join(readers)))
        dlg = ConfirmDialog(_("VERSCHIEBEN"), _("{n} Ordner verschieben?", n=len(paths)), rows, facts, [],
                            _("Jetzt verschieben"), self.deep, self)
        if not dlg.exec():
            return
        self._set_deep(dlg.deep.isChecked())
        prepared = self._close_writers(paths)
        if prepared is None:
            return
        self.start([("move", p, target) for p in paths], *prepared)

    def on_restore(self, entries: list[S.Entry] | None = None) -> None:
        entries = entries or self._checked_entries()
        if not entries:
            return
        bad = [(e, O.entry_health(e)) for e in entries]
        bad = [f"{e.source}: {h}" for e, h in bad if h]
        if bad:
            QMessageBox.critical(self, _("Zurückholen nicht möglich"), "\n".join(bad))
            return
        busy_paths = [e.stored for e in entries]
        readers = self._readers(busy_paths)
        rows, facts = [], []
        by_parent: dict[int, int] = {}
        for e in entries:
            rows.append((f"<b>{e.source}</b>", human(e.size)))
            dev = _dev(os.path.dirname(e.source))
            by_parent[dev] = by_parent.get(dev, 0) + e.size
        for e in entries:
            free = disk_free(os.path.dirname(e.source))[0]
            need = by_parent[_dev(os.path.dirname(e.source))]
            if need + O.reserve_for(need, O.Options()) > free:
                QMessageBox.critical(self, _("Zu wenig Platz"),
                                     _("Am Ursprung von {p} sind nur {free} frei, benötigt {need}.",
                                       p=e.source, free=human(free), need=human(need)))
                return
        facts.append(_("Daten werden zurückkopiert und geprüft, erst dann wird der Link ersetzt"))
        facts.append(_("Die Kopie im Ziel wird erst danach entfernt"))
        if readers:
            facts.append(_("Nur lesend geöffnet (unkritisch): {apps}", apps=", ".join(readers)))
        dlg = ConfirmDialog(_("ZURÜCKHOLEN"), _("{n} Ordner zurückholen?", n=len(entries)), rows, facts, [],
                            _("Jetzt zurückholen"), self.deep, self)
        if not dlg.exec():
            return
        self._set_deep(dlg.deep.isChecked())
        prepared = self._close_writers(busy_paths)
        if prepared is None:
            return
        self.start([("restore", e.id) for e in entries], *prepared)

    # ------------------------------------------------------------------ Programme
    def _readers(self, paths: list[str]) -> list[str]:
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            apps = procs.group(procs.scan(paths))
        finally:
            QApplication.restoreOverrideCursor()
        return [a.name for a in apps if not a.writes]

    def _close_writers(self, paths: list[str]) -> tuple[set, list] | None:
        """Fragt nach, ob schreibende Programme beendet werden sollen.

        Gibt (geduldete PIDs, Neustart-Befehle) zurück – oder None bei Abbruch.
        """
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            busy = procs.writers(paths)
        finally:
            QApplication.restoreOverrideCursor()
        if not busy:
            return set(), []
        dlg = AppsDialog(paths, self)
        if dlg.exec():
            return dlg.ignore_pids, dlg.result_restart()
        # Abgebrochen, aber evtl. schon Programme beendet -> wieder starten
        self._relaunch(dlg.result_restart())
        return None

    def _relaunch(self, cmds: list[list[str]]) -> None:
        if not cmds:
            return
        self.log(_("Starte wieder: {apps}", apps=", ".join(os.path.basename(c[0]) for c in cmds)))
        for err in procs.relaunch(cmds):
            self.log(_("Neustart fehlgeschlagen: {err}", err=err))

    def _set_deep(self, on: bool) -> None:
        self.deep = on
        self.settings.setValue("verify/deep", on)

    def start(self, tasks: list[tuple], ignore_pids: set | None = None,
              restart: list | None = None) -> None:
        opts = O.Options(deep_verify=self.deep, ignore_pids=frozenset(ignore_pids or ()))
        self.pending_restart = restart or []
        self.thread = QThread(self)
        self.worker = OpWorker(tasks, self.registry, opts)
        self.worker.moveToThread(self.thread)
        self.thread.started.connect(self.worker.run)
        self.worker.logged.connect(self.log)
        self.worker.phased.connect(self._on_phase)
        self.worker.progressed.connect(self._on_progress)
        self.worker.taskStarted.connect(self._on_task)
        self.worker.finished.connect(self._on_finished)
        self.cancel_btn.show()
        self.cancel_btn.setEnabled(True)
        self._update_buttons()
        self.tree.setEnabled(False)
        self.managed.setEnabled(False)
        self.thread.start()

    def on_cancel(self) -> None:
        if self.worker:
            self.worker.cancel()
            self.cancel_btn.setEnabled(False)
            self.phase_label.setText(_("<b>Breche ab …</b> (sicherer Zustand wird hergestellt)"))

    def _on_task(self, i: int, n: int, text: str) -> None:
        self.task_info = _("Ordner {i} von {n}", i=i + 1, n=n)
        self.log(text)

    def _on_phase(self, text: str, total) -> None:
        self.phase_total = int(total or 0)
        self.phase_t0 = time.monotonic()
        self.phase_label.setText(f"<b>{text}</b>")
        self.stats_label.setText(getattr(self, "task_info", ""))
        if self.phase_total:
            self.progress.setRange(0, 1000)
            self.progress.setValue(0)
        else:
            self.progress.setRange(0, 0)
        # Abbrechen nur in Kopier-/Prüfphasen sinnvoll
        self.cancel_btn.setEnabled(text not in (_("Setze Link"), _("Entferne Original"), _("Ersetze Link durch Ordner"), _("Entferne Daten im Ziel")) and
                                   not self.worker.cancel_event.is_set())

    def _on_progress(self, done) -> None:
        if not self.phase_total:
            return
        done = int(done)
        self.progress.setValue(int(1000 * min(1.0, done / self.phase_total)))
        dt = max(0.001, time.monotonic() - self.phase_t0)
        speed = done / dt
        eta = (self.phase_total - done) / speed if speed > 0 else 0
        self.stats_label.setText(_("{task} · {done} von {total} · {speed}/s · noch {eta}",
                                   task=getattr(self, "task_info", ""), done=human(done),
                                   total=human(self.phase_total), speed=human(speed), eta=_dur(eta)))

    def _on_finished(self, ok: int, errors: list, cancelled: bool) -> None:
        self.thread.quit()
        self.thread.wait()
        self.thread.deleteLater()
        self.worker.deleteLater()
        self.thread = self.worker = None
        self._relaunch(getattr(self, "pending_restart", []))
        self.pending_restart = []
        self.cancel_btn.hide()
        self.progress.setRange(0, 1000)
        self.progress.setValue(1000 if ok and not errors else 0)
        self.tree.setEnabled(True)
        self.managed.setEnabled(True)
        done_paths = [p for p in self.selected if self.registry.by_source(p)]
        for p in done_paths:
            self.selected.pop(p, None)
        self.sizes.invalidate()
        if cancelled:
            self.phase_label.setText(_("<b>Abgebrochen.</b>"))
            self.stats_label.setText(_("Alle Ordner sind in einem sicheren Zustand."))
        elif errors:
            self.phase_label.setText(_("<b>{ok} erfolgreich, {failed} fehlgeschlagen.</b>", ok=ok, failed=len(errors)))
            self.stats_label.setText(_("Details im Protokoll."))
            QMessageBox.warning(self, _("Nicht alles hat geklappt"),
                                "\n\n".join(errors) + "\n\n" + _("Betroffene Ordner sind unverändert geblieben."))
        else:
            self.phase_label.setText(_("<b>✓ Fertig – {n} Ordner erledigt.</b>", n=ok))
            self.stats_label.setText(_("Alles geprüft und verlinkt."))
        self.refresh_drives()
        self.navigate(self.source_path, keep_scroll=True)
        self.refresh_selection()
        self.refresh_managed()
        self._check_health()

    # ================================================================== Diverses
    def log(self, msg: str) -> None:
        self.log_view.appendPlainText(time.strftime("%H:%M:%S  ") + msg)

    def show_banner(self, html: str) -> None:
        self.banner_text.setText(html)
        self.banner.show()

    def _tick(self) -> None:
        if self.thread is None:
            for c in self.cards:
                try:
                    c.drive.free, c.drive.total = disk_free(c.drive.mountpoint)
                except OSError:
                    pass
            self._update_plan()

    def closeEvent(self, e) -> None:
        if self.thread is not None:
            QMessageBox.information(self, _("Vorgang läuft"),
                                    _("Bitte warten, bis der Vorgang fertig ist – oder zuerst „Abbrechen“ drücken."))
            e.ignore()
            return
        self.sizes.shutdown()
        super().closeEvent(e)


def QColor_(c: str):
    from PySide6.QtGui import QBrush, QColor
    return QBrush(QColor(c))


def _dev(p: str) -> int:
    try:
        return os.stat(p).st_dev
    except OSError:
        return -1


def _dur(s: float) -> str:
    s = int(s)
    if s < 60:
        return f"{s} s"
    if s < 3600:
        return f"{s // 60} min {s % 60:02d} s"
    return f"{s // 3600} h {(s % 3600) // 60:02d} min"
