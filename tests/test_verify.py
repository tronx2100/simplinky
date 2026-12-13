import hashlib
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


def test_hash_matches_hashlib(tmp_path):
    p = tmp_path / "f"
    data = os.urandom(BIG)
    p.write_bytes(data)
    seen = []
    assert fsutil._hash_file(str(p), seen.append, lambda: False) == hashlib.blake2b(data, digest_size=32).digest()
    assert sum(seen) == BIG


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
    _keep_mtime(target, before)       # Größe und Zeit gleich: nur Prüfsumme kann es finden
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
