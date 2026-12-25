"""OS modules: parsers run on every system, Windows/macOS calls must fail soft elsewhere."""

import subprocess

import pytest

from atelier.detect import macos, windows

VM_STAT = """Mach Virtual Memory Statistics: (page size of 16384 bytes)
Pages free:                               10000.
Pages active:                            200000.
Pages inactive:                           50000.
Pages speculative:                         5000.
Pages purgeable:                           1000.
"""


def test_vm_stat_available():
    assert macos.parse_vm_stat(VM_STAT) == (10000 + 50000 + 5000 + 1000) * 16384 // 2**20
    assert macos.parse_vm_stat("") is None


def test_pmset():
    ac = macos.parse_pmset("Now drawing from 'AC Power'\n -InternalBattery-0 (id=1)\t87%; charging; 0:40 remaining")
    assert ac["on_ac_power"] is True and ac["battery"] == {"capacity_percent": "87", "status": "charging"}
    bat = macos.parse_pmset("Now drawing from 'Battery Power'\n -InternalBattery-0\t55%; discharging; 3:10")
    assert bat["on_ac_power"] is False
    assert macos.parse_pmset("")["on_ac_power"] is None


def test_windows_module_fails_soft_elsewhere(monkeypatch):
    import sys
    if sys.platform == "win32":
        assert windows.mem_total_mb()
        return
    assert windows.mem_total_mb() is None and windows.mem_available_mb() is None
    assert windows.power()["on_ac_power"] is None
    assert windows.gpus() == [] and windows.dedicated_gpus() == []
    assert windows._vendor("NVIDIA GeForce RTX 4070") == "NVIDIA"
    assert windows._vendor("Intel(R) Arc(TM) Graphics") == "Intel"


def test_apps_group_and_protect():
    from atelier import apps
    procs = [{"pid": 1, "name": "chrome", "rss_mb": 900}, {"pid": 2, "name": "chrome", "rss_mb": 400},
             {"pid": 3, "name": "explorer.exe", "rss_mb": 300}, {"pid": 4, "name": "RustDesk.exe", "rss_mb": 200},
             {"pid": 5, "name": "tiny", "rss_mb": 20}, {"pid": 6, "name": "Spotify.exe", "rss_mb": 350},
             {"pid": 7, "name": "msedgewebview2.exe", "rss_mb": 500}]
    got = apps.group(procs, skip_pids={6})
    assert [a["name"] for a in got] == ["chrome"] and got[0]["rss_mb"] == 1300 and got[0]["pids"] == [1, 2]
    assert apps.is_protected("RustDesk.exe") and apps.is_protected("systemd-journald")
    assert apps.close_apps(["explorer"])[0]["ok"] is False  # protected: refused


def test_linux_gpu_pool_counts_unlisted_memory():
    from atelier.detect import linux

    # 32 GB total, 15 GB listed in buckets: 17 GB unlisted, 2 GB baseline -> 15 GB in the driver pool.
    meminfo = ("MemTotal: 32768000 kB\nMemFree: 4096000 kB\nActive: 6144000 kB\nInactive: 4096000 kB\n"
               "Unevictable: 0 kB\nSlab: 1024000 kB\nKernelStack: 0 kB\nPageTables: 0 kB\n")
    assert linux.gpu_pool_mb(meminfo) == (32768000 - 15360000) // 1024 - 2048
    # Everything listed: no pool, never negative.
    assert linux.gpu_pool_mb("MemTotal: 1000 kB\nMemFree: 1000 kB\n") == 0
    assert linux.gpu_pool_mb("") == 0
    # Newer kernel, real values while a 17 GB model was loaded: buffers in use are not free memory.
    assert linux.gpu_pool_mb(meminfo + "GPUActive: 21052072 kB\nGPUReclaim: 164980 kB\n") == 161


@pytest.mark.parametrize(("stdout", "expected"), [
    ("Power Scheme GUID: 381b4222-f694-41f0-9685-ff5bb260df2e  (Balanced)\n", "balanced"),
    ("Energieschema-GUID: 8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c  (Höchstleistung)\r\n", "performance"),
    ("GUID: 12345678-1234-1234-1234-123456789abc  (Test (AC))", "Test (AC)"),
    ("GUID: 12345678-1234-1234-1234-123456789abc", None),
    ("Unexpected (not a power scheme)", None),
    ("", None),
])
def test_windows_power_profile_localized(monkeypatch, stdout, expected):
    def run(cmd, **kwargs):
        assert cmd == ["powercfg", "/getactivescheme"]
        assert kwargs["timeout"] == 5
        return subprocess.CompletedProcess(cmd, 0, stdout=stdout)
    monkeypatch.setattr(windows.subprocess, "run", run)
    assert windows._active_scheme() == expected


def test_windows_power_profile_nonzero(monkeypatch):
    def run(cmd, **kwargs):
        return subprocess.CompletedProcess(cmd, 1, stdout="GUID: 12345678-1234-1234-1234-123456789abc (Balanced)")
    monkeypatch.setattr(windows.subprocess, "run", run)
    assert windows._active_scheme() is None


@pytest.mark.parametrize("error", [OSError(), subprocess.TimeoutExpired(["powercfg"], 5)])
def test_windows_power_profile_command_failure(monkeypatch, error):
    def run(*args, **kwargs):
        raise error
    monkeypatch.setattr(windows.subprocess, "run", run)
    assert windows._active_scheme() is None
