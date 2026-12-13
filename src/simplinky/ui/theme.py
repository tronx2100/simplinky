"""Farbthemen (Hell/Dunkel × Akzent) und das zugehörige Qt-Stylesheet."""

from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass

from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QColor, QGuiApplication, QPalette


@dataclass(frozen=True)
class Accent:
    name: str
    a: str          # Verlaufsstart
    b: str          # Verlaufsende
    a_light: str    # kräftigere Variante für helle Flächen
    b_light: str


ACCENTS = {
    "aurora": Accent("Aurora", "#34d399", "#3b82f6", "#059669", "#2563eb"),
    "violett": Accent("Violett", "#a78bfa", "#ec4899", "#7c3aed", "#db2777"),
    "sunset": Accent("Sunset", "#fbbf24", "#f43f5e", "#d97706", "#e11d48"),
    "ozean": Accent("Ozean", "#22d3ee", "#6366f1", "#0891b2", "#4f46e5"),
}


@dataclass(frozen=True)
class Theme:
    dark: bool
    accent: Accent
    bg: str
    surface: str
    surface2: str
    border: str
    text: str
    muted: str
    track: str
    used: str
    ok: str
    warn: str
    danger: str

    @property
    def a(self) -> str:
        return self.accent.a if self.dark else self.accent.a_light

    @property
    def b(self) -> str:
        return self.accent.b if self.dark else self.accent.b_light

    @property
    def on_accent(self) -> str:
        return "#0b0e14" if self.dark else "#ffffff"


def make_theme(dark: bool, accent_key: str) -> Theme:
    acc = ACCENTS.get(accent_key, ACCENTS["aurora"])
    if dark:
        return Theme(True, acc, bg="#0c0f16", surface="#141822", surface2="#1b2030",
                     border="#262c3c", text="#e8ebf3", muted="#8b93a8", track="#222839",
                     used="#4a5368", ok="#34d399", warn="#fbbf24", danger="#f87171")
    return Theme(False, acc, bg="#f3f5fa", surface="#ffffff", surface2="#eef1f7",
                 border="#dce1eb", text="#141824", muted="#646e85", track="#e5e9f1",
                 used="#a3acbf", ok="#059669", warn="#b45309", danger="#dc2626")


class ThemeManager:
    """Lädt/speichert die Wahl und erzeugt das Stylesheet."""

    def __init__(self):
        self.settings = QSettings("simplinky", "simplinky")
        self.mode = self.settings.value("theme/mode", "auto")         # auto | light | dark
        self.accent = self.settings.value("theme/accent", "aurora")

    def system_dark(self) -> bool:
        hints = QGuiApplication.styleHints()
        try:
            scheme = hints.colorScheme()
            if scheme == Qt.ColorScheme.Dark:
                return True
            if scheme == Qt.ColorScheme.Light:
                return False
        except AttributeError:
            pass
        return QGuiApplication.palette().color(QPalette.Window).lightness() < 128

    def current(self) -> Theme:
        dark = self.system_dark() if self.mode == "auto" else self.mode == "dark"
        return make_theme(dark, self.accent)

    def set(self, mode: str | None = None, accent: str | None = None) -> None:
        if mode:
            self.mode = mode
            self.settings.setValue("theme/mode", mode)
        if accent:
            self.accent = accent
            self.settings.setValue("theme/accent", accent)

    def apply(self, app) -> Theme:
        t = self.current()
        pal = QPalette()
        for role, col in ((QPalette.Window, t.bg), (QPalette.Base, t.surface),
                          (QPalette.AlternateBase, t.surface2), (QPalette.Text, t.text),
                          (QPalette.WindowText, t.text), (QPalette.Button, t.surface2),
                          (QPalette.ButtonText, t.text), (QPalette.Highlight, t.a),
                          (QPalette.HighlightedText, t.on_accent), (QPalette.ToolTipBase, t.surface2),
                          (QPalette.ToolTipText, t.text), (QPalette.PlaceholderText, t.muted)):
            pal.setColor(role, QColor(col))
        app.setPalette(pal)
        app.setStyleSheet(stylesheet(t))
        return t


def _alpha(hex_color: str, a: float) -> str:
    c = QColor(hex_color)
    return f"rgba({c.red()},{c.green()},{c.blue()},{a})"


def _check_icon(color: str) -> str:
    """Schreibt ein Häkchen-SVG in der passenden Farbe und gibt den Pfad zurück."""
    d = os.path.join(tempfile.gettempdir(), f"simplinky-{os.getuid()}")
    os.makedirs(d, mode=0o700, exist_ok=True)
    path = os.path.join(d, f"check-{color.lstrip('#')}.svg")
    if not os.path.exists(path):
        with open(path, "w") as f:
            f.write('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">'
                    f'<path d="M3.5 8.5l3 3 6-7" fill="none" stroke="{color}" stroke-width="2.4" '
                    'stroke-linecap="round" stroke-linejoin="round"/></svg>')
    return path


def stylesheet(t: Theme) -> str:
    check = _check_icon(t.on_accent)
    grad = f"qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 {t.a}, stop:1 {t.b})"
    return f"""
* {{ font-family: "Inter", "Cantarell", "Noto Sans", sans-serif; font-size: 10.5pt; color: {t.text}; }}
QMainWindow, QDialog, #root {{ background: {t.bg}; }}
QToolTip {{ background: {t.surface2}; color: {t.text}; border: 1px solid {t.border}; padding: 6px; border-radius: 6px; }}

#card {{ background: {t.surface}; border: 1px solid {t.border}; border-radius: 18px; }}
#cardTitle {{ font-size: 15pt; font-weight: 700; }}
#eyebrow {{ color: {t.a}; font-size: 8.5pt; font-weight: 700; letter-spacing: 2px; }}
#muted {{ color: {t.muted}; }}
#small {{ color: {t.muted}; font-size: 9pt; }}
#wordmark {{ font-size: 22pt; font-weight: 800; letter-spacing: -0.5px; }}
#tagline {{ color: {t.muted}; font-size: 10pt; }}

QPushButton {{ background: {t.surface2}; border: 1px solid {t.border}; border-radius: 10px;
               padding: 8px 14px; font-weight: 600; }}
QPushButton:hover {{ border-color: {t.a}; }}
QPushButton:pressed {{ background: {t.track}; }}
QPushButton:disabled {{ color: {t.muted}; border-color: {t.border}; background: {t.surface}; }}
QPushButton#primary {{ background: {grad}; color: {t.on_accent}; border: none; font-size: 12pt;
                      font-weight: 800; padding: 14px 18px; border-radius: 14px; }}
QPushButton#primary:hover {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 {t.b}, stop:1 {t.a}); }}
QPushButton#primary:disabled {{ background: {t.track}; color: {t.muted}; }}
QPushButton#secondary {{ background: transparent; border: 2px solid {t.a}; color: {t.a}; font-size: 11pt;
                        font-weight: 800; padding: 11px 16px; border-radius: 14px; }}
QPushButton#secondary:hover {{ background: {_alpha(t.a, 0.12)}; }}
QPushButton#secondary:disabled {{ border-color: {t.border}; color: {t.muted}; }}
QPushButton#pill {{ background: {_alpha(t.a, 0.14)}; color: {t.a}; border: 1px solid {_alpha(t.a, 0.35)};
                   border-radius: 15px; padding: 6px 14px; font-weight: 700; }}
QPushButton#pill:hover {{ background: {_alpha(t.a, 0.24)}; }}
QPushButton#ghost {{ background: transparent; border: none; padding: 6px 8px; color: {t.muted}; }}
QPushButton#ghost:hover {{ color: {t.text}; background: {t.surface2}; }}
QPushButton#danger {{ background: transparent; border: 1px solid {t.danger}; color: {t.danger}; }}
QToolButton {{ background: {t.surface2}; border: 1px solid {t.border}; border-radius: 10px; padding: 6px 10px; }}
QToolButton:hover {{ border-color: {t.a}; }}
QToolButton::menu-indicator {{ image: none; }}

QLineEdit {{ background: {t.surface2}; border: 1px solid {t.border}; border-radius: 10px; padding: 8px 10px;
             selection-background-color: {t.a}; }}
QLineEdit:focus {{ border-color: {t.a}; }}

QTreeWidget, QListWidget {{ background: transparent; border: none; outline: none; }}
QTreeWidget::item, QListWidget::item {{ padding: 6px 4px; border-radius: 8px; }}
QTreeWidget::item:hover, QListWidget::item:hover {{ background: {t.surface2}; }}
QTreeWidget::item:selected, QListWidget::item:selected {{ background: {_alpha(t.a, 0.16)}; color: {t.text}; }}
QHeaderView {{ background: transparent; border: none; }}
QHeaderView::section {{ background: transparent; color: {t.muted}; border: none; border-bottom: 1px solid {t.border};
                        padding: 6px 4px; font-size: 9pt; font-weight: 700; }}
QTreeView::indicator, QListView::indicator, QCheckBox::indicator {{ width: 18px; height: 18px; border-radius: 6px;
        border: 2px solid {t.muted}; background: transparent; }}
QTreeView::indicator:checked, QListView::indicator:checked, QCheckBox::indicator:checked {{
        background: {grad}; border-color: {t.a};
        image: url({check}); }}
QTreeView::indicator:disabled, QListView::indicator:disabled {{ border-color: {t.border}; }}
QCheckBox {{ spacing: 8px; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {t.track}; border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {t.used}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {t.track}; border-radius: 4px; min-width: 30px; }}

QProgressBar {{ background: {t.track}; border: none; border-radius: 6px; height: 12px; text-align: center;
                color: transparent; }}
QProgressBar::chunk {{ background: {grad}; border-radius: 6px; }}

QPlainTextEdit {{ background: {t.surface2}; border: 1px solid {t.border}; border-radius: 12px; padding: 8px;
                  font-family: "JetBrains Mono", "Fira Code", monospace; font-size: 9.5pt; }}
QMenu {{ background: {t.surface}; border: 1px solid {t.border}; border-radius: 10px; padding: 6px; }}
QMenu::item {{ padding: 7px 18px; border-radius: 6px; }}
QMenu::item:selected {{ background: {_alpha(t.a, 0.16)}; }}
QMenu::separator {{ height: 1px; background: {t.border}; margin: 4px 8px; }}
QMenu::indicator {{ width: 14px; height: 14px; }}

#driveCard {{ background: {t.surface2}; border: 1px solid {t.border}; border-radius: 14px; }}
#driveCard:hover {{ border-color: {_alpha(t.a, 0.6)}; }}
#driveCard[selected="true"] {{ border: 2px solid {t.a}; background: {_alpha(t.a, 0.07)}; }}
#driveCard[disabled="true"] {{ background: {t.surface}; }}
#badge {{ background: {t.track}; color: {t.muted}; border-radius: 8px; padding: 2px 8px; font-size: 8.5pt; font-weight: 700; }}
#badgeFast {{ background: {grad}; color: {t.on_accent}; border-radius: 8px; padding: 2px 8px; font-size: 8.5pt; font-weight: 800; }}
#badgeWarn {{ background: {_alpha(t.warn, 0.16)}; color: {t.warn}; border-radius: 8px; padding: 2px 8px; font-size: 8.5pt; font-weight: 700; }}
#badgeBad {{ background: {_alpha(t.danger, 0.16)}; color: {t.danger}; border-radius: 8px; padding: 2px 8px; font-size: 8.5pt; font-weight: 700; }}
#banner {{ background: {_alpha(t.warn, 0.12)}; border: 1px solid {_alpha(t.warn, 0.5)}; border-radius: 12px; }}
#bannerText {{ color: {t.text}; }}
#selRow {{ background: {t.surface2}; border-radius: 10px; }}
#divider {{ background: {t.border}; max-height: 1px; min-height: 1px; }}
#progressCard {{ background: {t.surface}; border: 1px solid {t.border}; border-radius: 16px; }}
#stat {{ font-size: 18pt; font-weight: 800; }}
"""
