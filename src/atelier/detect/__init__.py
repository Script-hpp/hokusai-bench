"""`bench detect`: hardware, runtimes, servers, models, agents and tools."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable

import httpx

from atelier.config import expand
from atelier.detect import gguf

if sys.platform.startswith("linux"):
    from atelier.detect import linux as system
elif sys.platform == "win32":
    from atelier.detect import windows as system
elif sys.platform == "darwin":
    from atelier.detect import macos as system
else:
    from atelier.detect import other_os as system

AGENTS = {
    # name: (binary, headless command hint)
    "claude-code": ("claude", "claude -p"),
    "codex": ("codex", "codex exec"),
    "gemini-cli": ("gemini", "gemini -p"),
    "opencode": ("opencode", "opencode run"),
    "goose": ("goose", "goose run"),
}

DEVICE_RE = re.compile(r"^\s*([A-Za-z]+)(\d+):\s*(.+?)\s*\((\d+) MiB, (\d+) MiB free\)", re.M)


def _run(cmd: list[str], timeout: float = 15) -> str:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout)
        return (p.stdout or "") + (p.stderr or "")
    except (OSError, subprocess.SubprocessError):
        return ""


def find_binary(name: str, dirs: list[str]) -> str | None:
    exe = name + (".exe" if sys.platform == "win32" else "")
    for d in dirs:
        cand = expand(d) / exe
        if os.path.isfile(cand):
            return str(cand)
    return shutil.which(name)


def llama_cpp(cfg: dict) -> dict[str, Any] | None:
    from atelier import llamacpp

    # The pinned build that Hokusai downloads comes first: same build on every PC.
    managed = [] if cfg["paths"].get("prefer_own_llama_cpp") else llamacpp.managed_bin_dirs()
    dirs = managed + list(cfg["paths"]["llama_cpp_dirs"])
    server = find_binary("llama-server", dirs)
    bench = find_binary("llama-bench", dirs)
    if not server and not bench:
        return None
    exe = server or bench
    version_out = _run([exe, "--version"])
    # Downloaded build linked against a library this system lacks (e.g. libssl.so.3 on newer distros).
    missing = re.search(r"error while loading shared libraries: (\S+?):", version_out)
    if missing and any(exe.startswith(d) for d in managed) and llamacpp.repair_libs(Path(exe).parent):
        version_out = _run([exe, "--version"])  # bundled OpenSSL copied next to the binaries: try again
        missing = re.search(r"error while loading shared libraries: (\S+?):", version_out)
    commit = re.search(r"commit ([0-9a-f]+)", version_out)
    version = re.search(r"version:\s*(\S+)", version_out)
    devices = []
    lister = find_binary("llama-cli", dirs) or server
    listing = _run([lister, "--list-devices"], timeout=30) if lister else ""
    if lister:
        for m in DEVICE_RE.finditer(listing):
            devices.append({
                "backend": m.group(1), "index": int(m.group(2)), "name": m.group(3),
                "memory_total_mb": int(m.group(4)), "memory_free_mb": int(m.group(5)),
            })
    return {
        "server": server,
        "bench": bench,
        "managed": bool(server and any(server.startswith(d) for d in managed)),
        "commit": commit.group(1) if commit else None,
        "version": version.group(1) if version else None,
        "backend": devices[0]["backend"] if devices else "CPU",
        "devices": devices,
        # Shared-memory Intel GPU with the Mesa ANV driver: GPU heap capped at 75 % of RAM by default.
        "anv_uma": _is_anv_uma(devices),
        "missing_lib": missing.group(1) if missing else None,
    }


def _is_anv_uma(devices: list[dict[str, Any]]) -> bool:
    """Integrated Intel GPU on Linux/Mesa: Vulkan reports about 75 % of system RAM as its memory."""
    if not devices or not sys.platform.startswith("linux"):
        return False
    d = devices[0]
    total = system.mem_total_mb()
    if d["backend"] != "Vulkan" or "intel" not in d["name"].lower() or not total:
        return False
    return 0.70 <= d["memory_total_mb"] / total <= 0.80


def nvidia_gpus() -> list[dict[str, Any]]:
    """NVIDIA cards via nvidia-smi (Linux and Windows), with total and free VRAM."""
    exe = shutil.which("nvidia-smi")
    if not exe:
        return []
    out = _run([exe, "--query-gpu=name,memory.total,memory.free", "--format=csv,noheader,nounits"], timeout=10)
    gpus = []
    for line in out.splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) == 3 and parts[1].isdigit():
            gpus.append({"name": parts[0], "vram_total_mb": int(parts[1]),
                         "vram_free_mb": int(parts[2]) if parts[2].isdigit() else None})
    return gpus


def memory() -> dict[str, Any]:
    """RAM and VRAM of this PC, fast (no llama.cpp call).

    unified = True when no GPU has its own VRAM: the GPU (integrated, Apple Silicon) uses system RAM.
    """
    gpus = nvidia_gpus()
    if not gpus:
        try:
            gpus = system.dedicated_gpus()
        except Exception:  # noqa: BLE001  never let a driver quirk break detection
            gpus = []
    return {
        "ram_total_mb": system.mem_total_mb(),
        "ram_available_mb": system.mem_available_mb(),
        "gpus": gpus,
        "unified": not gpus,
    }


def gpu_free_mb(cfg: dict) -> int | None:
    info = llama_cpp(cfg)
    if info and info["devices"]:
        return info["devices"][0]["memory_free_mb"]
    return None


def other_runtimes() -> dict[str, Any]:
    out: dict[str, Any] = {}
    for name, binary in (("ollama", "ollama"), ("lmstudio", "lms"), ("vllm", "vllm")):
        path = shutil.which(binary)
        if path:
            ver = _run([path, "--version"], timeout=10).strip().splitlines()
            out[name] = {"path": path, "version": ver[-1] if ver else None}
    if "lmstudio" not in out and os.path.isdir(Path.home() / ".lmstudio"):
        out["lmstudio"] = {"path": None, "version": None}
    return out


def probe_servers(cfg: dict) -> list[dict[str, Any]]:
    """Find OpenAI-compatible endpoints on localhost. Other HTTP services are ignored."""
    ports = dict(cfg["ports"]["known"])
    for p in cfg["ports"].get("extra", []):
        ports.setdefault(f"port-{p}", int(p))
    found = []
    with httpx.Client(timeout=1.5, trust_env=False) as http:  # localhost never goes through a proxy
        for kind, port in ports.items():
            base = f"http://127.0.0.1:{port}"
            try:
                r = http.get(f"{base}/v1/models")
                data = r.json() if r.status_code == 200 else None
            except (httpx.HTTPError, ValueError):
                continue
            if not isinstance(data, dict) or "data" not in data:
                continue
            ids = [m.get("id") for m in (data["data"] or []) if isinstance(m, dict)]
            found.append({"kind": kind, "base_url": base, "port": port, "models": ids})
    return found


def agents(offline: bool) -> dict[str, Any]:
    if offline:
        return {"skipped": "Offline-Modus"}
    out = {}
    for name, (binary, headless) in AGENTS.items():
        path = shutil.which(binary)
        if not path:
            continue
        ver = _run([path, "--version"], timeout=10).strip().splitlines()
        out[name] = {"version": ver[0] if ver else None, "headless": headless, "mcp": True,
                     "status": "erkannt (Adapter folgt in M4)"}
    return out


def tools() -> dict[str, Any]:
    out: dict[str, Any] = {"canvas": {"version": "builtin"}}
    blender = shutil.which("blender")
    if blender:
        ver = _run([blender, "--version"], timeout=20).strip().splitlines()
        out["blender"] = {"version": ver[0] if ver else None}
    return out


def device_hash(hw: dict, llama: dict | None) -> str:
    key = {
        "model": hw.get("device_model"), "cpu": hw.get("cpu"), "ram": hw.get("ram_gb"),
        "gpus": [(d["name"], d["memory_total_mb"]) for d in (llama or {}).get("devices", [])],
    }
    return hashlib.sha256(json.dumps(key, sort_keys=True).encode()).hexdigest()[:12]


def model_dirs(cfg: dict) -> list[Path]:
    dirs = [expand(d) for d in cfg["paths"]["model_dirs"]]
    download = cfg["paths"].get("download_dir")
    if download and expand(download) not in dirs:
        dirs.insert(0, expand(download))
    return dirs


def detect(cfg: dict, offline: bool = False) -> dict[str, Any]:
    from atelier import llamacpp

    t0 = time.perf_counter()
    failed: dict[str, str] = {}

    def part(name: str, look: Callable[[], Any], empty: Any) -> Any:
        """One part that fails (sandbox, odd driver) must not take the whole profile with it."""
        try:
            return look()
        except Exception as exc:  # noqa: BLE001
            failed[name] = type(exc).__name__  # the text may hold paths, and the profile is exported
            print(f"detect, {name}: {type(exc).__name__}: {exc}", file=sys.stderr)
            return empty

    hw = part("hardware", system.hardware, {})
    llama = part("llama_cpp", lambda: llama_cpp(cfg), None)
    extra = [expand(d) for d in cfg["paths"].get("ollama_dirs") or []]
    # Offline: no `ollama` subprocess (it talks to its local server, but stay strict).
    models, problems = part("models", lambda: gguf.find_models(model_dirs(cfg), gguf.ollama_dirs(extra),
                                                                ollama_cli=not offline), ([], []))
    profile = {
        "memory": part("memory", memory, {"ram_total_mb": None, "ram_available_mb": None, "gpus": [], "unified": True}),
        "schema": 1,
        "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "os": {"system": platform.system(), "release": platform.release(),
               "python": platform.python_version()},
        "hardware": hw,
        "power": part("power", system.power, {"on_ac_power": None, "battery": None, "power_profile": None}),
        "load": part("load", lambda: system.load_sample(1.0), {"cpu_busy_percent": None, "net_rx_mbit": None}),
        "llama_cpp": llama,
        "runtimes": part("runtimes", other_runtimes, {}),
        "servers": part("servers", lambda: probe_servers(cfg), []),
        "models": [{**m.to_dict(), "blocked": llamacpp.blocked(m.foreign_type, cfg)} for m in models],
        "model_problems": problems,
        "agents": part("agents", lambda: agents(offline), {}),
        "tools": part("tools", tools, {}),
        "offline": offline,
    }
    if failed:  # named, so that missing values are not taken for measured ones
        profile["failed_parts"] = failed
    profile["device_profile_hash"] = device_hash(hw, llama)
    profile["detect_seconds"] = round(time.perf_counter() - t0, 1)
    return profile


def state_snapshot(cfg: dict) -> dict[str, Any]:
    """Device state right before a measurement."""
    snap = {"time": time.strftime("%Y-%m-%dT%H:%M:%S"), **system.power(), **system.load_sample(1.0)}
    snap["gpu_free_mb"] = gpu_free_mb(cfg)
    snap["ram_available_mb"] = system.mem_available_mb()
    warn = cfg["warnings"]
    notes = []
    if snap["on_ac_power"] is False:
        notes.append("Akkubetrieb: Messung nicht vergleichbar")
    if (snap.get("cpu_busy_percent") or 0) > warn["cpu_busy_percent"]:
        notes.append(f"Hohe CPU-Last im Hintergrund ({snap['cpu_busy_percent']} %)")
    if (snap.get("net_rx_mbit") or 0) > warn["net_busy_mbit"]:
        notes.append(f"Laufender Download im Hintergrund ({snap['net_rx_mbit']} Mbit/s)")
    profile = (snap.get("power_profile") or "").lower()
    if profile and profile not in ("performance", "throughput-performance", "latency-performance"):
        notes.append(f"Energieprofil '{snap['power_profile']}': Tempo-Werte können niedriger ausfallen "
                     "(für volle Messungen 'performance' wählen)")
    snap["warnings"] = notes
    snap["comparable"] = snap["on_ac_power"] is not False
    return snap
