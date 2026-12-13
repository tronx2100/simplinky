# Simplinky

🇩🇪 [Deutsche Version](README.de.md)

**Move folders onto your fast drive – safely linked, restorable any time.**

Many B550 motherboards wire only the CPU M.2 slot (M1) with PCIe 4.0. The chipset slot (M2)
runs at PCIe 3.0 (~3500 MB/s). If your system lives on the slower NVMe, folders like
`~/.lmstudio` (AI models), `~/.cache` or browser profiles benefit hugely from moving to the
fast one. Simplinky does that with one click and leaves a symlink at the original location,
so your applications never notice the difference. They just load faster.

![Simplinky – dark theme](docs/screenshot-en.png)

## How it works

1. **Left (source):** tick folders, or use **★ Recommended**.
2. **Right (destination):** pick a drive. Simplinky shows the PCIe link of every NVMe,
   marks the fastest drive and warns about throttled connections.
3. **Move →**. Folders are stored under `<destination>/Simplinky/<original path>`.
4. **← Restore** brings them back to where they came from, at any time.

Space bars for source and destination show in advance (striped) how much will be
used or freed. The language follows your system (English/German) and can be changed under
**Appearance → Language**, next to light/dark mode and four accent colours.

## Safety first

* **Copy** first, then **compare** (structure, sizes, timestamps, and optionally a byte-by-byte
  comparison of every file), then **rename** the original to `*.simplinky-alt`, then **create the link**
  and verify it. **Only then** is the original deleted.
* **Program helper:** before copying, Simplinky checks which programs are using the folders
  and tells *writers* (e.g. a browser with open databases) apart from harmless *readers*
  (font caches, a model loaded via mmap, a terminal sitting in the folder). Writers can be
  closed cleanly with one click (browsers save their session) and restarted automatically
  afterwards. Desktop and system services are never closed.
* Right before the switch, Simplinky checks once more whether anything is still writing, and
  if the source changed while copying it aborts. In both cases the original stays untouched.
* Every step is journaled (`~/.local/share/simplinky/registry.json`). After a crash or power
  loss, Simplinky resolves everything safely on the next start.
* Each destination also holds `Simplinky/.simplinky.json`, so the mapping survives a
  reinstall of your system.
* Blocked: system folders, your home folder itself, `.ssh`/`.gnupg`, mount points, files
  owned by other users, destinations on the same physical drive and file systems without
  proper symlink support (FAT/exFAT/NTFS).
* **Trash protection:** the scaffold folders (`Simplinky/`, `Simplinky/home/`, …) are made
  read-only, so the folder cannot be moved to the trash or elsewhere by accident. The moved
  folders themselves stay writable for your programs. A note `IMPORTANT – DO NOT DELETE.txt`
  explains what the folder is. Permanent deletion (`rm -rf`, Shift+Del) cannot be prevented
  this way – keep backups.
* A reserve (2 GB + 1 %) always stays free.

## Where the way back is stored

* `~/.local/share/simplinky/registry.json`: original path, new location, size and journal state
* `<destination>/Simplinky/.simplinky.json`: a copy of that on the destination drive
* The folder layout itself: `<destination>/Simplinky/home/user/.lmstudio` mirrors the original
  path, and the symlink at the original location points there.

## Development

```bash
./start.sh                 # run (creates the .venv on first start)
uv run pytest              # tests
./build.sh                 # tests → single-file PyInstaller binary → .deb in dist/
```

## Releasing

1. Bump `version` in `pyproject.toml` (e.g. `0.1.1`) and commit.
2. `git tag v0.1.1 && git push origin v0.1.1`

GitHub Actions then runs the tests, builds the single-file binary and the `.deb` on
Ubuntu 22.04 (glibc 2.35, so it runs on Ubuntu 22.04+, Debian 12+ and newer) and publishes
both with `SHA256SUMS` as a release.

## Install

Download the `.deb` from the [releases page](https://github.com/tronx2100/simplinky/releases) and run:

```bash
sudo apt install ./simplinky_*_amd64.deb
```

## License

[PolyForm Noncommercial 1.0.0](LICENSE): free for personal and any other non-commercial
use. For commercial use, please ask first.
