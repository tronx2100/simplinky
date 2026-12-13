"""Bekannte Ordner, die stark von einer schnellen NVMe profitieren."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Suggestion:
    rel: str
    title: str
    why: str
    default: bool = True     # im Empfehlungs-Dialog vorausgewählt


SUGGESTIONS: list[Suggestion] = [
    Suggestion(".lmstudio", "LM Studio", "KI-Modelle laden spürbar schneller"),
    Suggestion(".ollama", "Ollama", "KI-Modelle laden spürbar schneller"),
    Suggestion(".cache", "Cache", "Browser-Cache, pip, HuggingFace, Thumbnails …"),
    Suggestion(".mozilla", "Firefox", "Profile & Sitzungen"),
    Suggestion(".config/google-chrome", "Google Chrome", "Profile & Sitzungen"),
    Suggestion(".config/chromium", "Chromium", "Profile & Sitzungen"),
    Suggestion(".config/BraveSoftware", "Brave", "Profile & Sitzungen"),
    Suggestion(".config/vivaldi", "Vivaldi", "Profile & Sitzungen"),
    Suggestion(".config/microsoft-edge", "Microsoft Edge", "Profile & Sitzungen"),
    Suggestion(".local/share/comfyui", "ComfyUI", "Modelle & Ausgaben"),
    Suggestion(".npm", "npm", "Paket-Cache", default=False),
    Suggestion(".cargo", "Cargo", "Rust-Pakete & Build-Cache", default=False),
    Suggestion(".rustup", "Rustup", "Rust-Toolchains", default=False),
    Suggestion(".gradle", "Gradle", "Build-Cache", default=False),
    Suggestion(".m2", "Maven", "Paket-Cache", default=False),
    Suggestion("go/pkg", "Go", "Modul-Cache", default=False),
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
