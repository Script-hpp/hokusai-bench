"""Other apps that use memory or CPU, so the user can close them before a measurement.

Lists the user's own apps grouped by name with their memory use, and closes the ones the user
picked, gently: like clicking the window's close button (Windows CloseMainWindow, macOS "quit",
SIGTERM elsewhere). Apps may still ask to save; nothing is killed hard.

Never listed (so never closed): system and desktop processes, terminals, remote-desktop tools
(closing them would cut a remote session), this app with its web view, and the process tree of
`bench` itself (including llama-server).
Only the standard library is used.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
from pathlib import Path
from typing import Any

MIN_MB = 150  # smaller apps hardly change a measurement

PROTECTED = {
    # this app and its engine
    "hokusai", "hokusai-lab", "hokusai lab", "hokusai-bench", "hokusai bench", "bench", "atelier", "llama-server", "llama-bench", "python", "python3",
    "msedgewebview2", "webkitwebprocess", "webkitnetworkprocess", "webkitgpuprocess",
    # remote desktop: closing it would cut the user's own connection
    "rustdesk", "anydesk", "teamviewer", "teamviewer_service", "parsecd", "parsec", "mstsc", "vncserver",
    "x11vnc", "krfb", "gnome-remote-desktop-daemon", "chrome-remote-desktop-host", "sunshine", "moonlight",
    # terminals and shells (may run this very benchmark or other work)
    "konsole", "gnome-terminal-server", "kgx", "ptyxis", "kitty", "alacritty", "wezterm-gui", "foot", "xterm",
    "tilix", "terminator", "yakuake", "windowsterminal", "openconsole", "conhost", "cmd", "powershell", "pwsh",
    "terminal", "iterm2", "bash", "zsh", "fish", "sh", "tmux", "screen", "sshd", "ssh",
    # Linux desktop and system
    "systemd", "plasmashell", "kwin_wayland", "kwin_x11", "gnome-shell", "xwayland", "xorg", "pipewire",
    "pipewire-pulse", "wireplumber", "pulseaudio", "dbus-daemon", "dbus-broker", "kded6", "kded5", "ksmserver",
    "baloo_file", "akonadi_control", "sddm", "gdm", "polkitd", "xdg-desktop-portal", "xdg-desktop-portal-kde",
    "xdg-desktop-portal-gnome", "networkmanager", "gsd-xsettings", "mutter", "kactivitymanagerd",
    "org_kde_powerdevil", "packagekitd", "flatpak-session-helper", "krunner", "kwalletd6", "kwalletd5",
    "kglobalacceld", "xembedsniproxy", "gmenudbusmenuproxy",
    # Windows system
    "explorer", "dwm", "csrss", "winlogon", "wininit", "services", "lsass", "svchost", "searchhost",
    "searchapp", "startmenuexperiencehost", "shellexperiencehost", "textinputhost", "runtimebroker",
    "applicationframehost", "sihost", "taskhostw", "ctfmon", "smartscreen", "securityhealthsystray",
    "msmpeng", "fontdrvhost", "lockapp", "widgets", "systemsettings", "taskmgr", "dllhost", "audiodg",
    # macOS system
    "finder", "dock", "windowserver", "systemuiserver", "loginwindow", "controlcenter", "notificationcenter",
    "spotlight", "launchd", "kernel_task",
}


def _norm(name: str) -> str:
    n = Path(name).name.lower()
    return n[:-4] if n.endswith(".exe") else n


def is_protected(name: str) -> bool:
    n = _norm(name)
    return n in PROTECTED or n.startswith(("kworker", "systemd-", "dbus-", "at-spi", "xdg-", "gvfs"))


def group(procs: list[dict[str, Any]], skip_pids: set[int]) -> list[dict[str, Any]]:
    """procs: {pid, name, rss_mb, title?} → apps grouped by name, biggest first, filtered."""
    apps: dict[str, dict[str, Any]] = {}
    for p in procs:
        if p["pid"] in skip_pids or is_protected(p["name"]):
            continue
        key = _norm(p["name"])
        a = apps.setdefault(key, {"name": key, "label": p.get("label") or p["name"], "pids": [], "rss_mb": 0.0,
                                  "title": None})
        a["pids"].append(p["pid"])
        a["rss_mb"] += p.get("rss_mb") or 0
        a["title"] = a["title"] or p.get("title")
    out = [a for a in apps.values() if a["rss_mb"] >= MIN_MB]
    for a in out:
        a["rss_mb"] = round(a["rss_mb"])
    return sorted(out, key=lambda a: -a["rss_mb"])


# -- per OS -------------------------------------------------------------------------------------

def _linux_procs() -> list[dict[str, Any]]:
    uid = os.getuid()
    out = []
    for d in Path("/proc").iterdir():
        if not d.name.isdigit():
            continue
        try:
            st = (d / "status").read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        fields = dict(line.split(":", 1) for line in st.splitlines() if ":" in line)
        if int(fields.get("Uid", "-1").split()[0]) != uid:
            continue
        rss_kb = int(fields.get("VmRSS", "0 kB").split()[0]) if "VmRSS" in fields else 0
        name = fields.get("Name", "").strip()
        try:  # Name is cut at 15 characters; the executable path has the full name
            exe = os.readlink(d / "exe")
            name = Path(exe).name or name
        except OSError:
            pass
        out.append({"pid": int(d.name), "ppid": int(fields.get("PPid", "0").strip() or 0), "name": name,
                    "rss_mb": rss_kb / 1024})
    return out


def _windows_procs() -> list[dict[str, Any]]:
    """Apps with a window (MainWindowHandle) plus all their same-name processes."""
    ps = ("[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
          "Get-Process | Select-Object Id,ProcessName,WorkingSet64,MainWindowTitle,"
          "@{n='Win';e={$_.MainWindowHandle -ne 0}},@{n='Desc';e={$_.Description}} | ConvertTo-Json -Compress")
    try:
        raw = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True,
                             encoding="utf-8", errors="replace", timeout=30, creationflags=0x08000000).stdout
        data = json.loads(raw or "[]")
    except (OSError, ValueError, subprocess.SubprocessError):
        return []
    data = data if isinstance(data, list) else [data]
    windowed = {d["ProcessName"].lower() for d in data if d.get("Win")}
    return [{"pid": d["Id"], "ppid": 0, "name": d["ProcessName"], "rss_mb": (d.get("WorkingSet64") or 0) / 2**20,
             "title": d.get("MainWindowTitle") or None, "label": d.get("Desc") or d["ProcessName"]}
            for d in data if d["ProcessName"].lower() in windowed]


def _mac_procs() -> list[dict[str, Any]]:
    """Foreground apps (System Events) with memory from ps."""
    try:
        names = subprocess.run(["osascript", "-e", 'tell application "System Events" to get name of '
                                "(processes where background only is false)"],
                               capture_output=True, text=True, timeout=20).stdout
        ps = subprocess.run(["ps", "-axo", "pid=,ppid=,rss=,comm="], capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    fg = {n.strip().lower() for n in names.split(",") if n.strip()}
    out = []
    for line in ps.splitlines():
        parts = line.split(None, 3)
        if len(parts) < 4:
            continue
        comm = parts[3]
        app = next((seg[:-4] for seg in comm.split("/") if seg.endswith(".app")), Path(comm).name)
        if app.lower() in fg:
            out.append({"pid": int(parts[0]), "ppid": int(parts[1]), "name": app, "rss_mb": int(parts[2]) / 1024})
    return out


TERMINALS = {"konsole", "gnome-terminal-server", "kgx", "ptyxis", "kitty", "alacritty", "wezterm-gui", "foot",
             "xterm", "tilix", "terminator", "yakuake", "windowsterminal", "terminal", "iterm2", "tmux", "screen",
             "sshd", "rustdesk", "code", "orca-ide"}


def _skip_pids(procs: list[dict[str, Any]]) -> set[int]:
    """Processes that must stay: this one, its ancestors (not their other children: that would be the
    whole desktop), everything below the app window (its web view), and everything started from a
    terminal or remote session (e.g. a CLI agent or this very benchmark)."""
    by_pid = {p["pid"]: p for p in procs}
    children: dict[int, list[int]] = {}
    for p in procs:
        children.setdefault(p.get("ppid") or 0, []).append(p["pid"])

    def below(root: int) -> set[int]:
        seen, stack = set(), [root]
        while stack:
            for c in children.get(stack.pop(), []):
                if c not in seen:
                    seen.add(c)
                    stack.append(c)
        return seen

    keep = {os.getpid(), os.getppid()} | below(os.getpid()) | below(os.getppid())
    pid = os.getppid()
    while pid and pid in by_pid and pid not in keep - {os.getppid()}:
        keep.add(pid)
        pid = by_pid[pid].get("ppid") or 0
    for p in procs:
        if _norm(p["name"]) in TERMINALS:
            keep |= below(p["pid"])
    return keep


def list_apps() -> list[dict[str, Any]]:
    if sys.platform == "win32":
        procs = _windows_procs()
    elif sys.platform == "darwin":
        procs = _mac_procs()
    else:
        procs = _linux_procs()
    skip = _skip_pids(procs)
    return group(procs, skip)


def close_apps(names: list[str]) -> list[dict[str, Any]]:
    """Ask the named apps to close (never by force). Protected names are refused."""
    wanted = {_norm(n) for n in names}
    apps = {a["name"]: a for a in list_apps()}
    out = []
    for n in sorted(wanted):
        a = apps.get(n)
        if a is None or is_protected(n):
            out.append({"name": n, "ok": False, "reason": "not found or protected"})
            continue
        ok = True
        try:
            if sys.platform == "win32":
                pids = ",".join(str(p) for p in a["pids"])
                subprocess.run(["powershell", "-NoProfile", "-Command",
                                f"Get-Process -Id {pids} -ErrorAction SilentlyContinue | "
                                "ForEach-Object { [void]$_.CloseMainWindow() }"],
                               capture_output=True, timeout=30, creationflags=0x08000000)
            elif sys.platform == "darwin":
                label = a["label"].replace('"', "")
                subprocess.run(["osascript", "-e", f'tell application "{label}" to quit'],
                               capture_output=True, timeout=30)
            else:
                for pid in a["pids"]:
                    try:
                        os.kill(pid, signal.SIGTERM)
                    except ProcessLookupError:
                        pass
        except (OSError, subprocess.SubprocessError) as exc:
            ok = False
            out.append({"name": n, "ok": False, "reason": str(exc)[:120]})
            continue
        out.append({"name": n, "ok": ok, "freed_mb": a["rss_mb"]})
    return out
