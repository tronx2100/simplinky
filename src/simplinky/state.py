"""Persistentes Register aller verschobenen Ordner (mit Journal-Status).

Das Register liegt unter ~/.local/share/simplinky/registry.json. Zusätzlich wird
in jedem Ziel ein Manifest (Simplinky/.simplinky.json) geschrieben, damit die
Zuordnung auch ohne das lokale Register nachvollziehbar bleibt.
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import stat
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import TARGET_DIRNAME

MANIFEST_NAME = ".simplinky.json"

# Status-Werte (Journal)
COPYING = "copying"
SWAPPING = "swapping"
LINKED = "linked"
R_COPYING = "restore-copying"
R_SWAPPING = "restore-swapping"
R_CLEANUP = "restore-cleanup"


def state_dir() -> Path:
    base = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
    p = Path(base) / "simplinky"
    p.mkdir(parents=True, exist_ok=True)
    return p


@dataclass
class Entry:
    source: str                 # ursprünglicher Pfad (jetzt Symlink)
    stored: str                 # tatsächlicher Ort im Ziel
    target_root: str            # gewählter Ziel-Ordner (z. B. Einhängepunkt)
    size: int = 0
    files: int = 0
    status: str = COPYING
    created: float = field(default_factory=time.time)
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])

    @property
    def simplinky_root(self) -> Path:
        return Path(self.target_root) / TARGET_DIRNAME


@contextlib.contextmanager
def _root_writable(d: Path):
    """Simplinky-Ordner kurz beschreibbar machen (er kann gegen Wegräumen gesperrt sein)."""
    try:
        mode = stat.S_IMODE(os.lstat(d).st_mode)
    except OSError:
        yield
        return
    locked = not mode & stat.S_IWUSR
    if locked:
        os.chmod(d, mode | stat.S_IWUSR)
    try:
        yield
    finally:
        if locked:
            with contextlib.suppress(OSError):
                os.chmod(d, mode)


def _atomic_write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    try:
        dfd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
    except OSError:
        pass


class Registry:
    def __init__(self, path: Path | None = None):
        self.path = path or (state_dir() / "registry.json")
        self.entries: list[Entry] = []
        self.load()

    def load(self) -> None:
        self.entries = []
        if not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            # beschädigtes Register nicht überschreiben, sondern sichern
            bak = self.path.with_name(f"registry.broken-{int(time.time())}.json")
            os.replace(self.path, bak)
            return
        known = set(Entry.__dataclass_fields__)
        for raw in data.get("entries", []):
            self.entries.append(Entry(**{k: v for k, v in raw.items() if k in known}))

    def save(self) -> None:
        _atomic_write_json(self.path, {"version": 1, "entries": [asdict(e) for e in self.entries]})
        self._write_manifests()

    def _write_manifests(self) -> None:
        by_root: dict[str, list[Entry]] = {}
        for e in self.entries:
            by_root.setdefault(e.target_root, []).append(e)
        for root, entries in by_root.items():
            sroot = Path(root) / TARGET_DIRNAME
            if not sroot.is_dir():
                continue
            try:
                with _root_writable(sroot):
                    _atomic_write_json(sroot / MANIFEST_NAME, {
                    "version": 1,
                        "hint": "Von Simplinky verwaltet. Ordner hier nicht manuell löschen – "
                                "zum Zurückholen Simplinky benutzen.",
                        "entries": [asdict(e) for e in entries],
                    })
            except OSError:
                pass

    # ------------------------------------------------------------ Zugriff
    def add(self, e: Entry) -> Entry:
        self.entries.append(e)
        self.save()
        return e

    def set_status(self, e: Entry, status: str) -> None:
        e.status = status
        self.save()

    def remove(self, e: Entry) -> None:
        self.entries = [x for x in self.entries if x.id != e.id]
        self.save()
        # leeres Manifest aufräumen
        sroot = e.simplinky_root
        if not any(x.target_root == e.target_root for x in self.entries):
            try:
                with _root_writable(sroot):
                    (sroot / MANIFEST_NAME).unlink(missing_ok=True)
            except OSError:
                pass

    def by_source(self, source: str) -> Entry | None:
        source = os.path.abspath(source)
        for e in self.entries:
            if os.path.abspath(e.source) == source:
                return e
        return None

    def import_manifest(self, target_root: str) -> list[Entry]:
        """Übernimmt Einträge aus einem Ziel-Manifest, die lokal fehlen (z. B. nach Neuinstallation)."""
        mf = Path(target_root) / TARGET_DIRNAME / MANIFEST_NAME
        added: list[Entry] = []
        try:
            data = json.loads(mf.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return added
        known = set(Entry.__dataclass_fields__)
        for raw in data.get("entries", []):
            e = Entry(**{k: v for k, v in raw.items() if k in known})
            if self.by_source(e.source) is None and os.path.islink(e.source) \
                    and os.readlink(e.source) == e.stored:
                self.entries.append(e)
                added.append(e)
        if added:
            self.save()
        return added


class InstanceLock:
    """Verhindert, dass zwei Simplinky-Instanzen gleichzeitig arbeiten."""

    def __init__(self):
        self.path = state_dir() / "lock"
        self.fd: int | None = None

    def acquire(self) -> bool:
        self.fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except OSError:
            os.close(self.fd)
            self.fd = None
            return False
