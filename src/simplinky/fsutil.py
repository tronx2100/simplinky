"""Dateisystem-Helfer: Größen ermitteln, Bäume kopieren und vergleichen.

Alles hier folgt niemals Symlinks und überschreitet keine Dateisystemgrenzen.
"""

from __future__ import annotations

import errno
import os
import queue
import shutil
import stat
import threading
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


PIPELINE_MIN = 8 * 1024 * 1024   # ab dieser Größe: beide Seiten in eigenen Lese-Threads


def _open_seq(path: str) -> int:
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_SEQUENTIAL)   # größeres Vorauslesen
    except (AttributeError, OSError):
        pass
    return fd


def _read_full(fd: int, n: int) -> bytes:
    """Liest genau n Bytes – weniger nur am Dateiende.

    read() darf laut POSIX kürzer liefern; ohne Auffüllen könnten die Blockgrenzen
    von Quelle und Kopie auseinanderlaufen und gleiche Dateien als verschieden gelten."""
    first = os.read(fd, n)
    if len(first) == n or not first:
        return first
    parts = [first]
    got = len(first)
    while got < n:
        b = os.read(fd, n - got)
        if not b:
            break
        parts.append(b)
        got += len(b)
    return b"".join(parts)


class _Reader:
    """Liest eine Datei in einem Hilfsthread voraus (os.read gibt das GIL frei)."""

    def __init__(self, fd: int):
        self.fd = fd
        self.q: queue.Queue = queue.Queue(maxsize=2)
        self.stop = threading.Event()
        self.t = threading.Thread(target=self._run, name="simplinky-read", daemon=True)
        self.t.start()

    def _run(self) -> None:
        try:
            while not self.stop.is_set():
                buf = _read_full(self.fd, CHUNK)
                self.q.put(buf)
                if not buf:
                    return
        except BaseException as e:  # noqa: BLE001 – an den Vergleich weiterreichen
            self.q.put(e)

    def get(self) -> bytes:
        item = self.q.get()
        if isinstance(item, BaseException):
            raise item
        return item

    def close(self) -> None:
        self.stop.set()
        while self.t.is_alive():         # Leser ggf. aus q.put() befreien
            try:
                self.q.get_nowait()
            except queue.Empty:
                pass
            self.t.join(0.05)


def _same_content(pa: str, pb: str, progress: ProgressFn, cancel: CancelFn) -> bool:
    """Vergleicht zwei Dateien Byte für Byte. Bricht bei der ersten Abweichung ab."""
    fa = _open_seq(pa)
    try:
        fb = _open_seq(pb)
        try:
            if os.fstat(fa).st_size != os.fstat(fb).st_size:
                return False
            if os.fstat(fa).st_size < PIPELINE_MIN:
                while True:
                    if cancel():
                        raise Cancelled()
                    a, b = _read_full(fa, CHUNK), _read_full(fb, CHUNK)
                    if a != b:
                        return False
                    if not a:
                        return True
                    progress(len(a))
            ra, rb = _Reader(fa), _Reader(fb)
            try:
                while True:
                    if cancel():
                        raise Cancelled()
                    a, b = ra.get(), rb.get()
                    if a != b:           # memcmp – läuft mit Speichertempo
                        return False
                    if not a:
                        return True
                    progress(len(a))
            finally:
                ra.close()
                rb.close()
        finally:
            os.close(fb)
    finally:
        os.close(fa)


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
    # Quelle und Kopie werden gleichzeitig gelesen und direkt verglichen –
    # so schnell wie das langsamere Laufwerk, ohne Rechenaufwand für Prüfsummen.
    for rel, e in a.items():
        if e[0] != "f":
            continue
        if cancel():
            raise Cancelled()
        if not _same_content(os.path.join(src, rel), os.path.join(dst, rel), progress, cancel):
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
