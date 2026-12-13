"""Minimale Übersetzung: Deutsch ist die Quellsprache, Englisch liegt in EN.

Verwendung:  _("Kopiere {name}", name=x)
Ein Test (tests/test_i18n.py) stellt sicher, dass jeder Text in _() eine
englische Übersetzung hat.
"""

from __future__ import annotations

import os

LANGUAGES = {"de": "Deutsch", "en": "English"}
_lang = "de"


def detect() -> str:
    for var in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        v = os.environ.get(var, "")
        if v:
            return "de" if v.split(":")[0].lower().startswith("de") else "en"
    return "en"


def set_language(lang: str) -> None:
    global _lang
    _lang = lang if lang in LANGUAGES else detect()


def language() -> str:
    return _lang


def _(text: str, **kw) -> str:
    if _lang == "en":
        text = EN.get(text, text)
    return text.format(**kw) if kw else text


def decimal(s: str) -> str:
    """Dezimaltrennzeichen passend zur Sprache."""
    return s.replace(".", ",") if _lang == "de" else s


EN: dict[str, str] = {
    # ---------------------------------------------------------------- __main__
    "Simplinky bitte als normaler Benutzer starten, nicht als root.":
        "Please start Simplinky as a regular user, not as root.",
    "Simplinky läuft bereits.": "Simplinky is already running.",

    # ---------------------------------------------------------------- fsutil
    "Zielordner existiert bereits: {p}": "Destination folder already exists: {p}",
    "Enthält einen eingehängten Ordner: {p}": "Contains a mounted folder: {p}",
    "Zusätzlich im Ziel: {p}": "Extra in destination: {p}",
    "Fehlt im Ziel: {p}": "Missing in destination: {p}",
    "Typ unterschiedlich: {p}": "Type differs: {p}",
    "Größe unterschiedlich: {p}": "Size differs: {p}",
    "Zeitstempel unterschiedlich: {p}": "Timestamp differs: {p}",
    "Link-Ziel unterschiedlich: {p}": "Link target differs: {p}",
    "… weitere Abweichungen ausgelassen": "… further differences omitted",
    "Inhalt unterschiedlich: {p}": "Content differs: {p}",
    "Sicherheitssperre: Löschen außerhalb erlaubter Bereiche verweigert ({p})":
        "Safety lock: refused to delete outside of allowed locations ({p})",

    # ---------------------------------------------------------------- drives
    "kann {gen}.0 ×{width}": "capable of {gen}.0 ×{width}",
    "lokal": "local",

    # ---------------------------------------------------------------- operations: Prüfungen
    "ist bereits verlinkt": "is already linked",
    "ist ein Symlink": "is a symlink",
    "ist kein Ordner": "is not a folder",
    "liegt in einem verlinkten Ordner": "is inside a linked folder",
    "ist ein geschützter Systemordner": "is a protected system folder",
    "ist ein geschützter Ordner": "is a protected folder",
    "liegt in einem Simplinky-Ziel": "is inside a Simplinky destination",
    "ist ein Simplinky-Zwischenordner": "is a Simplinky temporary folder",
    "ist ein Einhängepunkt": "is a mount point",
    "gehört einem anderen Benutzer": "belongs to another user",
    "Elternordner ist nicht beschreibbar": "parent folder is not writable",
    "Ziel existiert nicht": "Destination does not exist",
    "Dateisystem „{fs}“ unterstützt keine sauberen Links/Rechte":
        "File system “{fs}” does not properly support links/permissions",
    "Ziel ist nicht beschreibbar": "Destination is not writable",
    "{src} {reason}.": "{src} {reason}.",
    "{reason}.": "{reason}.",
    "Quelle und Ziel liegen auf demselben Laufwerk – Verschieben bringt nichts.":
        "Source and destination are on the same drive – moving would not help.",
    "Das Ziel liegt innerhalb der Quelle.": "The destination is inside the source.",
    "Im Ziel existiert bereits: {p}": "Already exists in destination: {p}",
    "Analysiere {name} …": "Analysing {name} …",
    "Enthält eingehängte Ordner (z. B. {p}) – abgebrochen.":
        "Contains mounted folders (e.g. {p}) – aborted.",
    "Nicht lesbar: {p}": "Not readable: {p}",
    " (+{n} weitere)": " (+{n} more)",
    "Zu wenig Platz im Ziel: benötigt {need} (inkl. Reserve), frei {free}.":
        "Not enough space at destination: {need} needed (incl. reserve), {free} free.",
    "Hinweis: Spezialdatei wird nicht kopiert: {p}": "Note: special file will not be copied: {p}",
    "Kopiere {name}": "Copying {name}",
    "Die Quelle wurde während des Kopierens verändert. Bitte das zugehörige Programm schließen und erneut versuchen.":
        "The source changed while copying. Please close the application using it and try again.",
    "Die Daten wurden während des Kopierens verändert. Bitte das zugehörige Programm schließen und erneut versuchen.":
        "The data changed while copying. Please close the application using it and try again.",
    "Prüfe Kopie": "Verifying copy",
    "Prüfe Kopie (Byte für Byte)": "Verifying copy (byte by byte)",
    "Kopie weicht ab:\n  {details}": "Copy differs:\n  {details}",
    "Abbruch – räume Teilkopie auf, die Quelle bleibt unverändert.":
        "Aborting – cleaning up partial copy, the source stays untouched.",
    "Konnte {p} nicht entfernen: {err}": "Could not remove {p}: {err}",
    "Setze Link": "Creating link",
    "Es existiert bereits {p} – bitte prüfen.": "{p} already exists – please check.",
    "Link zeigt nicht auf die Kopie.": "Link does not point to the copy.",
    "Entferne Original": "Removing original",
    "Ein Programm schreibt noch in den Ordner: {apps}. Bitte schließen und erneut versuchen.":
        "A program is still writing to the folder: {apps}. Please close it and try again.",
    "Warnung: Original-Sicherung {p} konnte nicht entfernt werden: {err}":
        "Warning: could not remove original backup {p}: {err}",

    # ---------------------------------------------------------------- operations: Zustand / Zurückholen
    "unvollständiger Vorgang": "incomplete operation",
    "Ziellaufwerk nicht eingehängt": "destination drive not mounted",
    "Quelle ist kein Link mehr": "source is no longer a link",
    "Link zeigt woanders hin": "link points elsewhere",
    "Daten im Ziel fehlen": "data missing at destination",
    "{src}: {problem}.": "{src}: {problem}.",
    "{p} ist nicht beschreibbar.": "{p} is not writable.",
    "Zu wenig Platz am Ursprung: benötigt {need} (inkl. Reserve), frei {free}.":
        "Not enough space at original location: {need} needed (incl. reserve), {free} free.",
    "Hole {name} zurück": "Restoring {name}",
    "Abbruch – räume Teilkopie auf, der Link bleibt bestehen.":
        "Aborting – cleaning up partial copy, the link stays in place.",
    "Ersetze Link durch Ordner": "Replacing link with folder",
    "Entferne Daten im Ziel": "Removing data at destination",
    "Warnung: {p} konnte nicht entfernt werden: {err}": "Warning: could not remove {p}: {err}",

    # ---------------------------------------------------------------- operations: Wiederherstellung
    "{src}: Ziel {target} nicht verfügbar – Wiederherstellung später.":
        "{src}: destination {target} unavailable – recovery postponed.",
    "{src}: abgebrochenes Verschieben verworfen, Original unverändert.":
        "{src}: interrupted move discarded, original untouched.",
    "{src}: unklarer Zustand – bitte manuell prüfen.": "{src}: unclear state – please check manually.",
    "{src}: Verschieben abgeschlossen.": "{src}: move completed.",
    "{src}: Original wiederhergestellt.": "{src}: original restored.",
    "{src}: Verschieben verworfen, Original unverändert.": "{src}: move discarded, original untouched.",
    "{src}: abgebrochenes Zurückholen verworfen, Link besteht weiter.":
        "{src}: interrupted restore discarded, link still in place.",
    "{src}: Zurückholen verworfen, Link besteht weiter.": "{src}: restore discarded, link still in place.",
    "{src}: Zurückholen abgeschlossen.": "{src}: restore completed.",
    "{src}: Aufräumen nach Zurückholen abgeschlossen.": "{src}: cleanup after restore completed.",
    "{src}: Wiederherstellung fehlgeschlagen: {err}": "{src}: recovery failed: {err}",
    "Einhängepunkt": "Mount point",

    # ---------------------------------------------------------------- recommended
    "Cache": "Cache",
    "KI-Modelle laden spürbar schneller": "AI models load noticeably faster",
    "Browser-Cache, pip, HuggingFace, Thumbnails …": "Browser cache, pip, HuggingFace, thumbnails …",
    "Profile & Sitzungen": "Profiles & sessions",
    "Modelle & Ausgaben": "Models & outputs",
    "Paket-Cache": "Package cache",
    "Rust-Pakete & Build-Cache": "Rust packages & build cache",
    "Rust-Toolchains": "Rust toolchains",
    "Build-Cache": "Build cache",
    "Modul-Cache": "Module cache",

    # ---------------------------------------------------------------- worker
    "Verschiebe {p}": "Moving {p}",
    "Eintrag nicht mehr vorhanden.": "Entry no longer exists.",
    "Hole {p} zurück": "Restoring {p}",
    "⏹ Abgebrochen – nichts wurde verändert.": "⏹ Cancelled – nothing was changed.",
    "✕ Unerwarteter Fehler: {err}\n{tb}": "✕ Unexpected error: {err}\n{tb}",

    # ---------------------------------------------------------------- widgets
    "<b>{free}</b> frei von {total}": "<b>{free}</b> free of {total}",
    " &nbsp;→&nbsp; danach <b>{n}</b> frei": " &nbsp;→&nbsp; afterwards <b>{n}</b> free",
    " &nbsp;→&nbsp; <span style='color:#f87171'><b>{n} zu wenig</b></span>":
        " &nbsp;→&nbsp; <span style='color:#f87171'><b>{n} short</b></span>",
    "Dateisystem {fs} nicht geeignet": "File system {fs} not suitable",
    "Gleiches Laufwerk wie die Quelle": "Same drive as the source",
    "⚡ SCHNELLSTES": "⚡ FASTEST",
    "GEDROSSELT": "THROTTLED",
    "Diese NVMe läuft langsamer, als sie könnte – typisch für den Chipsatz-M.2-Slot auf B550-Boards.":
        "This NVMe runs slower than it could – typical for the chipset M.2 slot on B550 boards.",
    "Theoretische Bandbreite der Anbindung": "Theoretical bandwidth of the connection",

    # ---------------------------------------------------------------- dialogs
    "Abbrechen": "Cancel",
    "Empfohlene Ordner": "Recommended folders",
    "EMPFOHLEN": "RECOMMENDED",
    "Diese Ordner profitieren vom schnellen Laufwerk": "These folders benefit from the fast drive",
    "Gefunden in deinem Home-Ordner. Häkchen setzen, was verschoben werden soll.":
        "Found in your home folder. Tick what should be moved.",
    "Keine bekannten Ordner gefunden – oder sie sind bereits verlinkt. 🎉":
        "No known folders found – or they are already linked. 🎉",
    "Auswahl übernehmen": "Add to selection",
    "Gründlich prüfen – jede Datei Byte für Byte vergleichen (sicherer, etwas langsamer)":
        "Thorough verification – compare every file byte by byte (safer, a bit slower)",
    "ABOUT_HTML":
        "<h2>Simplinky {version}</h2>"
        "<p>Moves folders to a faster drive and leaves a link at the original location – "
        "applications notice no difference, they just load faster.</p>"
        "<p><b>Safety:</b> First copy and compare, then rename the original and create the link. "
        "The original is deleted only once the link demonstrably points to the verified copy. "
        "Interrupted operations are resolved safely on the next start.</p>"
        "<p>All moved folders live under <code>Simplinky/</code> on the destination and can be "
        "brought back at any time with <b>Restore</b>.</p>"
        "<p>License: PolyForm Noncommercial 1.0.0</p>",

    # ---------------------------------------------------------------- main window
    "Ordner aufs schnelle Laufwerk – sicher verlinkt, jederzeit zurückholbar.":
        "Folders onto the fast drive – safely linked, restorable any time.",
    "◐  Darstellung": "◐  Appearance",
    "Protokoll": "Log",
    "Info": "About",
    "Über Simplinky": "About Simplinky",
    "Unterbrochene Vorgänge wurden sicher aufgelöst:": "Interrupted operations were resolved safely:",
    "Modus": "Mode",
    "Automatisch (System)": "Automatic (system)",
    "Hell": "Light",
    "Dunkel": "Dark",
    "Akzentfarbe": "Accent colour",
    "Sprache": "Language",
    "Automatisch": "Automatic",
    "QUELLE": "SOURCE",
    "Was soll umziehen?": "What should move?",
    "Eine Ebene höher": "One level up",
    "Home-Ordner": "Home folder",
    "Wählen…": "Choose…",
    "★  Empfohlen": "★  Recommended",
    "Bekannte Performance-Bremsen finden: .cache, .lmstudio, Browser-Profile …":
        "Find known performance bottlenecks: .cache, .lmstudio, browser profiles …",
    "Filtern…": "Filter…",
    "Versteckte": "Hidden",
    "ORDNER": "FOLDER",
    "GRÖSSE": "SIZE",
    "STATUS": "STATUS",
    "Auswahl leeren": "Clear selection",
    "Verschieben  →": "Move  →",
    "kopieren · prüfen · verlinken": "copy · verify · link",
    "←  Zurückholen": "←  Restore",
    "zurückkopieren · prüfen · Link ersetzen": "copy back · verify · replace link",
    "ZIEL": "DESTINATION",
    "Wohin?": "Where to?",
    "Laufwerke neu einlesen": "Rescan drives",
    "Anderer Ordner…": "Other folder…",
    "VERSCHOBEN": "MOVED",
    "ZUSTAND": "STATE",
    "Bereit.": "Ready.",
    "Wähle links Ordner und rechts ein Ziel.": "Pick folders on the left and a destination on the right.",
    "Quellordner wählen": "Choose source folder",
    "Kann {p} nicht lesen: {err}": "Cannot read {p}: {err}",
    "Verlinkt nach {p}": "Linked to {p}",
    "Nicht verschiebbar: {reason}": "Cannot be moved: {reason}",
    "Öffnen": "Open",
    "Zurückholen…": "Restore…",
    "steckt bereits in einem ausgewählten Ordner": "is already inside a selected folder",
    "Nicht übernommen": "Not added",
    "Aus der Auswahl entfernen": "Remove from selection",
    "<b>Auswahl</b> &nbsp;{n} Ordner · {size}": "<b>Selection</b> &nbsp;{n} folder(s) · {size}",
    "<b>Auswahl</b> &nbsp;<span style='opacity:.6'>Häkchen setzen oder ★ Empfohlen</span>":
        "<b>Selection</b> &nbsp;<span style='opacity:.6'>tick folders or use ★ Recommended</span>",
    "Zielordner wählen": "Choose destination folder",
    "Gedrosselt angebunden": "Connected at reduced speed",
    "Ordner werden abgelegt in &nbsp;<b>{p}</b>": "Folders will be stored in &nbsp;<b>{p}</b>",
    "Bitte ein Ziel-Laufwerk auswählen.": "Please select a destination drive.",
    "🔒 gegen Papierkorb geschützt": "🔒 protected against trashing",
    "✓ verlinkt": "✓ linked",
    "<b>Verschoben</b> &nbsp;{n} Ordner · {size}": "<b>Moved</b> &nbsp;{n} folder(s) · {size}",
    "<b>Verschoben</b> &nbsp;<span style='opacity:.6'>noch nichts – bereit, wenn du es bist</span>":
        "<b>Moved</b> &nbsp;<span style='opacity:.6'>nothing yet – ready when you are</span>",
    "<b>Achtung:</b> ": "<b>Attention:</b> ",
    "Einen Moment": "One moment",
    "Die Ordnergrößen werden noch berechnet …": "Folder sizes are still being calculated …",
    "Ziel nicht erreichbar": "Destination unreachable",
    "Ziel ungeeignet": "Destination unsuitable",
    "Zu wenig Platz": "Not enough space",
    "Benötigt {need} (inkl. Sicherheitsreserve), frei sind {free}.":
        "{need} needed (incl. safety reserve), {free} free.",
    "Ziel: <b>{p}</b> &nbsp;({drive}, {link})": "Destination: <b>{p}</b> &nbsp;({drive}, {link})",
    "Gesamt <b>{total}</b> · danach im Ziel noch <b>{free}</b> frei":
        "Total <b>{total}</b> · afterwards <b>{free}</b> free at destination",
    "Original wird erst gelöscht, wenn Kopie geprüft und Link gesetzt ist":
        "The original is only deleted once the copy is verified and the link is in place",
    "<b>{name}</b> wird gerade benutzt von: {procs} – bitte vorher schließen":
        "<b>{name}</b> is currently in use by: {procs} – please close first",
    "VERSCHIEBEN": "MOVE",
    "{n} Ordner verschieben?": "Move {n} folder(s)?",
    "Jetzt verschieben": "Move now",
    "Zurückholen nicht möglich": "Restore not possible",
    "Am Ursprung von {p} sind nur {free} frei, benötigt {need}.":
        "Only {free} free at the original location of {p}, {need} needed.",
    "Daten werden zurückkopiert und geprüft, erst dann wird der Link ersetzt":
        "Data is copied back and verified before the link is replaced",
    "Die Kopie im Ziel wird erst danach entfernt": "The copy at the destination is removed only afterwards",
    "ZURÜCKHOLEN": "RESTORE",
    "{n} Ordner zurückholen?": "Restore {n} folder(s)?",
    "Jetzt zurückholen": "Restore now",
    "<b>Breche ab …</b> (sicherer Zustand wird hergestellt)": "<b>Cancelling …</b> (restoring a safe state)",
    "Ordner {i} von {n}": "Folder {i} of {n}",
    "{task} · {done} von {total} · {speed}/s · noch {eta}": "{task} · {done} of {total} · {speed}/s · {eta} left",
    "<b>Abgebrochen.</b>": "<b>Cancelled.</b>",
    "Alle Ordner sind in einem sicheren Zustand.": "All folders are in a safe state.",
    "<b>{ok} erfolgreich, {failed} fehlgeschlagen.</b>": "<b>{ok} succeeded, {failed} failed.</b>",
    "Details im Protokoll.": "Details in the log.",
    "Nicht alles hat geklappt": "Not everything worked",
    "Betroffene Ordner sind unverändert geblieben.": "Affected folders were left unchanged.",
    "<b>✓ Fertig – {n} Ordner erledigt.</b>": "<b>✓ Done – {n} folder(s) processed.</b>",
    "Alles geprüft und verlinkt.": "Everything verified and linked.",
    "Vorgang läuft": "Operation in progress",
    "Bitte warten, bis der Vorgang fertig ist – oder zuerst „Abbrechen“ drücken.":
        "Please wait until the operation has finished – or press “Cancel” first.",
    "Sprache geändert": "Language changed",
    # ---------------------------------------------------------------- Programme schließen
    "Programme schließen": "Close programs",
    "VOR DEM KOPIEREN": "BEFORE COPYING",
    "Diese Programme benutzen die Ordner": "These programs are using the folders",
    "Programme, die gerade schreiben, müssen geschlossen sein – sonst könnten ihre letzten Änderungen verloren gehen. Programme, die nur lesen, stören nicht.":
        "Programs that are writing must be closed – otherwise their latest changes could be lost. Programs that only read are no problem.",
    "Beendete Programme danach wieder starten": "Restart closed programs afterwards",
    "Trotzdem fortfahren": "Continue anyway",
    "Erneut prüfen": "Check again",
    "Erzwingen": "Force quit",
    "Programme beenden": "Close programs",
    "{n} Prozess(e)": "{n} process(es)",
    "SYSTEMDIENST · SCHREIBT": "SYSTEM SERVICE · WRITING",
    "Gehört zur Desktop-Sitzung und wird nicht automatisch beendet.":
        "Part of the desktop session and will not be closed automatically.",
    "SCHREIBT": "WRITING",
    "LIEST NUR · UNKRITISCH": "READ-ONLY · HARMLESS",
    "Kein Programm schreibt mehr in die Ordner.": "No program is writing to the folders any more.",
    "Ein Systemdienst schreibt in den Ordner und wird nicht automatisch beendet. Bei reinen Caches ist „Trotzdem fortfahren“ meist unproblematisch.":
        "A system service is writing to the folder and will not be closed automatically. For pure caches, “Continue anyway” is usually fine.",
    "„Programme beenden“ schließt sie sauber (Browser speichern dabei ihre Sitzung).":
        "“Close programs” shuts them down cleanly (browsers save their session).",
    "Warte, bis die Programme beendet sind: {apps} …": "Waiting for the programs to exit: {apps} …",
    "{apps} reagiert nicht. „Erzwingen“ beendet sofort – ungespeicherte Daten in diesem Programm gehen dabei verloren.":
        "{apps} is not responding. “Force quit” ends it immediately – unsaved data in that program will be lost.",
    "Programme sofort beenden? Ungespeicherte Daten gehen verloren.": "Quit programs immediately? Unsaved data will be lost.",
    "Diese Programme laufen weiter. Ändern sie während des Kopierens etwas, bricht Simplinky sicher ab. Was sie nach dem Umschalten noch in bereits geöffnete Dateien schreiben, kann verloren gehen. Nur für Caches empfehlenswert. Fortfahren?":
        "These programs keep running. If they change anything while copying, Simplinky aborts safely. Anything they write into already open files after the switch may be lost. Only recommended for caches. Continue?",
    "Nur lesend geöffnet (unkritisch): {apps}": "Open read-only (harmless): {apps}",
    "Starte wieder: {apps}": "Restarting: {apps}",
    "Neustart fehlgeschlagen: {err}": "Restart failed: {err}",
}
