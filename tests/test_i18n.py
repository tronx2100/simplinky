"""Jeder übersetzbare Text braucht eine englische Fassung mit denselben Platzhaltern."""

import ast
import string
from pathlib import Path

import pytest

from simplinky import i18n

SRC = Path(__file__).resolve().parent.parent / "src" / "simplinky"


def _marked_strings():
    for py in SRC.rglob("*.py"):
        tree = ast.parse(py.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                    and node.func.id in ("_", "N_") and node.args
                    and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)):
                yield py.relative_to(SRC), node.lineno, node.args[0].value


def _fields(s: str) -> set[str]:
    return {f for _, f, _, _ in string.Formatter().parse(s) if f}


def test_all_marked_strings_have_english():
    missing = [f"{f}:{line}: {text!r}" for f, line, text in _marked_strings() if text not in i18n.EN]
    assert not missing, "Fehlende englische Übersetzungen:\n" + "\n".join(missing)


@pytest.mark.parametrize("de,en", [(k, v) for k, v in i18n.EN.items() if k != "ABOUT_HTML"])
def test_placeholders_match(de, en):
    assert _fields(de) == _fields(en)


def test_switch_language():
    try:
        i18n.set_language("en")
        assert i18n._("Kopiere {name}", name="x") == "Copying x"
        assert i18n.decimal("1.5 GB") == "1.5 GB"
        i18n.set_language("de")
        assert i18n._("Kopiere {name}", name="x") == "Kopiere x"
        assert i18n.decimal("1.5 GB") == "1,5 GB"
    finally:
        i18n.set_language("de")


def test_detect(monkeypatch):
    for var in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("LANG", "de_DE.UTF-8")
    assert i18n.detect() == "de"
    monkeypatch.setenv("LANG", "en_US.UTF-8")
    assert i18n.detect() == "en"
    monkeypatch.setenv("LANGUAGE", "fr_FR")
    assert i18n.detect() == "en"
