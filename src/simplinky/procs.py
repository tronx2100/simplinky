"""Findet Programme, die in bestimmten Ordnern arbeiten – und beendet sie auf Wunsch sauber.

Unterschieden wird zwischen
  * Schreibern: offene Dateien mit Schreibzugriff oder beschreibbare geteilte
    Speicherabbilder. Diese müssen vor dem Verschieben geschlossen werden,
    sonst könnten Schreibvorgänge verloren gehen.
  * Lesern: Arbeitsverzeichnis, nur-lesend geöffnete oder gemappte Dateien
    (z. B. Schriftart-Caches, per mmap geladene KI-Modelle). Unkritisch.
"""

from __future__ import annotations

import configparser
import os
import re
import signal
import subprocess
from dataclasses import dataclass, field

# Niemals anbieten, diese zu beenden (Desktop-Sitzung, Systemdienste)
PROTECTED = {
    "systemd", "init", "dbus-daemon", "dbus-broker", "dbus-broker-launch", "Xorg", "Xwayland",
    "gnome-shell", "gnome-session-binary", "gnome-session", "mutter", "plasmashell", "kwin_x11",
    "kwin_wayland", "ksmserver", "kded5", "kded6", "kglobalaccel", "xfwm4", "xfce4-session",
    "xfce4-panel", "cinnamon", "muffin", "budgie-wm", "sway", "Hyprland", "labwc", "wayfire",
    "pipewire", "pipewire-pulse", "wireplumber", "pulseaudio", "at-spi-bus-launcher",
    "at-spi2-registryd", "gnome-keyring-daemon", "kwalletd5", "kwalletd6", "ibus-daemon", "ibus-x11",
    "fcitx5", "xdg-desktop-portal", "xdg-document-portal", "xdg-permission-store",
    "tracker-miner-fs-3", "tracker-extract-3", "localsearch-3", "baloo_file", "baloorunner",
    "gvfsd", "gvfsd-fuse", "gvfsd-metadata", "evolution-source-registry", "goa-daemon",
    "simplinky",
}
PROTECTED_PREFIX = ("gsd-", "gvfs", "xdg-desktop-portal", "kwin", "tracker", "evolution-")
# Bei Interpretern nicht zum Elternprozess hochlaufen (der ist meist ein anderes Programm)
INTERPRETERS = {"python", "python3", "node", "java", "perl", "ruby", "bash", "sh", "zsh", "fish",
                "dash", "electron"}

READ, WRITE = "read", "write"


def is_interpreter(exe: str) -> bool:
    """python3.13, node22, java … – Versionsnummern am Ende werden ignoriert."""
    base = re.sub(r"[\d.\-]+$", "", os.path.basename(exe))
    return base in INTERPRETERS


@dataclass
class Holder:
    pid: int
    name: str
    exe: str
    paths: dict[str, str] = field(default_factory=dict)   # Ordner -> READ/WRITE

    @property
    def writes(self) -> bool:
        return WRITE in self.paths.values()


@dataclass
class App:
    """Ein Programm (ggf. mehrere Prozesse, z. B. Browser-Tabs)."""
    key: str
    name: str
    pids: list[int] = field(default_factory=list)
    paths: dict[str, str] = field(default_factory=dict)
    protected: bool = False

    @property
    def writes(self) -> bool:
        return WRITE in self.paths.values()


# ------------------------------------------------------------------ /proc lesen

def _read(path: str) -> str | None:
    try:
        with open(path) as f:
            return f.read()
    except OSError:
        return None


def _exe(pid: int) -> str:
    try:
        return os.readlink(f"/proc/{pid}/exe").removesuffix(" (deleted)")
    except OSError:
        return ""


def _comm(pid: int) -> str:
    return (_read(f"/proc/{pid}/comm") or "?").strip()


def _ppid(pid: int) -> int:
    stat = _read(f"/proc/{pid}/stat") or ""
    try:
        return int(stat.rsplit(")", 1)[1].split()[1])
    except (IndexError, ValueError):
        return 0


def _uid(pid: int) -> int:
    try:
        return os.stat(f"/proc/{pid}").st_uid
    except OSError:
        return -1


def _inside(p: str, roots: list[str]) -> str | None:
    for r in roots:
        if p == r or p.startswith(r + "/"):
            return r
    return None


def _ancestors(pid: int) -> set[int]:
    seen: set[int] = set()
    while pid > 1 and pid not in seen:
        seen.add(pid)
        pid = _ppid(pid)
    return seen


def _fd_writes(pid: int, fd: str) -> bool:
    info = _read(f"/proc/{pid}/fdinfo/{fd}") or ""
    for line in info.splitlines():
        if line.startswith("flags:"):
            try:
                return int(line.split()[1], 8) & 0o3 in (1, 2)
            except (IndexError, ValueError):
                return True
    return True   # unbekannt -> vorsichtshalber als Schreiber werten


def scan(paths: list[str], ignore_pids: set[int] | None = None) -> list[Holder]:
    """Alle Prozesse, die in *paths* arbeiten (nur eigene Prozesse sind sichtbar)."""
    originals = list(paths)
    roots = [os.path.realpath(p) for p in paths]
    skip = _ancestors(os.getpid()) | (ignore_pids or set())
    result: list[Holder] = []
    try:
        pids = [int(x) for x in os.listdir("/proc") if x.isdigit()]
    except OSError:
        return result
    for pid in pids:
        if pid in skip:
            continue
        base = f"/proc/{pid}"
        found: dict[str, str] = {}

        def hit(root: str | None, mode: str) -> None:
            if root:
                orig = originals[roots.index(root)]
                if found.get(orig) != WRITE:
                    found[orig] = mode

        try:
            hit(_inside(os.readlink(f"{base}/cwd"), roots), READ)
        except OSError:
            pass
        try:
            fds = os.listdir(f"{base}/fd")
        except OSError:
            fds = []
        for fd in fds:
            try:
                target = os.readlink(f"{base}/fd/{fd}")
            except OSError:
                continue
            r = _inside(target.removesuffix(" (deleted)"), roots)
            if r:
                hit(r, WRITE if _fd_writes(pid, fd) else READ)
        maps = _read(f"{base}/maps") or ""
        for line in maps.splitlines():
            idx = line.find(" /")
            if idx < 0:
                continue
            r = _inside(line[idx + 1:].removesuffix(" (deleted)"), roots)
            if r:
                perms = line.split(None, 2)[1] if len(line.split(None, 2)) > 1 else ""
                hit(r, WRITE if perms.startswith("rw") and perms.endswith("s") else READ)
        if found:
            result.append(Holder(pid, _comm(pid), _exe(pid), found))
    return result


def writers(paths: list[str], ignore_pids: set[int] | None = None) -> list[str]:
    """Namen der Programme, die gerade in *paths* schreiben."""
    return sorted({h.name for h in scan(paths, ignore_pids) if h.writes})


# ------------------------------------------------------------------ gruppieren

def _is_protected(name: str, exe: str) -> bool:
    base = os.path.basename(exe) if exe else name
    for n in (name, base):
        if n in PROTECTED or n.startswith(PROTECTED_PREFIX):
            return True
    return False


def _pretty(exe: str, name: str) -> str:
    base = os.path.basename(exe) or name
    nice = {"firefox": "Firefox", "firefox-esr": "Firefox", "chrome": "Google Chrome",
            "chromium": "Chromium", "brave": "Brave", "vivaldi-bin": "Vivaldi", "msedge": "Microsoft Edge",
            "lm-studio": "LM Studio", "ollama": "Ollama", "thunderbird": "Thunderbird", "code": "VS Code",
            "steam": "Steam", "discord": "Discord", "Discord": "Discord", "spotify": "Spotify"}
    return nice.get(base, base)


def group(holders: list[Holder]) -> list[App]:
    """Fasst Prozesse desselben Programms zusammen (z. B. alle Firefox-Tabs)."""
    apps: dict[str, App] = {}
    for h in holders:
        key = h.exe or h.name
        if is_interpreter(key):
            key = f"{key}#{h.pid}"   # Interpreter nicht zusammenwerfen
        app = apps.get(key)
        if app is None:
            app = apps[key] = App(key, _pretty(h.exe, h.name), protected=_is_protected(h.name, h.exe))
        app.pids.append(h.pid)
        for p, mode in h.paths.items():
            if app.paths.get(p) != WRITE:
                app.paths[p] = mode
    return sorted(apps.values(), key=lambda a: (not a.writes, a.protected, a.name.lower()))


# ------------------------------------------------------------------ beenden / neu starten

def root_pids(app: App) -> list[int]:
    """Die obersten Prozesse des Programms (Signal an den Hauptprozess, nicht an jeden Tab)."""
    exe = app.key.split("#")[0]
    interp = is_interpreter(exe)
    protected_chain = _ancestors(os.getpid())
    roots: set[int] = set()
    for pid in app.pids:
        top = pid
        if not interp:
            parent = _ppid(top)
            while parent > 1 and _exe(parent) == exe and parent not in protected_chain:
                top = parent
                parent = _ppid(top)
        if top not in protected_chain:
            roots.add(top)
    return sorted(roots)


def restart_command(pid: int) -> list[str] | None:
    """Befehl, um das Programm später wieder zu starten (Flatpak wird berücksichtigt)."""
    info = _read(f"/proc/{pid}/root/.flatpak-info")
    if info:
        cp = configparser.ConfigParser()
        try:
            cp.read_string(info)
            app_id = cp.get("Application", "name")
            return ["flatpak", "run", app_id]
        except (configparser.Error, KeyError):
            return None
    raw = _read(f"/proc/{pid}/cmdline")
    if not raw:
        return None
    argv = [a for a in raw.split("\0") if a]
    return argv or None


def terminate(app: App, force: bool = False) -> list[list[str]]:
    """Sendet SIGTERM (bzw. SIGKILL) an die Hauptprozesse. Gibt Neustart-Befehle zurück."""
    if app.protected:
        return []
    cmds: list[list[str]] = []
    me = os.getuid()
    for pid in root_pids(app):
        if pid <= 1 or _uid(pid) != me:
            continue
        cmd = restart_command(pid)
        if cmd and cmd not in cmds:
            cmds.append(cmd)
        try:
            os.kill(pid, signal.SIGKILL if force else signal.SIGTERM)
        except ProcessLookupError:
            pass
        except PermissionError:
            continue
    if force:
        for pid in app.pids:
            try:
                os.kill(pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
    return cmds


def _running(pid: int) -> bool:
    """Läuft der Prozess noch? Zombies (beendet, nur noch nicht eingesammelt) zählen nicht."""
    stat = _read(f"/proc/{pid}/stat")
    if not stat:
        return False
    try:
        state = stat.rsplit(")", 1)[1].split()[0]
    except IndexError:
        return False
    return state not in ("Z", "X", "x")


def alive(app: App) -> bool:
    return any(_running(pid) and _uid(pid) == os.getuid() for pid in app.pids)


def relaunch(cmds: list[list[str]]) -> list[str]:
    """Startet Programme losgelöst neu. Gibt Fehlermeldungen zurück."""
    errors = []
    for cmd in cmds:
        try:
            subprocess.Popen(cmd, start_new_session=True, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
        except OSError as e:
            errors.append(f"{cmd[0]}: {e}")
    return errors


def processes_using(paths: list[str]) -> dict[str, set[str]]:
    """Kompatibilität: Pfad -> Programmnamen (lesend oder schreibend)."""
    out: dict[str, set[str]] = {}
    for h in scan(paths):
        for p in h.paths:
            out.setdefault(p, set()).add(f"{h.name} ({h.pid})")
    return out
