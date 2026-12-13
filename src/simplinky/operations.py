"""Verschieben, Verlinken, Zurückholen – mit Journal und Wiederherstellung.

Ablauf "Verschieben" (die Quelle bleibt bis zum Schluss unangetastet):
  1. Prüfungen (Pfad, Dateisystem, Platz, Rechte)
  2. Kopie nach  <Ziel>/Simplinky/<pfad>.simplinky-partial
  3. Prüfung Kopie == Quelle (Struktur, Größen, Zeiten, optional Byte für Byte)
     und Quelle hat sich während des Kopierens nicht verändert
  4. partial -> endgültiger Name
  5. Quelle -> <quelle>.simplinky-alt  (Umbenennen, gleiches Dateisystem)
  6. Symlink <quelle> -> <Ziel>/Simplinky/<pfad>, Link prüfen
  7. <quelle>.simplinky-alt löschen

Ablauf "Zurückholen" ist das Spiegelbild. Jeder Schritt wird im Register
vermerkt, sodass ein Absturz/Stromausfall per recover() sauber aufgelöst wird.
"""

from __future__ import annotations

import os
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from . import TARGET_DIRNAME
from . import state as S
from .drives import SUPPORTED_FS, fstype_of
from .fsutil import (Cancelled, SimplinkyError, copy_tree, disk_free, human,
                     prune_empty_parents, safe_rmtree, scan_tree, snapshot, verify_tree)
from .i18n import _
from . import protect
from .procs import writers

MOVE_SUFFIX = ".simplinky-partial"
BACKUP_SUFFIX = ".simplinky-alt"
RESTORE_SUFFIX = ".simplinky-restore"

PROTECTED = {"/", "/bin", "/boot", "/dev", "/etc", "/lib", "/lib64", "/opt", "/proc", "/root",
             "/run", "/sbin", "/srv", "/sys", "/tmp", "/usr", "/var", "/home", "/media", "/mnt"}
PROTECTED_REL = {".ssh", ".gnupg", ".local", ".local/share", ".config", ".pki", ".local/share/simplinky"}


class Reporter(Protocol):
    def log(self, msg: str) -> None: ...
    def phase(self, text: str, total: int) -> None: ...
    def advance(self, n: int) -> None: ...
    def cancelled(self) -> bool: ...


class NullReporter:
    def log(self, msg: str) -> None:
        pass

    def phase(self, text: str, total: int) -> None:
        pass

    def advance(self, n: int) -> None:
        pass

    def cancelled(self) -> bool:
        return False


@dataclass
class Options:
    deep_verify: bool = True
    reserve_bytes: int = 2 * 1000**3      # mindestens so viel muss frei bleiben
    allow_same_device: bool = False       # nur für Tests
    check_writers: bool = True            # vor dem Tausch prüfen, ob noch jemand schreibt
    ignore_pids: frozenset = frozenset()  # vom Benutzer ausdrücklich geduldete Prozesse


def _guard_writers(path: str, opts: Options) -> None:
    """Letzte Sicherung: Schreibt noch ein Programm, wird abgebrochen (Original bleibt)."""
    if not opts.check_writers:
        return
    busy = writers([path], set(opts.ignore_pids))
    if busy:
        raise SimplinkyError(_("Ein Programm schreibt noch in den Ordner: {apps}. "
                               "Bitte schließen und erneut versuchen.", apps=", ".join(busy)))


def reserve_for(size: int, opts: Options) -> int:
    return opts.reserve_bytes + size // 100


def stored_path(source: str, target_root: str) -> Path:
    """Spiegelt den absoluten Quellpfad unter <Ziel>/Simplinky/ (kollisionsfrei)."""
    rel = os.path.abspath(source).lstrip("/")
    return Path(target_root) / TARGET_DIRNAME / rel


def _home() -> str:
    return os.path.realpath(os.path.expanduser("~"))


# ------------------------------------------------------------------ Prüfungen

def check_source(source: str, registry: S.Registry) -> str | None:
    """Gibt einen Grund zurück, warum *source* nicht verschoben werden darf – oder None."""
    p = os.path.abspath(source)
    if os.path.islink(p):
        e = registry.by_source(p)
        return _("ist bereits verlinkt") if e else _("ist ein Symlink")
    if not os.path.isdir(p):
        return _("ist kein Ordner")
    real = os.path.realpath(p)
    if real != p:
        return _("liegt in einem verlinkten Ordner")
    home = _home()
    if real in PROTECTED or real == home:
        return _("ist ein geschützter Systemordner")
    if real.startswith(home + "/") and os.path.relpath(real, home) in PROTECTED_REL:
        return _("ist ein geschützter Ordner")
    if os.path.basename(real) == TARGET_DIRNAME or f"/{TARGET_DIRNAME}/" in real + "/":
        return _("liegt in einem Simplinky-Ziel")
    if real.endswith((MOVE_SUFFIX, BACKUP_SUFFIX, RESTORE_SUFFIX)):
        return _("ist ein Simplinky-Zwischenordner")
    if os.path.ismount(real):
        return _("ist ein Einhängepunkt")
    st = os.lstat(real)
    if st.st_uid != os.getuid():
        return _("gehört einem anderen Benutzer")
    if not os.access(os.path.dirname(real), os.W_OK):
        return _("Elternordner ist nicht beschreibbar")
    return None


def check_target(target_root: str) -> str | None:
    t = os.path.abspath(target_root)
    if not os.path.isdir(t):
        return _("Ziel existiert nicht")
    fs = fstype_of(t)
    if fs and fs not in SUPPORTED_FS:
        return _("Dateisystem „{fs}“ unterstützt keine sauberen Links/Rechte", fs=fs)
    sroot = Path(t) / TARGET_DIRNAME
    if sroot.is_dir():
        # Der Ordner darf gesperrt sein (Schutz) – entscheidend ist, dass er uns gehört.
        if os.lstat(sroot).st_uid != os.getuid():
            return _("Ziel ist nicht beschreibbar")
    elif not os.access(t, os.W_OK):
        return _("Ziel ist nicht beschreibbar")
    return None


# ------------------------------------------------------------------ Verschieben

def move_folder(source: str, target_root: str, registry: S.Registry,
                opts: Options | None = None, rep: Reporter | None = None) -> S.Entry:
    with protect.unlocked(os.path.realpath(target_root), registry):
        return _move_folder(source, target_root, registry, opts, rep)


def _move_folder(source: str, target_root: str, registry: S.Registry,
                 opts: Options | None = None, rep: Reporter | None = None) -> S.Entry:
    opts = opts or Options()
    rep = rep or NullReporter()
    src = os.path.abspath(source)
    target_root = os.path.realpath(target_root)

    reason = check_source(src, registry)
    if reason:
        raise SimplinkyError(_("{src} {reason}.", src=src, reason=reason))
    reason = check_target(target_root)
    if reason:
        raise SimplinkyError(_("{reason}.", reason=reason))
    if not opts.allow_same_device and os.lstat(src).st_dev == os.stat(target_root).st_dev:
        raise SimplinkyError(_("Quelle und Ziel liegen auf demselben Laufwerk – Verschieben bringt nichts."))
    if target_root == src or target_root.startswith(src + "/"):
        raise SimplinkyError(_("Das Ziel liegt innerhalb der Quelle."))

    dest = stored_path(src, target_root)
    staging = dest.with_name(dest.name + MOVE_SUFFIX)
    sroot = Path(target_root) / TARGET_DIRNAME
    if os.path.lexists(dest):
        raise SimplinkyError(_("Im Ziel existiert bereits: {p}", p=dest))

    rep.phase(_("Analysiere {name} …", name=os.path.basename(src)), 0)
    info = scan_tree(src, rep.cancelled)
    if info.mounts:
        raise SimplinkyError(_("Enthält eingehängte Ordner (z. B. {p}) – abgebrochen.", p=info.mounts[0]))
    if info.unreadable:
        raise SimplinkyError(_("Nicht lesbar: {p}", p=info.unreadable[0])
                             + (_(" (+{n} weitere)", n=len(info.unreadable) - 1) if len(info.unreadable) > 1 else ""))
    free = disk_free(target_root)[0]
    need = info.needed + reserve_for(info.needed, opts)
    if free < need:
        raise SimplinkyError(_("Zu wenig Platz im Ziel: benötigt {need} (inkl. Reserve), frei {free}.",
                               need=human(need), free=human(free)))
    for s in info.skipped:
        rep.log(_("Hinweis: Spezialdatei wird nicht kopiert: {p}", p=s))

    dest.parent.mkdir(parents=True, exist_ok=True)
    if os.path.lexists(staging):
        safe_rmtree(staging, [sroot])

    entry = registry.add(S.Entry(source=src, stored=str(dest), target_root=target_root,
                                 size=info.needed, files=info.files, status=S.COPYING))
    try:
        before = snapshot(src, rep.cancelled)
        rep.phase(_("Kopiere {name}", name=os.path.basename(src)), info.apparent)
        copy_tree(src, staging, rep.advance, rep.cancelled)
        os.sync()

        if snapshot(src, rep.cancelled) != before:
            raise SimplinkyError(_("Die Quelle wurde während des Kopierens verändert. "
                                   "Bitte das zugehörige Programm schließen und erneut versuchen."))
        rep.phase(_("Prüfe Kopie (Byte für Byte)") if opts.deep_verify else _("Prüfe Kopie"),
                  info.apparent if opts.deep_verify else 0)
        problems = verify_tree(src, staging, opts.deep_verify, rep.advance, rep.cancelled, src_snap=before)
        if problems:
            raise SimplinkyError(_("Kopie weicht ab:\n  {details}", details="\n  ".join(problems[:10])))
        _guard_writers(src, opts)
        if snapshot(src, rep.cancelled) != before:
            raise SimplinkyError(_("Die Quelle wurde während des Kopierens verändert. "
                                   "Bitte das zugehörige Programm schließen und erneut versuchen."))
        os.rename(staging, dest)
    except BaseException:
        rep.log(_("Abbruch – räume Teilkopie auf, die Quelle bleibt unverändert."))
        for p in (staging, dest):
            if os.path.lexists(p):
                try:
                    safe_rmtree(p, [sroot])
                except OSError as e:
                    rep.log(_("Konnte {p} nicht entfernen: {err}", p=p, err=e))
        prune_empty_parents(dest, sroot)
        registry.remove(entry)
        raise

    # ---- ab hier kein Abbruch mehr: Tausch Quelle <-> Link
    rep.phase(_("Setze Link"), 0)
    registry.set_status(entry, S.SWAPPING)
    backup = src + BACKUP_SUFFIX
    if os.path.lexists(backup):
        raise SimplinkyError(_("Es existiert bereits {p} – bitte prüfen.", p=backup))
    os.rename(src, backup)
    try:
        os.symlink(str(dest), src)
        if os.path.realpath(src) != os.path.realpath(dest) or not os.path.isdir(src):
            raise SimplinkyError(_("Link zeigt nicht auf die Kopie."))
    except BaseException:
        if os.path.islink(src):
            os.unlink(src)
        os.rename(backup, src)
        safe_rmtree(dest, [sroot])
        prune_empty_parents(dest, sroot)
        registry.remove(entry)
        raise
    registry.set_status(entry, S.LINKED)

    rep.phase(_("Entferne Original"), 0)
    try:
        safe_rmtree(backup, [os.path.dirname(src)])
    except OSError as e:
        rep.log(_("Warnung: Original-Sicherung {p} konnte nicht entfernt werden: {err}", p=backup, err=e))
    rep.log(f"✔ {src} → {dest}")
    return entry


# ------------------------------------------------------------------ Zurückholen

def entry_health(e: S.Entry) -> str | None:
    """None = alles in Ordnung, sonst Problembeschreibung."""
    if e.status != S.LINKED:
        return _("unvollständiger Vorgang")
    if not os.path.isdir(e.target_root):
        return _("Ziellaufwerk nicht eingehängt")
    if not os.path.islink(e.source):
        return _("Quelle ist kein Link mehr")
    if os.readlink(e.source) != e.stored:
        return _("Link zeigt woanders hin")
    if not os.path.isdir(e.stored):
        return _("Daten im Ziel fehlen")
    return None


def restore_entry(entry: S.Entry, registry: S.Registry,
                  opts: Options | None = None, rep: Reporter | None = None) -> None:
    with protect.unlocked(entry.target_root, registry):
        _restore_entry(entry, registry, opts, rep)


def _restore_entry(entry: S.Entry, registry: S.Registry,
                   opts: Options | None = None, rep: Reporter | None = None) -> None:
    opts = opts or Options()
    rep = rep or NullReporter()
    src, dest = entry.source, entry.stored
    sroot = entry.simplinky_root
    problem = entry_health(entry)
    if problem:
        raise SimplinkyError(_("{src}: {problem}.", src=src, problem=problem))

    staging = src + RESTORE_SUFFIX
    parent = os.path.dirname(src)
    if not os.access(parent, os.W_OK):
        raise SimplinkyError(_("{p} ist nicht beschreibbar.", p=parent))
    rep.phase(_("Analysiere {name} …", name=os.path.basename(src)), 0)
    info = scan_tree(dest, rep.cancelled)
    free = disk_free(parent)[0]
    need = info.needed + reserve_for(info.needed, opts)
    if free < need:
        raise SimplinkyError(_("Zu wenig Platz am Ursprung: benötigt {need} (inkl. Reserve), frei {free}.",
                               need=human(need), free=human(free)))
    if os.path.lexists(staging):
        safe_rmtree(staging, [parent])

    registry.set_status(entry, S.R_COPYING)
    try:
        before = snapshot(dest, rep.cancelled)
        rep.phase(_("Hole {name} zurück", name=os.path.basename(src)), info.apparent)
        copy_tree(dest, staging, rep.advance, rep.cancelled)
        os.sync()
        if snapshot(dest, rep.cancelled) != before:
            raise SimplinkyError(_("Die Daten wurden während des Kopierens verändert. "
                                   "Bitte das zugehörige Programm schließen und erneut versuchen."))
        rep.phase(_("Prüfe Kopie (Byte für Byte)") if opts.deep_verify else _("Prüfe Kopie"),
                  info.apparent if opts.deep_verify else 0)
        problems = verify_tree(dest, staging, opts.deep_verify, rep.advance, rep.cancelled, src_snap=before)
        if problems:
            raise SimplinkyError(_("Kopie weicht ab:\n  {details}", details="\n  ".join(problems[:10])))
    except BaseException:
        rep.log(_("Abbruch – räume Teilkopie auf, der Link bleibt bestehen."))
        if os.path.lexists(staging):
            safe_rmtree(staging, [parent])
        registry.set_status(entry, S.LINKED)
        raise

    try:
        _guard_writers(dest, opts)
    except BaseException:
        safe_rmtree(staging, [parent])
        registry.set_status(entry, S.LINKED)
        raise
    rep.phase(_("Ersetze Link durch Ordner"), 0)
    registry.set_status(entry, S.R_SWAPPING)
    os.unlink(src)
    try:
        os.rename(staging, src)
    except BaseException:
        os.symlink(dest, src)
        safe_rmtree(staging, [parent])
        registry.set_status(entry, S.LINKED)
        raise
    registry.set_status(entry, S.R_CLEANUP)

    rep.phase(_("Entferne Daten im Ziel"), 0)
    _finish_restore(entry, registry, rep)
    rep.log(f"✔ {dest} → {src}")


def _finish_restore(entry: S.Entry, registry: S.Registry, rep: Reporter) -> None:
    sroot = entry.simplinky_root
    if os.path.isdir(entry.source) and not os.path.islink(entry.source):
        if os.path.lexists(entry.stored):
            try:
                safe_rmtree(entry.stored, [sroot])
            except OSError as e:
                rep.log(_("Warnung: {p} konnte nicht entfernt werden: {err}", p=entry.stored, err=e))
        prune_empty_parents(Path(entry.stored), sroot)
    registry.remove(entry)


# ------------------------------------------------------------------ Wiederherstellung

def recover(registry: S.Registry, rep: Reporter | None = None) -> list[str]:
    """Löst unterbrochene Vorgänge (Absturz, Stromausfall) sicher auf."""
    rep = rep or NullReporter()
    notes: list[str] = []
    for e in list(registry.entries):
        if e.status == S.LINKED:
            continue
        if not os.path.isdir(e.target_root):
            notes.append(_("{src}: Ziel {target} nicht verfügbar – Wiederherstellung später.",
                           src=e.source, target=e.target_root))
            continue
        with protect.unlocked(e.target_root, registry):
            _recover_entry(e, registry, rep, notes)
    for n in notes:
        rep.log(n)
    return notes


def _recover_entry(e: S.Entry, registry: S.Registry, rep: Reporter, notes: list[str]) -> None:
    src, dest = e.source, e.stored
    sroot = e.simplinky_root
    staging = dest + MOVE_SUFFIX
    backup = src + BACKUP_SUFFIX
    rstaging = src + RESTORE_SUFFIX
    parent = os.path.dirname(src)
    try:
        if e.status == S.COPYING:
            if os.path.isdir(src) and not os.path.islink(src):
                for p in (staging, dest):
                    if os.path.lexists(p):
                        safe_rmtree(p, [sroot])
                prune_empty_parents(Path(dest), sroot)
                registry.remove(e)
                notes.append(_("{src}: abgebrochenes Verschieben verworfen, Original unverändert.", src=src))
            else:
                notes.append(_("{src}: unklarer Zustand – bitte manuell prüfen.", src=src))
        elif e.status == S.SWAPPING:
            if os.path.islink(src) and os.readlink(src) == dest and os.path.isdir(dest):
                if os.path.lexists(backup):
                    safe_rmtree(backup, [parent])
                registry.set_status(e, S.LINKED)
                notes.append(_("{src}: Verschieben abgeschlossen.", src=src))
            elif not os.path.lexists(src) and os.path.isdir(backup):
                os.rename(backup, src)
                if os.path.lexists(dest):
                    safe_rmtree(dest, [sroot])
                prune_empty_parents(Path(dest), sroot)
                registry.remove(e)
                notes.append(_("{src}: Original wiederhergestellt.", src=src))
            elif os.path.isdir(src) and not os.path.islink(src) and not os.path.lexists(backup):
                if os.path.lexists(dest):
                    safe_rmtree(dest, [sroot])
                prune_empty_parents(Path(dest), sroot)
                registry.remove(e)
                notes.append(_("{src}: Verschieben verworfen, Original unverändert.", src=src))
            else:
                notes.append(_("{src}: unklarer Zustand – bitte manuell prüfen.", src=src))
        elif e.status == S.R_COPYING:
            if os.path.lexists(rstaging):
                safe_rmtree(rstaging, [parent])
            registry.set_status(e, S.LINKED)
            notes.append(_("{src}: abgebrochenes Zurückholen verworfen, Link besteht weiter.", src=src))
        elif e.status == S.R_SWAPPING:
            if os.path.islink(src):
                if os.path.lexists(rstaging):
                    safe_rmtree(rstaging, [parent])
                registry.set_status(e, S.LINKED)
                notes.append(_("{src}: Zurückholen verworfen, Link besteht weiter.", src=src))
            elif not os.path.lexists(src) and os.path.isdir(rstaging):
                os.rename(rstaging, src)
                registry.set_status(e, S.R_CLEANUP)
                _finish_restore(e, registry, rep)
                notes.append(_("{src}: Zurückholen abgeschlossen.", src=src))
            elif os.path.isdir(src):
                registry.set_status(e, S.R_CLEANUP)
                _finish_restore(e, registry, rep)
                notes.append(_("{src}: Zurückholen abgeschlossen.", src=src))
            else:
                notes.append(_("{src}: unklarer Zustand – bitte manuell prüfen.", src=src))
        elif e.status == S.R_CLEANUP:
            _finish_restore(e, registry, rep)
            notes.append(_("{src}: Aufräumen nach Zurückholen abgeschlossen.", src=src))
    except OSError as ex:
        notes.append(_("{src}: Wiederherstellung fehlgeschlagen: {err}", src=src, err=ex))


def link_status(path: str, registry: S.Registry) -> tuple[str, str]:
    """(kind, text) für die Anzeige in der Quellliste."""
    e = registry.by_source(path)
    if e:
        h = entry_health(e)
        return ("bad", h) if h else ("linked", "→ " + e.target_root)
    if os.path.islink(path):
        return ("link", "Symlink")
    try:
        if stat.S_ISDIR(os.lstat(path).st_mode) and os.path.ismount(path):
            return ("mount", _("Einhängepunkt"))
    except OSError:
        pass
    return ("", "")
