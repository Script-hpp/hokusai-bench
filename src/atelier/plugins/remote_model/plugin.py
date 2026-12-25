"""A model that runs on another PC with `bench serve`.

`bench serve` listens only on its own PC. So the usual way is an SSH tunnel: `ssh` opens a port here that ends there.
The other PC needs no change, nothing is open to the network, and everything is encrypted. A web address works too.
"""

from __future__ import annotations

import ipaddress
import re
import socket
import subprocess
import sys
import tempfile
import time
from typing import Any
from urllib.parse import urlsplit

import httpx

from atelier import offline
from atelier.detect.gguf import thinks
from atelier.hub import tr
from atelier.plugins import PluginError

PORT = 11500  # of bench serve
WAIT = 20.0  # seconds for the tunnel
SSH = re.compile(r"(?:[A-Za-z0-9_][\w.-]*@)?[A-Za-z0-9_][\w.-]*(?::(\d{1,5}))?")  # never starts with "-", which ssh would read as an option
TAILNET = ipaddress.ip_network("100.64.0.0/10")


class Link:
    def __init__(self, base_url: str, key: str, tunnel: subprocess.Popen | None = None):
        self.base_url, self.key, self.tunnel = base_url, key, tunnel

    def alive(self) -> bool:
        return self.tunnel is None or self.tunnel.poll() is None

    def stop(self) -> None:
        if self.tunnel and self.tunnel.poll() is None:
            self.tunnel.terminate()
            try:
                self.tunnel.wait(5)
            except subprocess.TimeoutExpired:
                self.tunnel.kill()
                self.tunnel.wait(5)


def web(address: str) -> str:
    """A web address without encryption only inside the own network."""
    url = urlsplit(address)
    if url.scheme not in ("http", "https") or not url.hostname or url.username or url.password:
        raise PluginError(tr("Das ist keine gültige Adresse.", "This is not a valid address."))
    if url.scheme == "http" and url.hostname != "localhost":
        try:
            ip = ipaddress.ip_address(url.hostname)
            own = ip.is_private or ip.is_loopback or ip in TAILNET
        except ValueError:
            own = url.hostname.endswith((".local", ".ts.net"))
        if not own:
            raise PluginError(tr("Ohne Verschlüsselung nur im eigenen Netz. Nimm https:// oder SSH (name@pc).", "Without encryption only inside your own network. Use https:// or SSH (you@your-pc)."))
    return address.rstrip("/").removesuffix("/v1")


def why(text: str) -> str:
    """What ssh said, as a sentence that helps."""
    if "Host key verification failed" in text:
        return tr("SSH kennt diesen PC noch nicht oder sein Schlüssel hat sich geändert. Verbinde dich einmal im Terminal mit ssh und prüfe die Meldung.",
                  "SSH does not know this PC yet, or its key changed. Connect once with ssh in a terminal and check the message.")
    if "Permission denied" in text:
        return tr("Die Anmeldung wurde abgelehnt. SSH muss ohne Passwort gehen, mit einem SSH-Schlüssel (ssh-copy-id).", "The login was refused. SSH has to work without a password, with an SSH key (ssh-copy-id).")
    last = text.strip().splitlines()[-1][:200] if text.strip() else tr("keine Antwort", "no answer")
    return tr(f"Der PC ist über SSH nicht erreichbar: {last}", f"The PC cannot be reached over SSH: {last}")


def connect(settings: dict[str, str]) -> Link:
    address, key = settings["address"], settings["key"]
    if "://" in address:
        return Link(web(address), key)
    if offline.report()["active"]:  # the guard does not see what ssh does
        raise PluginError(tr("Im Offline-Modus gibt es keine Verbindung zu anderen PCs.", "Offline mode allows no connection to other PCs."))
    if not (m := SSH.fullmatch(address)):
        raise PluginError(tr("Das ist keine gültige Adresse. Beispiel: name@pc", "This is not a valid address. Example: you@your-pc"))
    host = address.split(":")[0]
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        here = s.getsockname()[1]
    said = tempfile.TemporaryFile()
    cmd = ["ssh", "-N", "-T", "-o", "BatchMode=yes", "-o", "ExitOnForwardFailure=yes", "-o", "ConnectTimeout=10", "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=3",
           "-o", "ControlPath=none", "-L", f"127.0.0.1:{here}:127.0.0.1:{int(m[1] or PORT)}", "--", host]
    try:
        tunnel = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=said, **({"creationflags": 0x0800_0000} if sys.platform == "win32" else {}))
    except FileNotFoundError:
        raise PluginError(tr("ssh fehlt auf diesem PC.", "ssh is not installed on this PC.")) from None
    link, end = Link(f"http://127.0.0.1:{here}", key, tunnel), time.monotonic() + WAIT
    while tunnel.poll() is None and time.monotonic() < end:
        with socket.socket() as s:
            s.settimeout(0.5)
            if s.connect_ex(("127.0.0.1", here)) == 0:
                said.close()
                return link
        time.sleep(0.1)
    link.stop()
    said.seek(0)
    text = said.read().decode("utf-8", "replace")
    said.close()
    raise PluginError(why(text))


def offered(link: Link) -> list[dict[str, Any]]:
    try:
        with httpx.Client(headers={"Authorization": f"Bearer {link.key}"}, timeout=10, trust_env=False) as http:
            r = http.get(f"{link.base_url}/v1/models")
            if r.status_code in (401, 403):
                raise PluginError(tr("Der Schlüssel stimmt nicht.", "The key is wrong."))
            r.raise_for_status()
            ids = [str(m["id"]) for m in r.json()["data"]]
            props = http.get(f"{link.base_url}/props")
            props.raise_for_status()
            p = props.json()
            ctx = int(p["default_generation_settings"]["n_ctx"])
    except httpx.TransportError:
        raise PluginError(tr("Dort antwortet kein Modell. Starte es dort mit: bench serve", "No model answers there. Start it on that PC with: bench serve")) from None
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        raise PluginError(tr("Dort läuft etwas anderes als bench serve.", "Something other than bench serve runs there.")) from None
    return [{"id": i, "ctx": ctx, "thinks": thinks(p.get("chat_template"))} for i in ids]


def check(settings: dict[str, str]) -> list[dict[str, Any]]:
    link = connect(settings)
    try:
        return offered(link)
    finally:
        link.stop()
