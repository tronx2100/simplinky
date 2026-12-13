import os
import shutil
import stat
import subprocess

import pytest

from simplinky import operations as O
from simplinky import protect
from simplinky import state as S

needs_user = pytest.mark.skipif(os.geteuid() == 0, reason="root umgeht Dateirechte")


@pytest.fixture
def env(tmp_path, monkeypatch):
    home, target = tmp_path / "home", tmp_path / "fast"
    home.mkdir()
    target.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(O, "fstype_of", lambda p: "ext4")
    for name in (".cache", ".lmstudio"):
        (home / name / "sub").mkdir(parents=True)
        (home / name / "sub" / "data").write_text(name)
    reg = S.Registry(tmp_path / "reg.json")
    opts = O.Options(allow_same_device=True, reserve_bytes=0)
    yield home, target, reg, opts
    for root, dirs, _ in os.walk(tmp_path):        # Aufräumen trotz Sperre
        for d in dirs:
            os.chmod(os.path.join(root, d), 0o755)


def writable(p) -> bool:
    return bool(os.lstat(p).st_mode & stat.S_IWUSR)


def test_scaffold_locked_but_moved_folders_writable(env):
    home, target, reg, opts = env
    e = O.move_folder(str(home / ".cache"), str(target), reg, opts)
    root = target / "Simplinky"
    assert protect.is_locked(str(target))
    for d in protect.scaffold_dirs(str(target), reg):
        assert not writable(d), d
    assert writable(e.stored)                       # Programme können weiter schreiben
    (home / ".cache" / "neu.txt").write_text("x")   # über den Link
    assert protect.note_path(str(target)) is not None
    assert (root / ".simplinky.json").exists()


@needs_user
def test_trash_and_move_are_blocked(env, tmp_path):
    home, target, reg, opts = env
    O.move_folder(str(home / ".cache"), str(target), reg, opts)
    trash = target / ".Trash-1000" / "files"
    trash.mkdir(parents=True)
    with pytest.raises(OSError):
        os.rename(target / "Simplinky", trash / "Simplinky")
    if shutil.which("gio"):
        subprocess.run(["gio", "trash", str(target / "Simplinky")], capture_output=True)
    assert (target / "Simplinky").is_dir()
    assert (home / ".cache" / "sub" / "data").read_text() == ".cache"


def test_second_move_restore_and_cleanup(env):
    home, target, reg, opts = env
    e1 = O.move_folder(str(home / ".cache"), str(target), reg, opts)
    e2 = O.move_folder(str(home / ".lmstudio"), str(target), reg, opts)   # trotz Sperre
    assert protect.is_locked(str(target))
    O.restore_entry(e1, reg, opts)
    assert protect.is_locked(str(target))                                   # e2 noch da
    assert (home / ".cache").is_dir() and not (home / ".cache").is_symlink()
    O.restore_entry(e2, reg, opts)
    assert not (target / "Simplinky").exists()                              # alles aufgeräumt
    assert (home / ".lmstudio" / "sub" / "data").read_text() == ".lmstudio"


def test_manifest_written_while_locked(env):
    home, target, reg, opts = env
    O.move_folder(str(home / ".cache"), str(target), reg, opts)
    assert protect.is_locked(str(target))
    before = (target / "Simplinky" / ".simplinky.json").stat().st_mtime_ns
    reg.save()                                       # außerhalb eines Vorgangs
    assert (target / "Simplinky" / ".simplinky.json").stat().st_mtime_ns >= before
    assert protect.is_locked(str(target))            # Sperre wiederhergestellt


def test_check_target_accepts_locked_root(env):
    home, target, reg, opts = env
    O.move_folder(str(home / ".cache"), str(target), reg, opts)
    assert O.check_target(str(target)) is None


def test_recover_works_with_locked_tree(env):
    home, target, reg, opts = env
    e = O.move_folder(str(home / ".cache"), str(target), reg, opts)
    reg.set_status(e, S.R_CLEANUP)                   # wie Absturz nach dem Zurückholen
    os.unlink(home / ".cache")
    shutil.copytree(e.stored, home / ".cache")
    O.recover(reg)
    assert reg.entries == []
    assert not (target / "Simplinky").exists()


def test_failed_move_relocks(env, monkeypatch):
    home, target, reg, opts = env
    O.move_folder(str(home / ".cache"), str(target), reg, opts)
    monkeypatch.setattr(O, "disk_free", lambda p: (0, 10**12))
    with pytest.raises(Exception):
        O.move_folder(str(home / ".lmstudio"), str(target), reg, opts)
    assert protect.is_locked(str(target))
