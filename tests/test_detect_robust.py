"""Detection inside a sandbox or behind a proxy: a part may be missing, the profile must still come."""

import sys

import pytest

from atelier import detect as det
from atelier.client import ChatClient
from atelier.config import DEFAULTS, load_config
from atelier.detect import linux


def _quiet(monkeypatch):
    monkeypatch.setattr(det, "llama_cpp", lambda cfg: None)
    monkeypatch.setattr(det.gguf, "find_models", lambda *a, **k: ([], []))
    monkeypatch.setattr(det.system, "load_sample", lambda s=1.0: {"cpu_busy_percent": 0.0, "net_rx_mbit": 0.0})


def _denied(*a, **k):
    raise PermissionError(13, "Permission denied", "/home/someone/secret")


def test_hidden_sys_module(monkeypatch):
    # firejail hides /sys/module: before Python 3.14 Path.exists() raises PermissionError there
    monkeypatch.setattr(linux.Path, "stat", _denied)
    monkeypatch.setattr(linux.os, "stat", _denied)
    assert linux.gpu_pool_mb() == 0


def test_one_part_fails(monkeypatch):
    _quiet(monkeypatch)
    monkeypatch.setattr(det, "memory", _denied)
    p = det.detect(DEFAULTS, offline=True)
    assert p["failed_parts"] == {"memory": "PermissionError"}
    assert p["memory"]["ram_total_mb"] is None and p["hardware"] is not None
    assert "someone" not in str(p["failed_parts"])


def test_proxy_settings_do_not_matter_for_localhost(monkeypatch):
    monkeypatch.setenv("ALL_PROXY", "socks5://127.0.0.1:9")
    monkeypatch.setenv("SSL_CERT_FILE", "/nope")
    assert det.probe_servers({"ports": {"known": {"x": 9}}}) == []
    ChatClient("http://127.0.0.1:9").close()


@pytest.mark.skipif(sys.platform == "win32", reason="chmod")
def test_config_folder_without_access(tmp_path, monkeypatch, capsys):
    from atelier import config

    monkeypatch.setattr(config, "config_paths", lambda: [tmp_path / "bench.toml"])
    monkeypatch.setattr(config.Path, "is_file", _denied)
    assert load_config()["paths"] == DEFAULTS["paths"]
    assert "Permission denied" in capsys.readouterr().err
    with pytest.raises(PermissionError):
        load_config(str(tmp_path / "bench.toml"))
