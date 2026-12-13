"""Startpunkt: python -m simplinky  bzw.  simplinky"""

from __future__ import annotations

import os
import sys


def main() -> int:
    if os.geteuid() == 0:
        print("Simplinky bitte als normaler Benutzer starten, nicht als root.", file=sys.stderr)
        return 1

    from PySide6.QtWidgets import QApplication, QMessageBox

    from . import __version__
    from . import operations as O
    from . import state as S
    from .drives import list_drives
    from .ui.main_window import MainWindow
    from .ui.theme import ThemeManager

    app = QApplication(sys.argv)
    app.setApplicationName("Simplinky")
    app.setApplicationVersion(__version__)
    app.setDesktopFileName("simplinky")
    app.setStyle("Fusion")
    themes = ThemeManager()
    themes.apply(app)

    lock = S.InstanceLock()
    if not lock.acquire():
        QMessageBox.warning(None, "Simplinky", "Simplinky läuft bereits.")
        return 1

    registry = S.Registry()
    for d in list_drives():
        registry.import_manifest(d.mountpoint)
    notes = O.recover(registry)

    win = MainWindow(themes, registry, notes)
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
