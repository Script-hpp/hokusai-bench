"""Updates: only newer versions, only files with the right checksum. Without the network."""

import hashlib
import json
import sys
import time

import httpx
import pytest

from atelier import update as U


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(U, "data_dir", lambda: tmp_path)
    monkeypatch.setattr(U, "kind", lambda: "AppImage")
    monkeypatch.setattr(U, "__version__", "1.9.0")
    return tmp_path


def release(version, data=b"new app", sha=None, files=U.FILES[0]):
    name = f"Hokusai.Bench_{version}_amd64.AppImage"
    return {"version": version, "url": "u", "files": [{"name": name, "url": f"{files}v{version}/{name}", "size": len(data), "sha256": sha or hashlib.sha256(data).hexdigest()}]}


def test_once_a_day_and_only_newer(home, monkeypatch):
    asked = []
    monkeypatch.setattr(U, "ask", lambda: asked.append(1) or release("1.10.0"))
    assert U.latest({})["new"] and U.latest({})["new"] and len(asked) == 1  # 1.10 is newer than 1.9
    U.latest({}, now=True)
    assert len(asked) == 2
    (home / "update.json").write_text(json.dumps({"at": time.time() - 2 * U.DAY, "version": "1.9.0"}))
    assert not U.latest({"updates": {"check": False}})["new"] and len(asked) == 2
    monkeypatch.setattr(U, "kind", lambda: "source")
    assert not U.latest({}, now=True)["new"]
    assert not U.number("1.0.0-beta") and U.number("v2.0.1") == (2, 0, 1)


@pytest.mark.skipif(sys.platform == "win32", reason="AppImage is for Linux")
def test_replaces_the_app_only_with_the_right_file(home, monkeypatch):
    app = home / "Hokusai.AppImage"
    app.write_bytes(b"old app")
    monkeypatch.setenv("APPIMAGE", str(app))
    monkeypatch.setattr(httpx, "stream", lambda m, u, **k: httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, content=b"new app"))).stream(m, u))
    monkeypatch.setattr(U, "ask", lambda: release("2.0.0", sha="0" * 64))
    with pytest.raises(U.UpdateError):
        U.install()
    assert app.read_bytes() == b"old app" and not list((home / "updates").iterdir())
    monkeypatch.setattr(U, "ask", lambda: release("2.0.0"))
    assert "2.0.0" in U.install() and app.read_bytes() == b"new app" and app.stat().st_mode & 0o100
    app.write_bytes(b"old app")
    monkeypatch.setattr(U, "ask", lambda: release("2.0.0", files="https://github.com/Script-hpp/hokusai/releases/download/"))
    assert "2.0.0" in U.install() and app.read_bytes() == b"new app"  # after the repository has its new name
    bad = release("2.0.0")
    monkeypatch.setattr(U, "ask", lambda: bad)
    for url in ("https://example.org/x.AppImage", "https://github.com/Script-hpp/hokusai-other/releases/download/v2.0.0/x.AppImage"):
        bad["files"][0]["url"] = url
        with pytest.raises(U.UpdateError):
            U.install()
