"""Führt Verschiebe-/Zurückhol-Aufträge in einem eigenen Thread aus."""

from __future__ import annotations

import threading
import time
import traceback

from PySide6.QtCore import QObject, Signal, Slot

from .. import operations as O
from .. import state as S
from ..fsutil import Cancelled, SimplinkyError
from ..i18n import _


class _Reporter:
    def __init__(self, worker: "OpWorker"):
        self.w = worker
        self.done = 0
        self.last = 0.0

    def log(self, msg: str) -> None:
        self.w.logged.emit(msg)

    def phase(self, text: str, total: int) -> None:
        self.done = 0
        self.w.phased.emit(text, total)

    def advance(self, n: int) -> None:
        self.done += n
        now = time.monotonic()
        if now - self.last > 0.08:
            self.last = now
            self.w.progressed.emit(self.done)

    def cancelled(self) -> bool:
        return self.w.cancel_event.is_set()


class OpWorker(QObject):
    logged = Signal(str)
    phased = Signal(str, object)          # Text, Gesamtbytes (0 = unbestimmt)
    progressed = Signal(object)           # erledigte Bytes in dieser Phase
    taskStarted = Signal(int, int, str)   # Index, Anzahl, Beschreibung
    finished = Signal(int, list, bool)    # erfolgreich, Fehler, abgebrochen

    def __init__(self, tasks: list[tuple], registry: S.Registry, opts: O.Options):
        super().__init__()
        self.tasks = tasks
        self.registry = registry
        self.opts = opts
        self.cancel_event = threading.Event()

    def cancel(self) -> None:
        self.cancel_event.set()

    @Slot()
    def run(self) -> None:
        rep = _Reporter(self)
        ok, errors, cancelled = 0, [], False
        for i, task in enumerate(self.tasks):
            if self.cancel_event.is_set():
                cancelled = True
                break
            kind = task[0]
            try:
                if kind == "move":
                    src, target = task[1], task[2]
                    self.taskStarted.emit(i, len(self.tasks), _("Verschiebe {p}", p=src))
                    O.move_folder(src, target, self.registry, self.opts, rep)
                else:
                    entry_id = task[1]
                    entry = next((e for e in self.registry.entries if e.id == entry_id), None)
                    if entry is None:
                        raise SimplinkyError(_("Eintrag nicht mehr vorhanden."))
                    self.taskStarted.emit(i, len(self.tasks), _("Hole {p} zurück", p=entry.source))
                    O.restore_entry(entry, self.registry, self.opts, rep)
                ok += 1
            except Cancelled:
                cancelled = True
                self.logged.emit(_("⏹ Abgebrochen – nichts wurde verändert."))
                break
            except SimplinkyError as e:
                errors.append(str(e))
                self.logged.emit(f"✕ {e}")
            except Exception as e:  # noqa: BLE001 – alles melden, nichts verschlucken
                errors.append(f"{type(e).__name__}: {e}")
                self.logged.emit(_("✕ Unerwarteter Fehler: {err}\n{tb}", err=e, tb=traceback.format_exc()))
        self.finished.emit(ok, errors, cancelled)
