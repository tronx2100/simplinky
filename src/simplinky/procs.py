"""Findet laufende Programme, die Dateien in bestimmten Ordnern geöffnet haben."""

from __future__ import annotations

import os


def _inside(p: str, roots: list[str]) -> str | None:
    for r in roots:
        if p == r or p.startswith(r + "/"):
            return r
    return None


def processes_using(paths: list[str]) -> dict[str, set[str]]:
    """Ordnet jedem Pfad die Namen der Prozesse zu, die darin arbeiten.

    Geprüft werden Arbeitsverzeichnis, offene Dateien und gemappte Dateien
    (z. B. per mmap geladene KI-Modelle).
    """
    roots = [os.path.realpath(p) for p in paths]
    result: dict[str, set[str]] = {}
    me = os.getpid()
    try:
        pids = [int(x) for x in os.listdir("/proc") if x.isdigit()]
    except OSError:
        return result
    for pid in pids:
        if pid == me:
            continue
        base = f"/proc/{pid}"
        hits: set[str] = set()
        try:
            cwd = os.readlink(f"{base}/cwd")
            r = _inside(cwd, roots)
            if r:
                hits.add(r)
        except OSError:
            pass
        try:
            for fd in os.listdir(f"{base}/fd"):
                try:
                    r = _inside(os.readlink(f"{base}/fd/{fd}"), roots)
                    if r:
                        hits.add(r)
                except OSError:
                    pass
        except OSError:
            pass
        try:
            with open(f"{base}/maps") as f:
                for line in f:
                    idx = line.find("/")
                    if idx > 0:
                        r = _inside(line[idx:].rstrip("\n").removesuffix(" (deleted)"), roots)
                        if r:
                            hits.add(r)
        except OSError:
            pass
        if not hits:
            continue
        try:
            with open(f"{base}/comm") as f:
                name = f.read().strip()
        except OSError:
            name = "?"
        for r in hits:
            orig = paths[roots.index(r)]
            result.setdefault(orig, set()).add(f"{name} ({pid})")
    return result
