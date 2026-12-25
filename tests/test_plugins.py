"""Plugins and the remote model, with a small server in place of the other PC."""

import json
import os
import stat
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from atelier import keeper, offline, plugins
from atelier.config import DEFAULTS
from atelier.euler.studio import Refused
from atelier.plugins.remote_model import plugin as remote
from atelier.volta.studio import Volta

NAME = "big@remote-model"


@pytest.fixture
def other(tmp_path, monkeypatch):
    """The other PC: a server like llama-server, with a key."""
    monkeypatch.setattr(plugins, "data_dir", lambda: tmp_path)
    state = {"id": "big", "asked": []}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def answer(self, body, code=200, kind="application/json"):
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.headers.get("Authorization") != "Bearer s3cret":
                return self.answer(b"{}", 401)
            self.answer(json.dumps({"data": [{"id": state["id"]}]} if self.path == "/v1/models" else
                                   {"default_generation_settings": {"n_ctx": 65536}, "chat_template": "{% if enable_thinking %}"}).encode())

        def do_POST(self):
            state["asked"].append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.answer(b'data: {"choices":[{"delta":{"content":"hello"},"finish_reason":"stop"}]}\n\ndata: [DONE]\n\n', kind="text/event-stream")
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    state["address"] = f"http://127.0.0.1:{server.server_address[1]}"
    yield state
    server.shutdown()
    server.server_close()


@pytest.fixture
def volta(other):
    said = []
    v = Volta(DEFAULTS, lambda event, **d: said.append({"event": event, **d}))
    v.said, v._models = said, []
    yield v
    v.close()


def on(other):
    return plugins.switch_on("remote-model", {"address": other["address"], "key": "s3cret"})


def test_off_until_switched_on(other):
    assert plugins.models() == [] and not plugins.shown()[0]["on"]
    assert on(other)[0]["ctx"] == 65536
    assert [m["name"] for m in plugins.models()] == [NAME]
    plugins.switch_off("remote-model")
    assert plugins.models() == [] and plugins.shown()[0]["fields"][1]["set"]
    plugins.switch_off("remote-model", forget=True)
    assert not plugins.shown()[0]["fields"][1]["set"]


def test_key_stays_private(other, tmp_path):
    on(other)
    assert "s3cret" not in json.dumps(plugins.shown())
    if sys.platform != "win32":
        assert stat.S_IMODE(os.stat(tmp_path / "plugins.json").st_mode) == 0o600
    assert plugins.switch_on("remote-model", {"address": other["address"], "key": ""})  # empty keeps it
    with pytest.raises(plugins.PluginError):  # but never for another address
        plugins.switch_on("remote-model", {"address": "http://127.0.0.1:9", "key": ""})


def test_wrong_key_and_nobody_there(other):
    with pytest.raises(plugins.PluginError, match="Schlüssel"):
        plugins.switch_on("remote-model", {"address": other["address"], "key": "wrong"})
    assert plugins.models() == []
    with pytest.raises(plugins.PluginError, match="bench serve"):
        plugins.switch_on("remote-model", {"address": "http://127.0.0.1:9", "key": "x"})


def test_volta_uses_it(other, volta):
    on(other)
    shown = next(m for m in volta.usable() if m["name"] == NAME)
    assert shown["fits"] and shown["away"] and shown["rooms"][0]["size"] == 65536
    assert volta.best() is None  # only the user sends work to another PC
    volta.fit(NAME)
    volta.load(NAME)
    assert volta.away and volta.ctx == 65536 and volta.server is None
    assert volta.client.chat([{"role": "user", "content": "hi"}]).content == "hello"
    assert other["asked"][0]["model"] == "big"
    volta.unload()
    assert not volta.away and volta.link is None


def test_another_model_runs_there_now(other, volta):
    on(other)
    other["id"] = "small"
    with pytest.raises(Refused, match="small"):
        volta.load(NAME)
    assert [m["id"] for m in plugins.models()] == ["small"] and volta.link is None


def test_switch_off_ends_the_link(other, volta):
    volta.do({"op": "plugin", "do": "on", "name": "remote-model", "settings": {"address": other["address"], "key": "s3cret"}})
    assert volta.said[-1]["problem"] == "" and volta.said[-1]["plugins"][0]["on"]
    volta.load(NAME)
    volta.do({"op": "plugin", "do": "off", "name": "remote-model"})
    assert volta.link is None and volta.model is None and not volta.said[-1]["plugins"][0]["on"]


def test_keeper_leaves_it_alone(other, volta):
    on(other)
    volta.load(NAME)
    import queue
    todo = queue.Queue()
    k = keeper.Keeper(volta, todo, lambda *a, **d: None, DEFAULTS)
    k.look(k.used + 1e6)
    assert todo.empty()


@pytest.mark.parametrize("bad", ["-oProxyCommand=x", "a b", "me@-x", "me@pc;ls", "me@pc:22:33", ""])
def test_ssh_address_is_checked(bad):
    with pytest.raises(plugins.PluginError):
        remote.connect({"address": bad, "key": "x"})


@pytest.mark.parametrize("url, good", [("http://192.168.1.4:11500", True), ("http://100.90.1.2:11500/v1", True), ("http://pc.tail1.ts.net", True), ("https://example.com", True),
                                       ("http://example.com", False), ("http://8.8.8.8", False), ("ftp://192.168.1.4", False), ("http://a:b@192.168.1.4", False)])
def test_no_key_in_the_open(url, good):
    if good:
        assert not remote.web(url).endswith("/v1")
    else:
        with pytest.raises(plugins.PluginError):
            remote.web(url)


def test_offline_means_no_ssh():
    offline.enable()
    try:
        with pytest.raises(plugins.PluginError, match="Offline"):
            remote.connect({"address": "me@pc", "key": "x"})
    finally:
        offline.disable()


@pytest.mark.skipif(sys.platform == "win32", reason="a script stands in for ssh")
def test_ssh_problem_is_explained_and_ends(tmp_path, monkeypatch):
    fake = tmp_path / "ssh"
    fake.write_text("#!/bin/sh\necho 'me@pc: Permission denied (publickey).' >&2\nexit 255\n")
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    with pytest.raises(plugins.PluginError, match="ssh-copy-id"):
        remote.connect({"address": "me@pc", "key": "x"})
