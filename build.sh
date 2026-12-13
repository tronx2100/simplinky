#!/usr/bin/env bash
# Baut Simplinky: uv-venv → Tests → PyInstaller-Einzeldatei → .deb
set -euo pipefail
cd "$(dirname "$0")"

VERSION=$(grep -m1 '^version' pyproject.toml | cut -d'"' -f2)
ARCH=$(dpkg --print-architecture)
PKG="simplinky_${VERSION}_${ARCH}"

echo "==> uv-Umgebung (.venv)"
uv sync --frozen 2>/dev/null || uv sync

echo "==> Tests"
uv run pytest -q

echo "==> PyInstaller (eine eigenständige Datei)"
rm -rf build/pyinstaller dist/simplinky
uv run pyinstaller --noconfirm --clean --onefile --windowed \
    --name simplinky \
    --paths src \
    --workpath build/pyinstaller --specpath build/pyinstaller --distpath dist \
    --exclude-module tkinter \
    --exclude-module PySide6.QtQml --exclude-module PySide6.QtQuick \
    --exclude-module PySide6.QtNetwork --exclude-module PySide6.QtOpenGL \
    --exclude-module PySide6.QtPdf --exclude-module PySide6.QtSql \
    --exclude-module PySide6.QtTest --exclude-module PySide6.QtDBus \
    packaging/entry.py

echo "==> .deb bauen"
ROOT="build/deb/${PKG}"
rm -rf "build/deb"
install -Dm755 dist/simplinky                "${ROOT}/usr/bin/simplinky"
install -Dm644 assets/simplinky.desktop      "${ROOT}/usr/share/applications/simplinky.desktop"
install -Dm644 assets/simplinky.svg          "${ROOT}/usr/share/icons/hicolor/scalable/apps/simplinky.svg"
install -Dm644 README.md                     "${ROOT}/usr/share/doc/simplinky/README.md"
install -Dm644 README.de.md                  "${ROOT}/usr/share/doc/simplinky/README.de.md"
install -Dm644 packaging/copyright           "${ROOT}/usr/share/doc/simplinky/copyright"
printf 'simplinky (%s) unstable; urgency=low\n\n  * Release %s\n\n -- tronx2100 <123514006+tronx2100@users.noreply.github.com>  %s\n' \
    "${VERSION}" "${VERSION}" "$(date -R)" | gzip -9n > "${ROOT}/usr/share/doc/simplinky/changelog.gz"
SIZE=$(du -sk "${ROOT}" | cut -f1)
mkdir -p "${ROOT}/DEBIAN"
cat > "${ROOT}/DEBIAN/control" <<CTRL
Package: simplinky
Version: ${VERSION}
Section: utils
Priority: optional
Architecture: ${ARCH}
Installed-Size: ${SIZE}
Depends: libc6, libgl1, libegl1, libfontconfig1, libfreetype6, libxkbcommon0, libxkbcommon-x11-0, libdbus-1-3, libxcb-cursor0, libxcb-icccm4, libxcb-keysyms1, libxcb-shape0, libxcb-xkb1, libxcb-randr0, libxcb-render-util0, libxcb-image0
Homepage: https://github.com/tronx2100/simplinky
Maintainer: tronx2100 <123514006+tronx2100@users.noreply.github.com>
Description: Ordner aufs schnelle Laufwerk verschieben und sicher verlinken
 Simplinky verschiebt ausgewählte Ordner (z. B. ~/.cache, ~/.lmstudio,
 Browser-Profile) auf ein schnelleres Laufwerk, setzt am Ursprung einen
 Symlink und holt sie per Knopfdruck jederzeit zurück. Kopien werden vor
 dem Löschen des Originals geprüft; unterbrochene Vorgänge werden beim
 nächsten Start sicher aufgelöst.
CTRL
cat > "${ROOT}/DEBIAN/postinst" <<'POST'
#!/bin/sh
set -e
command -v update-desktop-database >/dev/null && update-desktop-database -q /usr/share/applications || true
command -v gtk-update-icon-cache >/dev/null && gtk-update-icon-cache -q -t /usr/share/icons/hicolor || true
POST
cp "${ROOT}/DEBIAN/postinst" "${ROOT}/DEBIAN/postrm"
chmod 755 "${ROOT}/DEBIAN/postinst" "${ROOT}/DEBIAN/postrm"
dpkg-deb --root-owner-group --build "${ROOT}" "dist/${PKG}.deb" >/dev/null

echo
echo "Fertig:"
ls -lh dist/simplinky "dist/${PKG}.deb"
