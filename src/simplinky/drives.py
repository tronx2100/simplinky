"""Laufwerke erkennen – inkl. NVMe-PCIe-Anbindung (Gen/Lanes) aus /sys."""

from __future__ import annotations

import json
import os
import re
import subprocess
from dataclasses import dataclass

from .fsutil import disk_free
from .i18n import _

# Dateisysteme, die Symlinks, Rechte und ns-Zeitstempel sauber können
SUPPORTED_FS = {"ext2", "ext3", "ext4", "btrfs", "xfs", "f2fs", "zfs", "bcachefs", "jfs", "reiserfs", "nilfs2"}
HIDDEN_MOUNTS = ("/boot", "/efi", "/snap", "/var/snap", "/run", "/proc", "/sys", "/dev")

_GEN = {2.5: 1, 5.0: 2, 8.0: 3, 16.0: 4, 32.0: 5, 64.0: 6}
_LANE_GBPS = {1: 0.25, 2: 0.5, 3: 0.985, 4: 1.969, 5: 3.938, 6: 7.563}


@dataclass
class Drive:
    mountpoint: str
    device: str
    fstype: str
    model: str
    transport: str            # nvme, sata, usb, loop …
    label: str
    rotational: bool
    total: int
    free: int
    disk: str = ""            # physisches Laufwerk (z. B. /dev/nvme0n1)
    pcie_gen: int | None = None
    pcie_width: int | None = None
    pcie_max_gen: int | None = None
    pcie_max_width: int | None = None

    @property
    def supported(self) -> bool:
        return self.fstype in SUPPORTED_FS

    @property
    def throttled(self) -> bool:
        if self.pcie_gen is None or self.pcie_max_gen is None:
            return False
        return (self.pcie_gen, self.pcie_width or 0) < (self.pcie_max_gen, self.pcie_max_width or 0)

    @property
    def est_gbps(self) -> float | None:
        """Theoretische Bandbreite der Anbindung in GB/s."""
        if self.transport == "nvme" and self.pcie_gen and self.pcie_width:
            return _LANE_GBPS.get(self.pcie_gen, 0) * self.pcie_width
        if self.transport == "sata":
            return 0.55 if not self.rotational else 0.2
        if self.transport == "usb":
            return 0.4
        return None

    @property
    def link_text(self) -> str:
        if self.transport == "nvme" and self.pcie_gen:
            t = f"PCIe {self.pcie_gen}.0 ×{self.pcie_width}"
            if self.throttled:
                t += "  (" + _("kann {gen}.0 ×{width}", gen=self.pcie_max_gen, width=self.pcie_max_width) + ")"
            return t
        if self.transport == "sata":
            return "SATA HDD" if self.rotational else "SATA SSD"
        return (self.transport or _("lokal")).upper()

    @property
    def title(self) -> str:
        return self.model or self.label or os.path.basename(self.device) or self.mountpoint


def _read(path: str) -> str | None:
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return None


def _gen(speed: str | None) -> int | None:
    if not speed:
        return None
    m = re.match(r"([\d.]+)\s*GT/s", speed)
    return _GEN.get(float(m.group(1))) if m else None


def _nvme_link(disk: str) -> tuple:
    m = re.search(r"nvme(\d+)n\d+", disk)
    if not m:
        return (None,) * 4
    base = f"/sys/class/nvme/nvme{m.group(1)}/device"
    w = _read(f"{base}/current_link_width")
    mw = _read(f"{base}/max_link_width")
    return (_gen(_read(f"{base}/current_link_speed")), int(w) if w and w.isdigit() else None,
            _gen(_read(f"{base}/max_link_speed")), int(mw) if mw and mw.isdigit() else None)


def list_drives() -> list[Drive]:
    try:
        out = subprocess.run(
            ["lsblk", "-J", "-p", "-o", "NAME,TYPE,TRAN,MODEL,ROTA,MOUNTPOINTS,FSTYPE,LABEL"],
            capture_output=True, text=True, timeout=10, check=True).stdout
        tree = json.loads(out).get("blockdevices", [])
    except (OSError, subprocess.SubprocessError, ValueError):
        tree = []

    drives: list[Drive] = []
    seen: set[str] = set()

    def walk(node: dict, disk: dict) -> None:
        if node.get("type") in ("disk", "loop"):
            disk = node
        for mp in node.get("mountpoints") or []:
            if not mp or mp in seen or mp.startswith("[") or any(
                    mp == h or mp.startswith(h + "/") for h in HIDDEN_MOUNTS):
                continue
            if not os.path.isdir(mp):
                continue
            seen.add(mp)
            try:
                free, total = disk_free(mp)
            except OSError:
                continue
            tran = disk.get("tran") or ("loop" if disk.get("type") == "loop" else "")
            if not tran and "nvme" in (disk.get("name") or ""):
                tran = "nvme"
            g, w, mg, mw = _nvme_link(disk.get("name") or "") if tran == "nvme" else (None,) * 4
            drives.append(Drive(
                mountpoint=mp, device=node.get("name") or "", fstype=node.get("fstype") or "",
                model=(disk.get("model") or "").strip(), transport=tran,
                label=node.get("label") or "", rotational=bool(disk.get("rota")),
                total=total, free=free, disk=disk.get("name") or "", pcie_gen=g, pcie_width=w, pcie_max_gen=mg, pcie_max_width=mw))
        for child in node.get("children") or []:
            walk(child, disk)

    for top in tree:
        walk(top, top)
    drives.sort(key=lambda d: (d.mountpoint != "/", d.mountpoint))
    return drives


def mount_point_of(path: str) -> str:
    p = os.path.realpath(path)
    while not os.path.ismount(p):
        parent = os.path.dirname(p)
        if parent == p:
            break
        p = parent
    return p


def drive_for_path(path: str, drives: list[Drive]) -> Drive | None:
    mp = mount_point_of(path)
    for d in drives:
        if d.mountpoint == mp:
            return d
    return None


def fstype_of(path: str) -> str:
    """Dateisystemtyp über /proc/self/mounts (längster passender Einhängepunkt)."""
    mp = mount_point_of(path)
    fstype = ""
    try:
        with open("/proc/self/mounts") as f:
            for line in f:
                parts = line.split()
                if len(parts) >= 3 and parts[1].replace("\\040", " ") == mp:
                    fstype = parts[2]
    except OSError:
        pass
    return fstype
