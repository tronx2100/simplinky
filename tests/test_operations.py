import os
from pathlib import Path

import pytest

from simplinky import operations as O
from simplinky import state as S
from simplinky.fsutil import Cancelled, SimplinkyError, snapshot


@pytest.fixture
def env(tmp_path, monkeypatch):
    home = tmp_path / "home"
    target = tmp_path / "fast"
    home.mkdir()
    target.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    monkeypatch.setattr(O, "fstype_of", lambda p: "ext4")
    src = home / ".lmstudio"
    (src / "models" / "a").mkdir(parents=True)
    (src / "models" / "a" / "model.gguf").write_bytes(os.urandom(3 * 1024 * 1024 + 7))
    (src / "config.json").write_text('{"x": 1}')
    (src / "empty").mkdir()
    os.symlink("config.json", src / "link-to-config")
    os.symlink("/nonexistent/dangling", src / "dangling")
    os.mkfifo(src / "fifo")
    reg = S.Registry(tmp_path / "registry.json")
    opts = O.Options(allow_same_device=True, reserve_bytes=0)
    return home, target, src, reg, opts


def test_move_and_restore_roundtrip(env):
    home, target, src, reg, opts = env
    before = snapshot(src)
    e = O.move_folder(str(src), str(target), reg, opts)

    assert src.is_symlink()
    assert os.readlink(src) == e.stored
    assert Path(e.stored) == target / "Simplinky" / str(src).lstrip("/")
    assert snapshot(e.stored) == before
    assert not Path(str(src) + O.BACKUP_SUFFIX).exists()
    assert (target / "Simplinky" / ".simplinky.json").exists()
    assert O.entry_health(e) is None
    assert reg.by_source(str(src)).status == S.LINKED

    O.restore_entry(e, reg, opts)
    assert src.is_dir() and not src.is_symlink()
    assert snapshot(src) == before
    assert not Path(e.stored).exists()
    assert reg.entries == []
    # leere Spiegelordner, Hinweisdatei und Simplinky-Ordner selbst aufgeräumt
    assert not (target / "Simplinky").exists()


def test_refuses_protected_and_nested(env):
    home, target, src, reg, opts = env
    with pytest.raises(SimplinkyError):
        O.move_folder(str(home), str(target), reg, opts)
    (home / ".ssh").mkdir()
    with pytest.raises(SimplinkyError):
        O.move_folder(str(home / ".ssh"), str(target), reg, opts)
    with pytest.raises(SimplinkyError):
        O.move_folder(str(src), str(src / "models"), reg, opts)


def test_refuses_twice(env):
    home, target, src, reg, opts = env
    O.move_folder(str(src), str(target), reg, opts)
    with pytest.raises(SimplinkyError, match="bereits verlinkt"):
        O.move_folder(str(src), str(target), reg, opts)


def test_not_enough_space(env, monkeypatch):
    home, target, src, reg, opts = env
    monkeypatch.setattr(O, "disk_free", lambda p: (1000, 10**12))
    before = snapshot(src)
    with pytest.raises(SimplinkyError, match="Zu wenig Platz"):
        O.move_folder(str(src), str(target), reg, opts)
    assert snapshot(src) == before and reg.entries == []


class CancelAfter(O.NullReporter):
    def __init__(self, n):
        self.n = n

    def advance(self, k):
        self.n -= 1

    def cancelled(self):
        return self.n <= 0


def test_cancel_during_copy_leaves_source_untouched(env):
    home, target, src, reg, opts = env
    before = snapshot(src)
    with pytest.raises(Cancelled):
        O.move_folder(str(src), str(target), reg, opts, CancelAfter(1))
    assert src.is_dir() and not src.is_symlink()
    assert snapshot(src) == before
    assert reg.entries == []
    assert not any(p.name != ".simplinky.json" for p in (target / "Simplinky").rglob("*") if p.is_file())


def test_source_changed_during_copy_aborts(env, monkeypatch):
    home, target, src, reg, opts = env
    real_copy = O.copy_tree

    def copy_and_touch(a, b, *args):
        r = real_copy(a, b, *args)
        (src / "config.json").write_text('{"x": 2, "changed": true}')
        return r

    monkeypatch.setattr(O, "copy_tree", copy_and_touch)
    with pytest.raises(SimplinkyError, match="verändert"):
        O.move_folder(str(src), str(target), reg, opts)
    assert src.is_dir() and not src.is_symlink() and reg.entries == []


def test_symlink_failure_rolls_back(env, monkeypatch):
    home, target, src, reg, opts = env
    before = snapshot(src)

    real_symlink = os.symlink

    def boom(target_, link, *a, **k):
        if str(link) == str(src):
            raise OSError("simulierter Fehler")
        return real_symlink(target_, link, *a, **k)

    monkeypatch.setattr(O.os, "symlink", boom)
    with pytest.raises(OSError):
        O.move_folder(str(src), str(target), reg, opts)
    monkeypatch.undo()
    assert src.is_dir() and not src.is_symlink()
    assert snapshot(src) == before
    assert not Path(str(src) + O.BACKUP_SUFFIX).exists()
    assert reg.entries == []


def _simulate_crash_after_backup(env):
    """Zustand wie nach Stromausfall: Original umbenannt, Link noch nicht gesetzt."""
    home, target, src, reg, opts = env
    e = O.move_folder(str(src), str(target), reg, opts)
    os.unlink(src)
    Path(e.stored).rename(Path(e.stored))  # Kopie bleibt
    # Backup aus Kopie rekonstruieren
    from simplinky.fsutil import copy_tree
    copy_tree(e.stored, str(src) + O.BACKUP_SUFFIX)
    reg.set_status(e, S.SWAPPING)
    return e


def test_recover_swapping_without_link_restores_original(env):
    home, target, src, reg, opts = env
    e = _simulate_crash_after_backup(env)
    notes = O.recover(reg)
    assert "Original wiederhergestellt" in notes[0]
    assert src.is_dir() and not src.is_symlink()
    assert not Path(e.stored).exists()
    assert reg.entries == []


def test_recover_swapping_with_link_completes(env):
    home, target, src, reg, opts = env
    e = O.move_folder(str(src), str(target), reg, opts)
    from simplinky.fsutil import copy_tree
    copy_tree(e.stored, str(src) + O.BACKUP_SUFFIX)
    reg.set_status(e, S.SWAPPING)
    O.recover(reg)
    assert reg.entries[0].status == S.LINKED
    assert not Path(str(src) + O.BACKUP_SUFFIX).exists()


def test_recover_copying_discards_partial(env):
    home, target, src, reg, opts = env
    dest = O.stored_path(str(src), str(target))
    dest.parent.mkdir(parents=True)
    Path(str(dest) + O.MOVE_SUFFIX).mkdir()
    reg.add(S.Entry(source=str(src), stored=str(dest), target_root=str(target), status=S.COPYING))
    O.recover(reg)
    assert reg.entries == []
    assert not Path(str(dest) + O.MOVE_SUFFIX).exists()
    assert src.is_dir()


def test_registry_survives_via_manifest(env, tmp_path):
    home, target, src, reg, opts = env
    O.move_folder(str(src), str(target), reg, opts)
    fresh = S.Registry(tmp_path / "other.json")
    added = fresh.import_manifest(str(target))
    assert len(added) == 1 and added[0].source == str(src)


def test_safe_rmtree_guard(tmp_path):
    from simplinky.fsutil import safe_rmtree
    d = tmp_path / "keep"
    d.mkdir()
    with pytest.raises(SimplinkyError):
        safe_rmtree(d, [tmp_path / "elsewhere"])
    assert d.exists()
