"""Hardware and device state on Windows, standard library only (ctypes, winreg).

Memory and power come from the Win32 API, CPU, device and graphics cards from the registry.
Every function returns None instead of failing, so detection never breaks on an odd system.
"""

from __future__ import annotations

import ctypes
import os
import re
import subprocess
import time
from typing import Any

try:
    import winreg
except ImportError:  # imported on other systems only by tests
    winreg = None  # type: ignore[assignment]

GPU_CLASS = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
# Integrated GPUs report a small reserved area as "dedicated" memory; below this it is shared RAM.
DEDICATED_MIN_MB = 2048


class _MemStatus(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


class _PowerStatus(ctypes.Structure):
    _fields_ = [
        ("ACLineStatus", ctypes.c_ubyte), ("BatteryFlag", ctypes.c_ubyte),
        ("BatteryLifePercent", ctypes.c_ubyte), ("SystemStatusFlag", ctypes.c_ubyte),
        ("BatteryLifeTime", ctypes.c_ulong), ("BatteryFullLifeTime", ctypes.c_ulong),
    ]


def _mem() -> _MemStatus | None:
    try:
        st = _MemStatus()
        st.dwLength = ctypes.sizeof(_MemStatus)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):  # type: ignore[attr-defined]
            return st
    except (AttributeError, OSError):
        pass
    return None


def _reg(path: str, name: str) -> Any:
    if winreg is None:
        return None
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as key:
            return winreg.QueryValueEx(key, name)[0]
    except OSError:
        return None


def _vendor(name: str) -> str | None:
    low = name.lower()
    for word, vendor in (("nvidia", "NVIDIA"), ("geforce", "NVIDIA"), ("radeon", "AMD"), ("amd", "AMD"),
                         ("intel", "Intel"), ("arc", "Intel")):
        if word in low:
            return vendor
    return None


def gpus() -> list[dict[str, Any]]:
    """Graphics cards from the registry with their dedicated memory (if the driver reports it)."""
    out: list[dict[str, Any]] = []
    for i in range(16):
        path = rf"{GPU_CLASS}\{i:04d}"
        name = _reg(path, "DriverDesc")
        if not name:
            continue
        mem = _reg(path, "HardwareInformation.qwMemorySize") or _reg(path, "HardwareInformation.MemorySize")
        if isinstance(mem, bytes):
            mem = int.from_bytes(mem, "little")
        vram = int(mem) // 2**20 if isinstance(mem, int) and mem > 0 else None
        out.append({"card": f"{i:04d}", "name": str(name), "vendor": _vendor(str(name)), "vram_total_mb": vram})
    return out


def hardware() -> dict[str, Any]:
    cpu_key = r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
    bios = r"HARDWARE\DESCRIPTION\System\BIOS"
    total = mem_total_mb()
    return {
        "device_model": _reg(bios, "SystemProductName"),
        "vendor": _reg(bios, "SystemManufacturer"),
        "cpu": (_reg(cpu_key, "ProcessorNameString") or "").strip() or None,
        "cpu_threads": os.cpu_count(),
        "ram_gb": round(total / 1024, 1) if total else None,
        "gpus_sysfs": gpus(),
    }


def dedicated_gpus() -> list[dict[str, Any]]:
    return [{"name": g["name"], "vram_total_mb": g["vram_total_mb"], "vram_free_mb": None}
            for g in gpus() if (g["vram_total_mb"] or 0) >= DEDICATED_MIN_MB]


def mem_available_mb() -> int | None:
    st = _mem()
    return st.ullAvailPhys // 2**20 if st else None


def mem_total_mb() -> int | None:
    st = _mem()
    return st.ullTotalPhys // 2**20 if st else None


# Windows translates the name of a power scheme, its GUID stays the same.
_SCHEMES = {
    "381b4222-f694-41f0-9685-ff5bb260df2e": "balanced",
    "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c": "performance",
    "a1841308-3541-4fab-bc81-f71556f20b4a": "power-saver",
}


def power_scheme(text: str) -> str | None:
    """The active scheme from the output of `powercfg /getactivescheme`. A scheme of the user keeps its own name."""
    m = re.search(r"([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})(?:\s*\((.*)\))?", text, re.I)
    return (_SCHEMES.get(m[1].lower()) or m[2] or None) if m else None


def _active_scheme() -> str | None:
    try:
        # powercfg writes in the OEM code page; any other one breaks the umlauts in a scheme's own name.
        result = subprocess.run(["powercfg", "/getactivescheme"], capture_output=True, text=True,
                                encoding="oem", errors="replace", timeout=5,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError, LookupError):  # LookupError: no "oem" outside Windows
        return None
    return power_scheme(result.stdout or "") if result.returncode == 0 else None


def power() -> dict[str, Any]:
    profile = _active_scheme()
    try:
        st = _PowerStatus()
        if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(st)):  # type: ignore[attr-defined]
            on_ac = {0: False, 1: True}.get(st.ACLineStatus)
            battery = None
            if st.BatteryFlag != 128 and st.BatteryLifePercent != 255:  # 128 = no battery
                battery = {"capacity_percent": str(st.BatteryLifePercent), "status": None}
            return {"on_ac_power": on_ac, "battery": battery, "power_profile": profile}
    except (AttributeError, OSError):
        pass
    return {"on_ac_power": None, "battery": None, "power_profile": profile}


def _cpu_times() -> tuple[int, int] | None:
    idle, kernel, user = (ctypes.c_ulonglong() for _ in range(3))
    try:
        if ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel),  # type: ignore[attr-defined]
                                                 ctypes.byref(user)):
            return kernel.value + user.value, idle.value  # kernel time includes idle time
    except (AttributeError, OSError):
        pass
    return None


def core_times() -> list[tuple[int, int]]:
    """(total, idle), here one value for all CPUs together."""
    t = _cpu_times()
    return [t] if t else []


def load_sample(seconds: float = 1.0) -> dict[str, Any]:
    a = _cpu_times()
    time.sleep(seconds)
    b = _cpu_times()
    busy = None
    if a and b and b[0] > a[0]:
        busy = round(100.0 * (1 - (b[1] - a[1]) / (b[0] - a[0])), 1)
    return {"cpu_busy_percent": busy, "net_rx_mbit": None}


def energy_uj() -> int | None:
    return None


def battery_energy_wh() -> float | None:
    return None


def cpu_cores() -> dict[str, int | None]:
    """Logical CPUs, physical cores and performance cores (GetLogicalProcessorInformationEx).

    Each RelationProcessorCore record is one physical core; its EfficiencyClass is higher on
    performance cores of hybrid CPUs (all equal on other CPUs).
    """
    out: dict[str, int | None] = {"logical": os.cpu_count(), "physical": None, "performance": None}
    try:
        k32 = ctypes.WinDLL("kernel32")  # type: ignore[attr-defined]
        size = ctypes.c_ulong(0)
        k32.GetLogicalProcessorInformationEx(0, None, ctypes.byref(size))  # RelationProcessorCore = 0
        buf = ctypes.create_string_buffer(size.value)
        if not size.value or not k32.GetLogicalProcessorInformationEx(0, buf, ctypes.byref(size)):
            return out
        raw = buf.raw[:size.value]
        classes: list[int] = []
        pos = 0
        while pos + 10 <= len(raw):
            rel = int.from_bytes(raw[pos:pos + 4], "little")
            rec = int.from_bytes(raw[pos + 4:pos + 8], "little")
            if rec <= 0:
                break
            if rel == 0:
                classes.append(raw[pos + 9])  # Flags at +8, EfficiencyClass at +9
            pos += rec
        if classes:
            out["physical"] = len(classes)
            top = max(classes)
            if min(classes) != top:
                out["performance"] = classes.count(top)
    except (AttributeError, OSError, ValueError):
        pass
    return out
