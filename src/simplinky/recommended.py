"""Bekannte Ordner, die stark von einer schnellen NVMe profitieren."""

from __future__ import annotations

import os
from dataclasses import dataclass


def N_(s: str) -> str:
    """Markiert Text zur Übersetzung (übersetzt wird bei der Anzeige)."""
    return s


@dataclass(frozen=True)
class Suggestion:
    rel: str
    title: str
    why: str
    default: bool = True     # im Empfehlungs-Dialog vorausgewählt


SUGGESTIONS: list[Suggestion] = [
    Suggestion(".lmstudio", "LM Studio", N_("KI-Modelle laden spürbar schneller")),
    Suggestion(".ollama", "Ollama", N_("KI-Modelle laden spürbar schneller")),
    Suggestion(".cache", N_("Cache"), N_("Browser-Cache, pip, HuggingFace, Thumbnails …")),
    Suggestion(".mozilla", "Firefox", N_("Profile & Sitzungen")),
    Suggestion(".config/google-chrome", "Google Chrome", N_("Profile & Sitzungen")),
    Suggestion(".config/chromium", "Chromium", N_("Profile & Sitzungen")),
    Suggestion(".config/BraveSoftware", "Brave", N_("Profile & Sitzungen")),
    Suggestion(".config/vivaldi", "Vivaldi", N_("Profile & Sitzungen")),
    Suggestion(".config/microsoft-edge", "Microsoft Edge", N_("Profile & Sitzungen")),
    Suggestion(".local/share/comfyui", "ComfyUI", N_("Modelle & Ausgaben")),
    Suggestion(".npm", "npm", N_("Paket-Cache"), default=False),
    Suggestion(".cargo", "Cargo", N_("Rust-Pakete & Build-Cache"), default=False),
    Suggestion(".rustup", "Rustup", N_("Rust-Toolchains"), default=False),
    Suggestion(".gradle", "Gradle", N_("Build-Cache"), default=False),
    Suggestion(".m2", "Maven", N_("Paket-Cache"), default=False),
    Suggestion("go/pkg", "Go", N_("Modul-Cache"), default=False),
]


def available(home: str | None = None, skip=lambda p: False) -> list[tuple[Suggestion, str]]:
    """Existierende, noch nicht verlinkte Vorschläge (ohne verschachtelte Doppelungen)."""
    home = home or os.path.expanduser("~")
    found: list[tuple[Suggestion, str]] = []
    for s in SUGGESTIONS:
        p = os.path.join(home, s.rel)
        if os.path.isdir(p) and not os.path.islink(p) and not skip(p):
            found.append((s, p))
    return found
