# Juniper Config Backup

Kleines Tool, um von Juniper-Switches (Fokus **EX2300**, funktioniert aber mit
jedem Junos-Gerät) per SSH die Konfiguration auszulesen und übersichtlich in
Dateien zu dokumentieren.

## Funktionsweise

- Switch-Liste pflegst du in einer YAML-Datei (`inventory.yaml`) – mit Name, IP,
  Benutzer, optional Passwort/SSH-Key, Modell und Standort.
- Das Tool liest pro Switch `show configuration | display set` aus und speichert
  das Ergebnis unter `backups/<switch-name>/<zeitstempel>.conf`.
- Zusätzlich wird immer `backups/<switch-name>/latest.conf` aktualisiert –
  damit siehst du auf einen Blick den aktuellen Stand.
- Jeder Datei-Header enthält Name, Host, Modell, Seriennummer, JUNOS-Version und
  Zeitpunkt – praktisch für die Doku.

## Installation

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Einrichtung

```bash
cp inventory.example.yaml inventory.yaml
# inventory.yaml bearbeiten: Namen, IPs, Zugangsdaten eintragen
```

Empfohlen: auf dem Switch einen eigenen Benutzer anlegen, z. B. mit der Klasse
`read-only` (zum reinen Auslesen ausreichend).

## Anwendung

```bash
# Inventar anzeigen
python3 juniper_backup.py --list

# Alle Switches sichern
python3 juniper_backup.py

# Nur bestimmte Switches (Namens-Filter, mehrfach möglich)
python3 juniper_backup.py --only ex2300-hq

# Änderungen gegen den letzten Stand vor dem Speichern anzeigen
python3 juniper_backup.py --diff

# Anderes Ausgabeformat (set | curly | xml)
python3 juniper_backup.py --display set

# Eigenes Inventar/Zielverzeichnis
python3 juniper_backup.py -i meine-liste.yaml -o /pfad/zu/backups
```

## Ergebnis

```
backups/
└── ex2300-hq-01/
    ├── 20260115-093000.conf   # Zeitstempel-Versionen (Historie bleibt erhalten)
    ├── 20260116-093000.conf
    └── latest.conf            # immer der neueste Stand
```

## Fertige .exe (Windows)

Es läuft ein GitHub-Actions-Workflow (`.github/workflows/build-exe.yml`), der auf
einem Windows-Runner automatisch `juniper-backup.exe` baut. Die fertige Datei
findest du als Artefakt des Workflow-Runs unter **Actions → Build juniper-backup.exe → Artifacts**.

Lokal auf einem Windows-PC baust du sie so:

```powershell
pip install -r requirements.txt pyinstaller
pyinstaller --onefile --name juniper-backup juniper_backup.py
```

Die fertige Datei liegt dann in `dist/juniper-backup.exe` (ca. 18 MB, ca. 1 Datei,
keine Python-Installation nötig). Einfach die `inventory.yaml` danebenlegen und
starten, z. B.:

```powershell
.\dist\juniper-backup.exe --list
.\dist\juniper-backup.exe --diff
```

## Hinweise

- Beim ersten Verbinden wird der Host-Key automatisch akzeptiert
  (`AutoAddPolicy`). In produktiven Netzen besser conocido_hosts pflegen.
- Passwörter können im Inventar stehen – die Datei dann nicht ins Repo committen
  (z. B. `inventory.yaml` in `.gitignore`), oder SSH-Keys verwenden.
