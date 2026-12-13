# Simplinky

🇬🇧 [English version](README.md)

**Ordner aufs schnelle Laufwerk – sicher verlinkt, jederzeit zurückholbar.**

Viele B550-Boards binden nur den CPU-M.2-Slot (M1) mit PCIe 4.0 an, der Chipsatz-Slot (M2)
läuft mit PCIe 3.0 (~3500 MB/s). Liegt das System auf der langsameren NVMe, profitieren
Ordner wie `~/.lmstudio` (KI-Modelle), `~/.cache` oder Browser-Profile enorm davon, auf die
schnelle NVMe umzuziehen. Simplinky erledigt das per Knopfdruck. Am Ursprung bleibt ein
Symlink zurück, sodass Programme keinen Unterschied bemerken.

![Simplinky – dunkles Thema](docs/screenshot-dunkel.png)
![Simplinky – helles Thema](docs/screenshot-hell.png)

## Bedienung

1. **Links (Quelle):** Ordner per Häkchen wählen oder **★ Empfohlen** nutzen.
2. **Rechts (Ziel):** Laufwerk wählen. Simplinky zeigt die PCIe-Anbindung jeder NVMe,
   markiert das schnellste Laufwerk und warnt bei gedrosselter Anbindung.
3. **Verschieben →**. Die Ordner landen unter `<Ziel>/Simplinky/<originaler Pfad>`.
4. **← Zurückholen** bringt sie jederzeit wieder an den Ursprung.

Die Sprache folgt dem System (Deutsch/Englisch) und lässt sich unter
**Darstellung → Sprache** umstellen. Dort gibt es auch Hell/Dunkel und vier Akzentfarben.

Speicherbalken an Quelle und Ziel zeigen vorab gestreift an, wie viel danach frei bzw.
belegt ist.

## Sicherheit

* Erst **kopieren**, dann **vergleichen** (Struktur, Größen, Zeitstempel, optional
  jede Datei Byte für Byte), dann das Original in `*.simplinky-alt` **umbenennen**,
  dann den **Link setzen** und prüfen. **Erst danach** wird das Original gelöscht.
* **Programm-Helfer:** Vor dem Kopieren prüft Simplinky, welche Programme die Ordner benutzen,
  und unterscheidet *Schreiber* (z. B. ein Browser mit offenen Datenbanken) von harmlosen
  *Lesern* (Schriftart-Caches, ein per mmap geladenes Modell, ein Terminal im Ordner).
  Schreiber lassen sich per Knopfdruck sauber beenden (Browser speichern ihre Sitzung) und
  danach automatisch wieder starten. Desktop- und Systemdienste werden nie beendet.
* Direkt vor dem Umschalten wird noch einmal geprüft, ob jemand schreibt. Hat sich die Quelle
  während des Kopierens verändert, wird abgebrochen. In beiden Fällen bleibt das Original unangetastet.
* Jeder Schritt steht im Journal (`~/.local/share/simplinky/registry.json`). Nach einem
  Absturz oder Stromausfall löst Simplinky beim nächsten Start alles sicher auf.
* Im Ziel liegt zusätzlich `Simplinky/.simplinky.json`, sodass die Zuordnung auch nach
  einer Neuinstallation erhalten bleibt.
* Gesperrt sind Systemordner, das Home selbst, `.ssh`/`.gnupg`, Einhängepunkte,
  fremde Dateien, Ziele auf demselben Laufwerk und Dateisysteme ohne Symlink-Support
  (FAT/exFAT/NTFS).
* **Papierkorb-Schutz:** Die Gerüst-Ordner (`Simplinky/`, `Simplinky/home/`, …) werden
  schreibgeschützt. So lässt sich der Ordner nicht versehentlich in den Papierkorb oder woandershin
  verschieben. Die verschobenen Ordner selbst bleiben für deine Programme beschreibbar. Eine Datei
  `WICHTIG – NICHT LÖSCHEN.txt` erklärt, was der Ordner ist. Endgültiges Löschen (`rm -rf`,
  Shift+Entf) lässt sich so nicht verhindern – dafür braucht es Backups.
* Eine Reserve (2 GB + 1 %) bleibt immer frei.

## Wo der Rückweg gespeichert ist

* `~/.local/share/simplinky/registry.json`: Originalpfad, neuer Ort, Größe und Journal-Status
* `<Ziel>/Simplinky/.simplinky.json`: Kopie davon auf dem Ziellaufwerk (übersteht eine Neuinstallation)
* Die Ordnerstruktur selbst: `<Ziel>/Simplinky/home/user/.lmstudio` spiegelt den Originalpfad,
  und am Ursprung zeigt der Symlink dorthin.

## Entwickeln

```bash
uv sync                    # eigene .venv mit PySide6
./start.sh                 # starten (legt die .venv bei Bedarf selbst an)
uv run pytest              # Tests
./build.sh                 # Tests → PyInstaller-Einzeldatei → .deb in dist/
```

## Release erstellen

1. `version` in `pyproject.toml` erhöhen (z. B. `0.1.1`) und committen.
2. `git tag v0.1.1 && git push origin v0.1.1`

GitHub Actions führt dann die Tests aus, baut die Einzeldatei und das `.deb` auf Ubuntu 22.04
(glibc 2.35, läuft also auf Ubuntu 22.04+, Debian 12+ und neuer) und veröffentlicht beides
mit `SHA256SUMS` als Release.

## Installieren

Das `.deb` von der [Release-Seite](https://github.com/tronx2100/simplinky/releases) laden und:

```bash
sudo apt install ./simplinky_*_amd64.deb
```

## Lizenz

[PolyForm Noncommercial 1.0.0](LICENSE): Die private und jede andere nicht-kommerzielle
Nutzung ist frei. Für kommerzielle Nutzung bitte vorher anfragen.
