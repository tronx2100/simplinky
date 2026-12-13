"""Schutz des Simplinky-Ordners im Ziel gegen versehentliches Wegräumen.

Den *Gerüst*-Ordnern (Simplinky/, Simplinky/home/, Simplinky/home/uni/ …) wird das
Schreibrecht entzogen. Dadurch scheitern „In den Papierkorb“ und Verschieben in einen
anderen Ordner. Die verschobenen Ordner selbst bleiben unverändert beschreibbar, damit
Programme normal weiterarbeiten. Root-Rechte sind nicht nötig.

Nicht abzufangen ist endgültiges Löschen (rm -rf, Shift+Entf): Es leert zuerst die
– zwangsläufig beschreibbaren – Unterordner. Dagegen helfen nur Backups.
"""

from __future__ import annotations

import contextlib
import os
import stat
from pathlib import Path

from . import TARGET_DIRNAME
from . import state as S
from .i18n import language

NOTE_NAMES = {"de": "WICHTIG – NICHT LÖSCHEN.txt", "en": "IMPORTANT – DO NOT DELETE.txt"}

NOTE_TEXT = """\
WICHTIG – NICHT LÖSCHEN
=======================

Dieser Ordner wird von Simplinky verwaltet. Die Ordner darin wurden von ihrem
ursprünglichen Ort hierher verschoben; dort steht jetzt nur noch ein Link.
Wird dieser Ordner gelöscht, verschwinden die Daten – die Links zeigen ins Leere.

Zum Rückgängigmachen bitte Simplinky öffnen und „Zurückholen“ wählen.
Der Ordner ist gegen versehentliches Verschieben in den Papierkorb geschützt.

Was wohin gehört, steht in .simplinky.json – die Unterordner spiegeln außerdem
den ursprünglichen Pfad (z. B. home/benutzer/.cache  →  /home/benutzer/.cache).


IMPORTANT – DO NOT DELETE
=========================

This folder is managed by Simplinky. The folders inside were moved here from their
original location, which now only holds a link. Deleting this folder deletes the
data – the links would point to nothing.

To undo, open Simplinky and choose “Restore”.
The folder is protected against being moved to the trash by accident.

The mapping is stored in .simplinky.json – the subfolders also mirror the
original path (e.g. home/user/.cache  →  /home/user/.cache).
"""


def simplinky_root(target_root: str) -> Path:
    return Path(target_root) / TARGET_DIRNAME


def scaffold_dirs(target_root: str, registry: S.Registry) -> list[Path]:
    """Gerüst-Ordner: Simplinky/ und alle Zwischenordner bis vor die verschobenen Ordner."""
    root = simplinky_root(target_root)
    dirs: set[Path] = {root}
    for e in registry.entries:
        if os.path.realpath(e.target_root) != os.path.realpath(target_root):
            continue
        p = Path(e.stored).parent
        while p != root and root in p.parents:
            dirs.add(p)
            p = p.parent
    # tiefste zuerst – beim Sperren egal, beim Entsperren auch; sortiert für Stabilität
    return sorted((d for d in dirs if d.is_dir() and not d.is_symlink()),
                  key=lambda d: len(d.parts), reverse=True)


def _set_writable(d: Path, writable: bool) -> None:
    try:
        mode = stat.S_IMODE(os.lstat(d).st_mode)
        new = (mode | stat.S_IWUSR) if writable else (mode & ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH))
        if new != mode:
            os.chmod(d, new)
    except OSError:
        pass


def unlock(target_root: str, registry: S.Registry) -> None:
    for d in scaffold_dirs(target_root, registry):
        _set_writable(d, True)


def note_path(target_root: str) -> Path | None:
    root = simplinky_root(target_root)
    for name in NOTE_NAMES.values():
        if (root / name).exists():
            return root / name
    return None


def _write_note(target_root: str) -> None:
    root = simplinky_root(target_root)
    if not root.is_dir() or note_path(target_root):
        return
    try:
        (root / NOTE_NAMES.get(language(), NOTE_NAMES["en"])).write_text(NOTE_TEXT, encoding="utf-8")
    except OSError:
        pass


def lock(target_root: str, registry: S.Registry) -> None:
    """Hinweisdatei sicherstellen und Gerüst sperren. Ohne Einträge: aufräumen."""
    root = simplinky_root(target_root)
    if not root.is_dir():
        return
    has_entries = any(os.path.realpath(e.target_root) == os.path.realpath(target_root)
                      for e in registry.entries)
    if not has_entries:
        _set_writable(root, True)
        n = note_path(target_root)
        if n:
            with contextlib.suppress(OSError):
                n.unlink()
        with contextlib.suppress(OSError):
            root.rmdir()          # nur wenn leer
        return
    _set_writable(root, True)
    _write_note(target_root)
    for d in scaffold_dirs(target_root, registry):
        _set_writable(d, False)


@contextlib.contextmanager
def unlocked(target_root: str, registry: S.Registry):
    """Für Simplinkys eigene Arbeit kurz entsperren – danach garantiert wieder sperren."""
    unlock(target_root, registry)
    try:
        yield
    finally:
        lock(target_root, registry)


def is_locked(target_root: str) -> bool:
    root = simplinky_root(target_root)
    try:
        return not (os.lstat(root).st_mode & stat.S_IWUSR)
    except OSError:
        return False
