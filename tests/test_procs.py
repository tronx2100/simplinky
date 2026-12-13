import os
import subprocess
import sys
import time

import pytest

from simplinky import operations as O
from simplinky import procs
from simplinky import state as S
from simplinky.fsutil import SimplinkyError, snapshot

HOLD = """
import sys, time
f = open(sys.argv[1], sys.argv[2])
print("ready", flush=True)
time.sleep(60)
"""


@pytest.fixture
def spawn():
    started = []

    def _spawn(path, mode):
        p = subprocess.Popen([sys.executable, "-c", HOLD, str(path), mode],
                             stdout=subprocess.PIPE, text=True)
        assert p.stdout.readline().strip() == "ready"
        started.append(p)
        return p

    yield _spawn
    for p in started:
        if p.poll() is None:
            p.kill()
        p.wait()


def test_detects_writer_and_reader(tmp_path, spawn):
    w_dir, r_dir = tmp_path / "w", tmp_path / "r"
    w_dir.mkdir()
    r_dir.mkdir()
    (r_dir / "data").write_text("x")
    pw = spawn(w_dir / "db", "a")
    pr = spawn(r_dir / "data", "r")

    holders = {h.pid: h for h in procs.scan([str(w_dir), str(r_dir)])}
    assert holders[pw.pid].paths == {str(w_dir): procs.WRITE}
    assert holders[pr.pid].paths == {str(r_dir): procs.READ}
    assert holders[pw.pid].writes and not holders[pr.pid].writes
    assert procs.writers([str(r_dir)]) == []
    assert procs.writers([str(w_dir)]) != []
    assert procs.writers([str(w_dir)], ignore_pids={pw.pid}) == []


def test_terminate_only_hits_the_holder(tmp_path, spawn):
    pw = spawn(tmp_path / "db", "w")
    apps = procs.group(procs.scan([str(tmp_path)]))
    assert len(apps) == 1 and apps[0].writes and not apps[0].protected
    # Interpreter: nicht zum Elternprozess (pytest!) hochlaufen
    assert procs.root_pids(apps[0]) == [pw.pid]
    cmds = procs.terminate(apps[0])
    assert cmds and cmds[0][0] == sys.executable
    for _ in range(50):              # nicht einsammeln: Zombie muss als beendet gelten
        if not procs.alive(apps[0]):
            break
        time.sleep(0.1)
    assert not procs.alive(apps[0])
    pw.wait(timeout=5)
    assert os.getpid() and procs.scan([str(tmp_path)]) == []


def test_reader_survives_when_writer_is_closed(tmp_path, spawn):
    """Zwei Prozesse desselben Interpreters dürfen nicht zu einem Programm verschmelzen."""
    (tmp_path / "data").write_text("x")
    pw = spawn(tmp_path / "db", "a")
    pr = spawn(tmp_path / "data", "r")
    apps = procs.group(procs.scan([str(tmp_path)]))
    assert len(apps) == 2
    writer = next(a for a in apps if a.writes)
    assert writer.pids == [pw.pid]
    procs.terminate(writer)
    pw.wait(timeout=5)
    time.sleep(0.2)
    assert pr.poll() is None


def test_is_interpreter():
    for exe in ("/usr/bin/python3.13", "/x/bin/python3", "/usr/bin/node22", "/usr/bin/java", "/bin/bash"):
        assert procs.is_interpreter(exe), exe
    for exe in ("/usr/lib/firefox/firefox", "/opt/google/chrome/chrome", "/usr/bin/lm-studio"):
        assert not procs.is_interpreter(exe), exe


def test_protected_never_terminated():
    app = procs.App("/usr/bin/gnome-shell", "gnome-shell", pids=[1], protected=True)
    assert procs.terminate(app) == []
    assert procs._is_protected("gsd-color", "/usr/libexec/gsd-color")
    assert procs._is_protected("pipewire", "/usr/bin/pipewire")
    assert not procs._is_protected("firefox", "/usr/lib/firefox/firefox")


def test_move_aborts_if_writer_active(tmp_path, monkeypatch, spawn):
    home, target = tmp_path / "home", tmp_path / "fast"
    home.mkdir()
    target.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(O, "fstype_of", lambda p: "ext4")
    src = home / ".mozilla"
    src.mkdir()
    (src / "places.sqlite").write_text("x" * 1000)
    spawn(src / "places.sqlite", "r+")   # schreibt nicht, hält aber zum Schreiben offen
    before = snapshot(src)
    reg = S.Registry(tmp_path / "reg.json")
    with pytest.raises(SimplinkyError, match="schreibt"):
        O.move_folder(str(src), str(target), reg, O.Options(allow_same_device=True, reserve_bytes=0))
    assert src.is_dir() and not src.is_symlink()
    assert snapshot(src) == before
    assert reg.entries == []


def test_move_works_with_reader_only(tmp_path, monkeypatch, spawn):
    home, target = tmp_path / "home", tmp_path / "fast"
    home.mkdir()
    target.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(O, "fstype_of", lambda p: "ext4")
    src = home / ".lmstudio"
    src.mkdir()
    (src / "model.gguf").write_bytes(os.urandom(4096))
    spawn(src / "model.gguf", "rb")   # liest nur (wie ein geladenes Modell)
    reg = S.Registry(tmp_path / "reg.json")
    O.move_folder(str(src), str(target), reg, O.Options(allow_same_device=True, reserve_bytes=0))
    assert src.is_symlink()


def test_relaunch(tmp_path):
    marker = tmp_path / "started"
    errs = procs.relaunch([[sys.executable, "-c", f"open({str(marker)!r}, 'w').close()"]])
    assert errs == []
    for _ in range(50):
        if marker.exists():
            break
        time.sleep(0.1)
    assert marker.exists()
    assert procs.relaunch([["/nonexistent/binary"]])
