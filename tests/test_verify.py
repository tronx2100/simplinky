import os
import shutil
import threading
import time

import pytest

from simplinky import fsutil
from simplinky.fsutil import Cancelled, copy_tree, verify_tree

BIG = fsutil.PIPELINE_MIN * 3 + 12345      # mehrere Blöcke, krumme Größe


@pytest.fixture
def pair(tmp_path):
    src = tmp_path / "src"
    (src / "sub").mkdir(parents=True)
    (src / "big.bin").write_bytes(os.urandom(BIG))
    (src / "sub" / "small.txt").write_bytes(os.urandom(5000))
    (src / "empty").write_bytes(b"")
    dst = tmp_path / "dst"
    copy_tree(src, dst)
    return src, dst


def _flip(path, offset):
    with open(path, "r+b") as f:
        f.seek(offset)
        b = f.read(1)
        f.seek(offset)
        f.write(bytes([b[0] ^ 0xFF]))
    st = os.stat(path)
    return st


def _keep_mtime(path, st):
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))


def test_same_content_detects_equal_and_different(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    data = os.urandom(BIG)
    a.write_bytes(data)
    b.write_bytes(data)
    seen = []
    assert fsutil._same_content(str(a), str(b), seen.append, lambda: False)
    assert sum(seen) == BIG
    b.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
    assert not fsutil._same_content(str(a), str(b), lambda n: None, lambda: False)
    b.write_bytes(data[:-1])                       # andere Länge
    assert not fsutil._same_content(str(a), str(b), lambda n: None, lambda: False)


def test_short_reads_do_not_cause_false_alarm(tmp_path, monkeypatch):
    """read() darf weniger liefern – gleiche Dateien müssen trotzdem gleich sein."""
    a, b = tmp_path / "a", tmp_path / "b"
    data = os.urandom(BIG)
    a.write_bytes(data)
    b.write_bytes(data)
    real_read = os.read
    calls = {"n": 0}

    def choppy_read(fd, n):
        calls["n"] += 1
        return real_read(fd, max(1, n // 3) if calls["n"] % 2 else n)   # mal kurz, mal voll

    monkeypatch.setattr(fsutil.os, "read", choppy_read)
    assert fsutil._same_content(str(a), str(b), lambda n: None, lambda: False)


def test_identical_trees_pass(pair):
    src, dst = pair
    done = []
    assert verify_tree(src, dst, True, done.append) == []
    assert sum(done) == BIG + 5000


@pytest.mark.parametrize("rel,offset", [("big.bin", BIG // 2), ("big.bin", BIG - 1), ("sub/small.txt", 10)])
def test_single_flipped_byte_is_found(pair, rel, offset):
    src, dst = pair
    target = dst / rel
    before = os.stat(target)
    _flip(target, offset)
    _keep_mtime(target, before)       # Größe und Zeit gleich: nur der Byte-Vergleich findet es
    assert verify_tree(src, dst, False) == []
    assert verify_tree(src, dst, True) == [f"Inhalt unterschiedlich: {rel}"]


def test_cancel_stops_threads(pair):
    src, dst = pair
    base = threading.active_count()
    calls = {"n": 0}

    def cancel():
        calls["n"] += 1
        return calls["n"] > 3

    with pytest.raises(Cancelled):
        verify_tree(src, dst, True, cancel=cancel)
    for _ in range(50):
        if threading.active_count() <= base:
            break
        time.sleep(0.05)
    assert threading.active_count() <= base


def test_error_on_one_side_aborts_cleanly(pair):
    src, dst = pair
    if os.geteuid() == 0:
        pytest.skip("root darf trotz chmod 000 lesen")
    base = threading.active_count()
    os.chmod(dst / "big.bin", 0)
    try:
        with pytest.raises(PermissionError):
            verify_tree(src, dst, True)
    finally:
        os.chmod(dst / "big.bin", 0o600)
    time.sleep(0.2)
    assert threading.active_count() <= base


def test_missing_file_found_without_hashing(pair):
    src, dst = pair
    shutil.rmtree(dst / "sub")
    problems = verify_tree(src, dst, True)
    assert any("small.txt" in p for p in problems)
