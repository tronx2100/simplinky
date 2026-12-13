"""Startpunkt: python -m simplinky  bzw.  simplinky"""

from __future__ import annotations

import os
import sys


def main() -> int:
    if os.geteuid() == 0:
        from .i18n import _, set_language
        set_language("auto")
        print(_("Simplinky bitte als normaler Benutzer starten, nicht als root."), file=sys.stderr)
        return 1

    from PySide6.QtWidgets import QApplication, QMessageBox

    from . import __version__
    from . import operations as O
    from . import state as S
    from .drives import list_drives
    from .i18n import _, set_language
    from .ui.main_window import MainWindow
    from .ui.theme import ThemeManager

    app = QApplication(sys.argv)
    app.setApplicationName("Simplinky")
    app.setApplicationVersion(__version__)
    app.setDesktopFileName("simplinky")
    app.setStyle("Fusion")
    themes = ThemeManager()
    set_language(themes.settings.value("ui/language", "auto"))
    themes.apply(app)

    lock = S.InstanceLock()
    if not lock.acquire():
        QMessageBox.warning(None, "Simplinky", _("Simplinky läuft bereits."))
        return 1

    registry = S.Registry()
    for d in list_drives():
        registry.import_manifest(d.mountpoint)
    notes = O.recover(registry)
    # Bestehende Simplinky-Ordner gegen versehentliches Wegräumen sperren
    from . import protect
    for root in {e.target_root for e in registry.entries}:
        if os.path.isdir(root):
            protect.lock(root, registry)

    win = MainWindow(themes, registry, notes)
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
