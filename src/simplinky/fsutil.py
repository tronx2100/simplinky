"""Dateisystem-Helfer: Größen ermitteln, Bäume kopieren und vergleichen.

Alles hier folgt niemals Symlinks und überschreitet keine Dateisystemgrenzen.
"""

from __future__ import annotations

import errno
import hashlib
import os
import queue
import shutil
import stat
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable
from .i18n import _, decimal

CHUNK = 16 * 1024 * 1024

ProgressFn = Callable[[int], None]
CancelFn = Callable[[], bool]


class Cancelled(Exception):
    """Der Vorgang wurde vom Benutzer abgebrochen."""


class SimplinkyError(Exception):
    """Fehler mit einer für Menschen lesbaren Meldung."""


def _noop(_n: int) -> None:
    pass


def _never() -> bool:
    return False


# --------------------------------------------------------------------- Größen

@dataclass
class TreeInfo:
    files: int = 0
    dirs: int = 0
    links: int = 0
    apparent: int = 0          # Summe der Dateigrößen
    disk: int = 0              # tatsächlich belegte Blöcke
    skipped: list[str] = field(default_factory=list)   # Sockets, Geräte …
    mounts: list[str] = field(default_factory=list)    # eingehängte Unterordner
    unreadable: list[str] = field(default_factory=list)

    @property
    def needed(self) -> int:
        """Konservative Schätzung des Platzbedarfs am Ziel."""
        return max(self.apparent, self.disk)


def scan_tree(root: str | os.PathLike, cancel: CancelFn = _never) -> TreeInfo:
    root = os.fspath(root)
    info = TreeInfo()
    root_dev = os.lstat(root).st_dev
    stack = [root]
    while stack:
        if cancel():
            raise Cancelled()
        current = stack.pop()
        try:
            it = os.scandir(current)
        except OSError:
            info.unreadable.append(current)
            continue
        with it:
            for entry in it:
                try:
                    st = entry.stat(follow_symlinks=False)
                except OSError:
                    info.unreadable.append(entry.path)
                    continue
                mode = st.st_mode
                if stat.S_ISDIR(mode):
                    if st.st_dev != root_dev:
                        info.mounts.append(entry.path)
                        continue
                    info.dirs += 1
                    info.disk += st.st_blocks * 512
                    stack.append(entry.path)
                elif stat.S_ISREG(mode):
                    info.files += 1
                    info.apparent += st.st_size
                    info.disk += st.st_blocks * 512
                    if not os.access(entry.path, os.R_OK):
                        info.unreadable.append(entry.path)
                elif stat.S_ISLNK(mode):
                    info.links += 1
                elif stat.S_ISFIFO(mode):
                    info.files += 1
                else:
                    info.skipped.append(entry.path)
    return info


def tree_size(root: str | os.PathLike, cancel: CancelFn = _never) -> int:
    return scan_tree(root, cancel).needed


# ------------------------------------------------------------------- Kopieren

def _copy_file(src: str, dst: str, progress: ProgressFn, cancel: CancelFn) -> None:
    fd_in = os.open(src, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        fd_out = os.open(dst, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        try:
            use_cfr = hasattr(os, "copy_file_range")
            copied = 0
            while True:
                if cancel():
                    raise Cancelled()
                n = 0
                if use_cfr:
                    try:
                        n = os.copy_file_range(fd_in, fd_out, CHUNK)
                    except OSError as e:
                        if copied == 0 and e.errno in (errno.EXDEV, errno.ENOSYS, errno.EINVAL,
                                                       errno.EOPNOTSUPP, errno.EPERM):
                            use_cfr = False
                            continue
                        raise
                else:
                    buf = os.read(fd_in, CHUNK)
                    if buf:
                        view = memoryview(buf)
                        while view:
                            w = os.write(fd_out, view)
                            view = view[w:]
                    n = len(buf)
                if n == 0:
                    break
                copied += n
                progress(n)
        finally:
            os.close(fd_out)
    finally:
        os.close(fd_in)
    shutil.copystat(src, dst, follow_symlinks=False)


def copy_tree(src: str | os.PathLike, dst: str | os.PathLike,
              progress: ProgressFn = _noop, cancel: CancelFn = _never) -> list[str]:
    """Kopiert *src* nach *dst* (dst darf nicht existieren).

    Symlinks werden als Symlinks kopiert, Rechte/Zeiten/xattrs übernommen.
    Sockets und Gerätedateien werden übersprungen und zurückgegeben.
    """
    src, dst = os.fspath(src), os.fspath(dst)
    if os.path.lexists(dst):
        raise SimplinkyError(_("Zielordner existiert bereits: {p}", p=dst))
    root_dev = os.lstat(src).st_dev
    skipped: list[str] = []
    dirs_done: list[tuple[str, str]] = []

    os.mkdir(dst, 0o700)
    dirs_done.append((src, dst))
    stack = [(src, dst)]
    while stack:
        s_dir, d_dir = stack.pop()
        with os.scandir(s_dir) as it:
            for entry in it:
                if cancel():
                    raise Cancelled()
                s = entry.path
                d = os.path.join(d_dir, entry.name)
                st = entry.stat(follow_symlinks=False)
                mode = st.st_mode
                if stat.S_ISDIR(mode):
                    if st.st_dev != root_dev:
                        raise SimplinkyError(_("Enthält einen eingehängten Ordner: {p}", p=s))
                    os.mkdir(d, 0o700)
                    dirs_done.append((s, d))
                    stack.append((s, d))
                elif stat.S_ISREG(mode):
                    _copy_file(s, d, progress, cancel)
                elif stat.S_ISLNK(mode):
                    os.symlink(os.readlink(s), d)
                    try:
                        os.utime(d, ns=(st.st_atime_ns, st.st_mtime_ns), follow_symlinks=False)
                    except OSError:
                        pass
                elif stat.S_ISFIFO(mode):
                    os.mkfifo(d, stat.S_IMODE(mode))
                else:
                    skipped.append(s)
    # Verzeichnis-Metadaten zuletzt (tiefste zuerst), sonst ändern sich mtimes wieder
    for s, d in reversed(dirs_done):
        shutil.copystat(s, d, follow_symlinks=False)
    return skipped


# ------------------------------------------------------------------- Prüfen

Snapshot = dict[str, tuple]


def snapshot(root: str | os.PathLike, cancel: CancelFn = _never,
             with_mtime: bool = True) -> Snapshot:
    """Erfasst Struktur, Typen, Größen (und mtimes) eines Baums."""
    root = os.fspath(root)
    snap: Snapshot = {}
    stack = [""]
    while stack:
        if cancel():
            raise Cancelled()
        rel = stack.pop()
        base = os.path.join(root, rel) if rel else root
        with os.scandir(base) as it:
            for entry in it:
                r = os.path.join(rel, entry.name) if rel else entry.name
                st = entry.stat(follow_symlinks=False)
                m = st.st_mode
                mt = st.st_mtime_ns if with_mtime else 0
                if stat.S_ISDIR(m):
                    snap[r] = ("d",)
                    stack.append(r)
                elif stat.S_ISREG(m):
                    snap[r] = ("f", st.st_size, mt)
                elif stat.S_ISLNK(m):
                    snap[r] = ("l", os.readlink(entry.path))
                elif stat.S_ISFIFO(m):
                    snap[r] = ("p",)
                # Sockets/Geräte werden nicht kopiert und daher nicht erfasst
    return snap


PIPELINE_MIN = 8 * 1024 * 1024   # ab dieser Größe: Lesen und Rechnen überlappen


def _hash_file(path: str, progress: ProgressFn, cancel: CancelFn) -> bytes:
    """BLAKE2b einer Datei. Große Dateien: ein Hilfsthread liest schon den nächsten
    Block, während der aktuelle gerechnet wird (Lesen und hashlib geben das GIL frei)."""
    h = hashlib.blake2b(digest_size=32)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        try:
            os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_SEQUENTIAL)   # größeres Vorauslesen
        except (AttributeError, OSError):
            pass
        if os.fstat(fd).st_size < PIPELINE_MIN:
            while True:
                if cancel():
                    raise Cancelled()
                buf = os.read(fd, CHUNK)
                if not buf:
                    break
                h.update(buf)
                progress(len(buf))
            return h.digest()

        q: queue.Queue = queue.Queue(maxsize=2)
        stop = threading.Event()

        def reader() -> None:
            try:
                while not stop.is_set():
                    buf = os.read(fd, CHUNK)
                    q.put(buf)
                    if not buf:
                        return
            except BaseException as e:  # noqa: BLE001 – an den Rechen-Thread weiterreichen
                q.put(e)

        t = threading.Thread(target=reader, name="simplinky-read", daemon=True)
        t.start()
        try:
            while True:
                if cancel():
                    raise Cancelled()
                item = q.get()
                if isinstance(item, BaseException):
                    raise item
                if not item:
                    break
                h.update(item)
                progress(len(item))
        finally:
            stop.set()
            while t.is_alive():          # Leser ggf. aus q.put() befreien
                try:
                    q.get_nowait()
                except queue.Empty:
                    pass
                t.join(0.05)
        return h.digest()
    finally:
        os.close(fd)


def verify_tree(src: str | os.PathLike, dst: str | os.PathLike, deep: bool,
                progress: ProgressFn = _noop, cancel: CancelFn = _never,
                src_snap: Snapshot | None = None) -> list[str]:
    """Vergleicht zwei Bäume. Gibt eine Liste von Abweichungen zurück (leer = identisch)."""
    src, dst = os.fspath(src), os.fspath(dst)
    a = src_snap if src_snap is not None else snapshot(src, cancel)
    b = snapshot(dst, cancel)
    problems: list[str] = []
    for rel in sorted(set(a) | set(b)):
        ea, eb = a.get(rel), b.get(rel)
        if ea is None:
            problems.append(_("Zusätzlich im Ziel: {p}", p=rel))
            continue
        if eb is None:
            problems.append(_("Fehlt im Ziel: {p}", p=rel))
            continue
        if ea[0] != eb[0]:
            problems.append(_("Typ unterschiedlich: {p}", p=rel))
            continue
        if ea[0] == "f":
            if ea[1] != eb[1]:
                problems.append(_("Größe unterschiedlich: {p}", p=rel))
            elif ea[2] != eb[2]:
                problems.append(_("Zeitstempel unterschiedlich: {p}", p=rel))
        elif ea[0] == "l" and ea[1] != eb[1]:
            problems.append(_("Link-Ziel unterschiedlich: {p}", p=rel))
        if len(problems) > 50:
            problems.append(_("… weitere Abweichungen ausgelassen"))
            return problems
    if problems or not deep:
        return problems
    # Quelle und Kopie gleichzeitig prüfen: die Zeit richtet sich nach dem
    # langsameren Laufwerk statt nach der Summe beider.
    abort = threading.Event()

    def stop() -> bool:
        return abort.is_set() or cancel()

    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="simplinky-verify") as pool:
        for rel, e in a.items():
            if e[0] != "f":
                continue
            if cancel():
                raise Cancelled()
            pa, pb = os.path.join(src, rel), os.path.join(dst, rel)
            if e[1] < PIPELINE_MIN:      # kleine Dateien: Thread-Aufwand lohnt nicht
                ha = _hash_file(pa, progress, cancel)
                hb = _hash_file(pb, _noop, cancel)
            else:
                fa = pool.submit(_hash_file, pa, progress, stop)
                fb = pool.submit(_hash_file, pb, _noop, stop)
                try:
                    ha, hb = fa.result(), fb.result()
                except BaseException:
                    abort.set()          # die andere Seite nicht unnötig zu Ende lesen
                    raise
            if ha != hb:
                problems.append(_("Inhalt unterschiedlich: {p}", p=rel))
                if len(problems) > 50:
                    break
    return problems


# ------------------------------------------------------------------ Löschen

def safe_rmtree(path: str | os.PathLike, allowed_parents: list[str | os.PathLike]) -> None:
    """Löscht *path* nur, wenn er innerhalb eines erlaubten Elternordners liegt."""
    p = os.path.abspath(os.fspath(path))
    ok = False
    for parent in allowed_parents:
        par = os.path.abspath(os.fspath(parent))
        if p != par and os.path.commonpath([p, par]) == par:
            ok = True
            break
    if not ok:
        raise SimplinkyError(_("Sicherheitssperre: Löschen außerhalb erlaubter Bereiche verweigert ({p})", p=p))
    if os.path.islink(p):
        os.unlink(p)
    elif os.path.isdir(p):
        shutil.rmtree(p)
    elif os.path.lexists(p):
        os.unlink(p)


def prune_empty_parents(path: Path, stop: Path) -> None:
    """Entfernt leere Elternordner von *path* bis ausschließlich *stop*."""
    path, stop = Path(os.path.abspath(path)), Path(os.path.abspath(stop))
    cur = path.parent
    while cur != stop and stop in cur.parents:
        try:
            cur.rmdir()
        except OSError:
            break
        cur = cur.parent


def disk_free(path: str | os.PathLike) -> tuple[int, int]:
    """(frei für Benutzer, gesamt) in Bytes für das Dateisystem von *path*."""
    st = os.statvfs(os.fspath(path))
    return st.f_bavail * st.f_frsize, st.f_blocks * st.f_frsize


def human(n: float | int | None) -> str:
    if n is None:
        return "…"
    n = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB", "PB"):
        if abs(n) < 1000 or unit == "PB":
            if unit == "B":
                return f"{int(n)} B"
            return decimal(f"{n:.1f} {unit}")
        n /= 1000
    return f"{n:.1f} PB"
