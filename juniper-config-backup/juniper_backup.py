#!/usr/bin/env python3
"""Juniper Switch Konfigurations-Backup (Fokus EX2300).

Liest per SSH die Konfiguration ("show configuration | display set") von
Juniper-Switches aus einer Inventar-Datei und speichert sie zeitstempelt pro
Switch. Aeltere Stände bleiben erhalten, "latest.conf" zeigt den neuesten Stand.

Beispiel:
    python3 juniper_backup.py --list
    python3 juniper_backup.py --only ex2300-hq-01
    python3 juniper_backup.py --diff
"""

import argparse
import difflib
import getpass
import re
import sys
import time
from datetime import datetime
from pathlib import Path

import paramiko
import yaml

PROMPT_RE = re.compile(rb"[>#%]\s*$")

DEFAULT_INVENTORY = "inventory.yaml"
DEFAULT_OUTDIR = "backups"


def load_inventory(path):
    p = Path(path)
    if not p.is_file():
        raise SystemExit(f"Inventar-Datei nicht gefunden: {path}")
    with p.open(encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    switches = data.get("switches") or []
    if not switches:
        raise SystemExit(f"Inventar '{path}' enthaelt keine Switches (Key 'switches').")
    for sw in switches:
        for key in ("name", "host", "username"):
            if key not in sw:
                raise SystemExit(f"Switch-Eintrag ohne '{key}': {sw}")
    return switches


def connect(sw, password=None):
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    kwargs = {
        "hostname": sw["host"],
        "port": int(sw.get("port", 22)),
        "username": sw["username"],
        "timeout": int(sw.get("timeout", 15)),
        "allow_agent": True,
        "look_for_keys": True,
    }
    pw = password or sw.get("password")
    if pw:
        kwargs["password"] = pw
        kwargs["allow_agent"] = False
        kwargs["look_for_keys"] = False
    if sw.get("ssh_key"):
        kwargs["key_filename"] = str(Path(sw["ssh_key"]).expanduser())
    client.connect(**kwargs)
    return client


def run_cli(client, command, timeout=90):
    """Fuehrt ein CLI-Kommando auf dem Junos-Geraet aus und liefert die Ausgabe."""
    shell = client.invoke_shell(width=511, height=1000)
    shell.settimeout(2)
    time.sleep(1)
    try:
        shell.recv(65536)  # Banner + erster Prompt verwerfen
        shell.send("set cli screen-width 511\n")
        time.sleep(0.5)
        shell.recv(65536)
        shell.send(command + " | no-more\n")
        buf = b""
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                chunk = shell.recv(65536)
                if not chunk:
                    break
                buf += chunk
            except Exception:
                pass  # Lese-Timeout: pruefen, ob der Prompt schon da ist
            if PROMPT_RE.search(buf[-80:]):
                break
            time.sleep(0.3)
    finally:
        shell.close()
    return clean_output(buf.decode("utf-8", errors="replace"), command)


def clean_output(text, command):
    lines = text.splitlines()
    # Echo des Kommandos am Anfang entfernen
    while lines and command.split("|")[0].strip() not in lines[0]:
        lines.pop(0)
    if lines:
        lines.pop(0)
    # Prompt-Zeile am Ende entfernen
    while lines and (not lines[-1].strip() or PROMPT_RE.search(lines[-1].encode())):
        lines.pop()
    return "\n".join(lines).strip() + "\n"


def parse_version_info(version_text):
    model = re.search(r"^Model:\s*(.+)$", version_text, re.MULTILINE)
    serial = re.search(r"^Serial [Nn]umber:\s*(.+)$", version_text, re.MULTILINE)
    junos = re.search(r"^JUNOS:\s*(.+)$", version_text, re.MULTILINE)
    return {
        "model": model.group(1).strip() if model else "unbekannt",
        "serial": serial.group(1).strip() if serial else "unbekannt",
        "junos": junos.group(1).strip() if junos else "unbekannt",
    }


def backup_switch(sw, outdir, password=None, show_diff=False, display="set"):
    name = sw["name"]
    print(f"[{name}] verbinde mit {sw['host']} ...")
    try:
        client = connect(sw, password)
    except Exception as e:
        print(f"[{name}] FEHLER beim Verbinden: {e}")
        return False
    try:
        version = parse_version_info(run_cli(client, "show version"))
        config = run_cli(client, f"show configuration | display {display}")
    except Exception as e:
        print(f"[{name}] FEHLER beim Auslesen: {e}")
        return False
    finally:
        client.close()

    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    sw_dir = Path(outdir) / name
    sw_dir.mkdir(parents=True, exist_ok=True)
    new_file = sw_dir / f"{ts}.conf"
    latest_file = sw_dir / "latest.conf"

    header = (
        f"# Switch: {name}\n"
        f"# Host: {sw['host']}\n"
        f"# Modell: {version['model']}  Seriennummer: {version['serial']}\n"
        f"# JUNOS: {version['junos']}\n"
        f"# Gespeichert: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
        f"# Doku: {sw.get('standort', '-')}"
        + (f" / {sw.get('model', '')}" if sw.get("model") else "")
        + "\n\n"
    )

    if show_diff and latest_file.is_file():
        old = latest_file.read_text(encoding="utf-8").splitlines()
        new = (header + config).splitlines()
        diff = difflib.unified_diff(old, new, fromfile="latest.conf", tofile=f"{ts}.conf", lineterm="")
        diff_text = "\n".join(diff)
        if diff_text:
            print(f"[{name}] Aenderungen gegen letzten Stand:")
            print(diff_text)
        else:
            print(f"[{name}] keine Aenderungen gegen letzten Stand.")

    new_file.write_text(header + config, encoding="utf-8")
    latest_file.write_text(header + config, encoding="utf-8")
    print(f"[{name}] OK -> {new_file} ({len(config.splitlines())} Zeilen)")
    return True


def main():
    ap = argparse.ArgumentParser(description="Juniper Switch Konfigurations-Backup (EX2300 u.a.)")
    ap.add_argument("-i", "--inventory", default=DEFAULT_INVENTORY, help="Inventar-Datei (YAML)")
    ap.add_argument("-o", "--outdir", default=DEFAULT_OUTDIR, help="Zielverzeichnis fuer Backups")
    ap.add_argument("--only", action="append", help="Nur Switches deren Name diesen Text enthalten ( mehrfach moeglich)")
    ap.add_argument("--list", action="store_true", help="Inventar auflisten und beenden")
    ap.add_argument("--diff", action="store_true", help="Vor dem Speichern Diff gegen latest.conf anzeigen")
    ap.add_argument("--display", choices=["set", "curly", "xml"], default="set",
                    help="Anzeigeformat der Konfiguration (Standard: set)")
    ap.add_argument("--password", help="Passwort fuer alle Switches (sonst wird einmalig abgefragt)")
    args = ap.parse_args()

    switches = load_inventory(args.inventory)

    if args.list:
        print(f"{'Name':<24} {'Host':<18} {'Benutzer':<14} Modell/Doku")
        for sw in switches:
            print(f"{sw['name']:<24} {sw['host']:<18} {sw['username']:<14} {sw.get('model', '-')}")
        return 0

    if args.only:
        selected = [s for s in switches if any(o.lower() in s["name"].lower() for o in args.only)]
    else:
        selected = switches
    if not selected:
        raise SystemExit("Keine passenden Switches gefunden.")

    password = args.password
    if password is None and any(not s.get("password") for s in selected):
        password = getpass.getpass("SSH-Passwort (leer = pro Switch aus Inventar/Key): ") or None

    ok = 0
    for sw in selected:
        if backup_switch(sw, args.outdir, password=password, show_diff=args.diff, display=args.display):
            ok += 1
    print(f"\nFertig: {ok}/{len(selected)} Switches erfolgreich gesichert.")
    return 0 if ok == len(selected) else 1


if __name__ == "__main__":
    sys.exit(main())
