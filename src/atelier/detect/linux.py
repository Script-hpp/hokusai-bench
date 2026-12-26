"""Hardware and device state on Linux (/proc, /sys, powerprofilesctl)."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any


def _read(path: str | Path) -> str | None:
    try:
        return Path(path).read_text(encoding="utf-8").strip()
    except OSError:
        return None


def hardware() -> dict[str, Any]:
    cpu = None
    cpuinfo = _read("/proc/cpuinfo") or ""
    m = re.search(r"^model name\s*:\s*(.+)$", cpuinfo, re.M)
    if m:
        cpu = m.group(1).strip()
    mem_kb = None
    m = re.search(r"^MemTotal:\s*(\d+)", _read("/proc/meminfo") or "", re.M)
    if m:
        mem_kb = int(m.group(1))
    gpus = []
    for card in sorted(Path("/sys/class/drm").glob("card[0-9]")):
        dev = card / "device"
        vendor = _read(dev / "vendor")
        total = _read(dev / "mem_info_vram_total")  # amdgpu only
        gpus.append({
            "card": card.name,
            "vendor": {"0x8086": "Intel", "0x10de": "NVIDIA", "0x1002": "AMD"}.get(vendor or "", vendor),
            "driver": Path(dev / "driver").resolve().name if os.path.exists(dev / "driver") else None,
            "vram_total_mb": int(total) // 2**20 if total and total.isdigit() else None,
        })
    return {
        "device_model": _read("/sys/devices/virtual/dmi/id/product_name"),
        "vendor": _read("/sys/devices/virtual/dmi/id/sys_vendor"),
        "cpu": cpu,
        "cpu_threads": cpuinfo.count("processor\t:") or None,
        "ram_gb": round(mem_kb / 2**20, 1) if mem_kb else None,
        "gpus_sysfs": gpus,
    }


def dedicated_gpus() -> list[dict[str, Any]]:
    """GPUs with their own VRAM that sysfs reports (amdgpu). NVIDIA comes from nvidia-smi."""
    out = []
    for card in sorted(Path("/sys/class/drm").glob("card[0-9]")):
        dev = card / "device"
        total, used = _read(dev / "mem_info_vram_total"), _read(dev / "mem_info_vram_used")
        if not (total and total.isdigit()) or int(total) < 2 * 2**30:  # APUs: small carve-out only
            continue
        name = _read(dev / "product_name") or "AMD GPU"
        free = int(total) - int(used) if used and used.isdigit() else None
        out.append({"name": name, "vram_total_mb": int(total) // 2**20,
                    "vram_free_mb": free // 2**20 if free is not None else None})
    return out


def _meminfo_mb(key: str) -> int | None:
    m = re.search(rf"^{key}:\s*(\d+)", _read("/proc/meminfo") or "", re.M)
    return int(m.group(1)) // 1024 if m else None


# Memory the kernel lists nowhere else (drivers, firmware buffers, zram) on an idle PC.
_UNLISTED_BASELINE_MB = 2048


def gpu_pool_mb(meminfo: str | None = None) -> int:
    """Pages a TTM graphics driver (xe, amdgpu, radeon, nouveau) keeps in its pool after a GPU program ends.

    The kernel hands them back under memory pressure, but MemAvailable does not count them:
    after llama-bench on a shared-memory GPU, MemAvailable can be 10 GB too low.
    Newer kernels report the pool as GPUReclaim, apart from GPUActive (buffers in use, e.g. a model
    another program has loaded). Older kernels: estimate from memory in no /proc/meminfo bucket, minus
    a fixed baseline. That estimate cannot tell the pool from buffers in use.
    """
    if meminfo is None:
        if not os.path.exists("/sys/module/ttm"):  # not Path.exists(): it raises in a sandbox that hides /sys/module
            return 0
        meminfo = _read("/proc/meminfo") or ""
    v = {k: int(n) for k, n in re.findall(r"^(\w+):\s*(\d+)", meminfo, re.M)}
    if "MemTotal" not in v:
        return 0
    if "GPUReclaim" in v:
        return v["GPUReclaim"] // 1024
    listed = sum(v.get(k, 0) for k in ("MemFree", "Active", "Inactive", "Unevictable", "Slab",
                                        "KernelStack", "PageTables", "SecPageTables", "Percpu"))
    return max(0, (v["MemTotal"] - listed) // 1024 - _UNLISTED_BASELINE_MB)


def mem_available_mb() -> int | None:
    avail = _meminfo_mb("MemAvailable")
    return avail + gpu_pool_mb() if avail is not None else None


def memory_parts() -> dict[str, int] | None:
    """MB per kind, for watching a model load (loading.py). None without a driver pool the kernel reports."""
    v = {k: int(n) // 1024 for k, n in re.findall(r"^(\w+):\s*(\d+)", _read("/proc/meminfo") or "", re.M)}
    if "GPUReclaim" not in v:
        return None
    return {"free": v["MemFree"], "available": v["MemAvailable"], "shared": v["Shmem"], "swap_free": v["SwapFree"],
            "gpu": v["GPUActive"], "pool": v["GPUReclaim"]}


def mem_total_mb() -> int | None:
    return _meminfo_mb("MemTotal")


def power() -> dict[str, Any]:
    on_ac = None
    battery = None
    for supply in Path("/sys/class/power_supply").glob("*"):
        kind = _read(supply / "type")
        if kind == "Mains":
            online = _read(supply / "online")
            if online is not None:
                on_ac = (on_ac or False) or online == "1"
        elif kind == "Battery":
            battery = {
                "capacity_percent": _read(supply / "capacity"),
                "status": _read(supply / "status"),
            }
    profile = None
    if shutil.which("powerprofilesctl"):
        try:
            profile = subprocess.run(["powerprofilesctl", "get"], capture_output=True, text=True,
                                     timeout=5).stdout.strip() or None
        except (OSError, subprocess.SubprocessError):
            pass
    if profile is None and shutil.which("tuned-adm"):
        try:
            out = subprocess.run(["tuned-adm", "active"], capture_output=True, text=True, timeout=5).stdout
            profile = out.split(":", 1)[-1].strip() or None
        except (OSError, subprocess.SubprocessError):
            pass
    return {"on_ac_power": on_ac, "battery": battery, "power_profile": profile}


def _cpu_times() -> tuple[int, int]:
    first = (_read("/proc/stat") or "cpu 0 0 0 0").splitlines()[0].split()[1:]
    values = [int(v) for v in first]
    idle = values[3] + (values[4] if len(values) > 4 else 0)
    return sum(values), idle


def _net_bytes() -> int:
    total = 0
    for line in (_read("/proc/net/dev") or "").splitlines()[2:]:
        name, _, rest = line.partition(":")
        if name.strip() == "lo" or not rest:
            continue
        total += int(rest.split()[0])  # received bytes
    return total


def core_times() -> list[tuple[int, int]]:
    """(total, idle) for every logical CPU since the start of the PC."""
    out = []
    for ln in (_read("/proc/stat") or "").splitlines():
        if ln.startswith("cpu") and ln[3:4].isdigit():
            v = [int(n) for n in ln.split()[1:9]]
            out.append((sum(v), v[3] + v[4]))
    return out


def load_sample(seconds: float = 1.0) -> dict[str, Any]:
    """Measure background CPU load and network download rate over a short window."""
    t1, i1 = _cpu_times()
    n1 = _net_bytes()
    time.sleep(seconds)
    t2, i2 = _cpu_times()
    n2 = _net_bytes()
    busy = 100.0 * (1 - (i2 - i1) / max(1, t2 - t1))
    return {
        "cpu_busy_percent": round(busy, 1),
        "net_rx_mbit": round((n2 - n1) * 8 / seconds / 1e6, 2),
    }


def energy_uj() -> int | None:
    """Package energy counter (RAPL), if readable without root."""
    value = _read("/sys/class/powercap/intel-rapl:0/energy_uj")
    return int(value) if value and value.isdigit() else None


def battery_energy_wh() -> float | None:
    for supply in Path("/sys/class/power_supply").glob("BAT*"):
        now = _read(supply / "energy_now")
        if now and now.isdigit():
            return int(now) / 1e6
        charge = _read(supply / "charge_now")
        volt = _read(supply / "voltage_now")
        if charge and volt and charge.isdigit() and volt.isdigit():
            return int(charge) * int(volt) / 1e12
    return None


def _cpu_list(text: str | None) -> set[int]:
    """'0-3,8,10-11' -> {0, 1, 2, 3, 8, 10, 11}."""
    out: set[int] = set()
    for part in (text or "").split(","):
        a, _, b = part.strip().partition("-")
        if a.isdigit():
            out.update(range(int(a), int(b) + 1) if b.isdigit() else [int(a)])
    return out


def cpu_cores(root: str | Path = "/sys/devices") -> dict[str, int | None]:
    """Logical CPUs, physical cores and performance cores (Intel hybrid: /sys/devices/cpu_core)."""
    root = Path(root)
    cores: dict[str, set[int]] = {}
    for topo in sorted(root.glob("system/cpu/cpu[0-9]*/topology")):
        sib = _read(topo / "core_cpus_list") or _read(topo / "thread_siblings_list")
        cpu = int(topo.parent.name[3:])
        cores.setdefault(sib or str(cpu), set()).add(cpu)
    logical = sum(len(c) for c in cores.values()) or None
    perf = None
    p_cpus = _cpu_list(_read(root / "cpu_core" / "cpus"))
    if p_cpus and _read(root / "cpu_atom" / "cpus"):  # hybrid: count cores, not SMT threads
        perf = sum(1 for c in cores.values() if c & p_cpus) or None
    return {"logical": logical, "physical": len(cores) or None, "performance": perf}
