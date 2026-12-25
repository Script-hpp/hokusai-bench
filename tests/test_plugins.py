"""Loading and using plugins, with a small plugin and a small server. No test asks GitHub."""

import hashlib
import json
import os
import queue
import stat
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from atelier import keeper, offline, plugins, serve
from atelier.config import DEFAULTS
from atelier.euler.studio import Refused
from atelier.volta.studio import Volta

NAME = "big@far"
TOML = """
name = "far"
title = "Far"
about = "A test"
rights = "None"
version = "1.0.0"
api = 1
share = "Share"
[[field]]
key = "address"
label = "Address"
hint = "http"
[[field]]
key = "key"
label = "Key"
hint = ""
optional = true
secret = true
"""
CODE = """
import httpx
from atelier.plugins import PluginError
class Link:
    def __init__(self, s): self.base_url, self.key = s["address"], s["key"]
    def alive(self): return True
    def stop(self): pass
def check(s):
    if not s["key"]: raise PluginError("key missing")
    try: r = httpx.get(s["address"] + "/v1/models", headers={"Authorization": "Bearer " + s["key"]})
    except httpx.TransportError: raise PluginError("nobody there") from None
    if r.status_code == 401: raise PluginError("key wrong")
    return [{"id": m["id"], "ctx": 65536, "thinks": "no"} for m in r.json()["data"]]
def connect(s, model, began=None): return Link(s), check(s)
def look(s): return {"pc": ["Card"], "ms": 5, "busy": False, "models": []}
def share(port, key, seed):
    link = Link({"address": "", "key": key}); link.code = seed + "." + key; return link
"""


@pytest.fixture
def other(tmp_path, monkeypatch):
    """The other PC: a server like llama-server, with a key."""
    monkeypatch.setattr(plugins, "data_dir", lambda: tmp_path)
    (tmp_path / "plugins" / "far").mkdir(parents=True)
    (tmp_path / "plugins" / "far" / "plugin.toml").write_text(TOML)
    (tmp_path / "plugins" / "far" / "plugin.py").write_text(CODE)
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
    return plugins.switch_on("far", {"address": other["address"], "key": "s3cret"})


def test_off_until_switched_on(other):
    assert plugins.models() == [] and not plugins.shown()[0]["on"]
    assert on(other)[0]["ctx"] == 65536
    assert [m["name"] for m in plugins.models()] == [NAME]
    plugins.switch_off("far")
    assert plugins.models() == [] and plugins.shown()[0]["fields"][1]["set"]
    plugins.remove("far")
    assert plugins.shown() == [] and "far" not in plugins._read()


def test_key_stays_private(other, tmp_path):
    on(other)
    assert "s3cret" not in json.dumps(plugins.shown())
    if sys.platform != "win32":
        assert stat.S_IMODE(os.stat(tmp_path / "plugins.json").st_mode) == 0o600
    assert plugins.switch_on("far", {"address": other["address"], "key": ""})  # empty keeps it
    with pytest.raises(plugins.PluginError, match="key missing"):  # but never for another address
        plugins.switch_on("far", {"address": "http://127.0.0.1:9", "key": ""})


def test_wrong_key_and_nobody_there(other):
    with pytest.raises(plugins.PluginError, match="key wrong"):
        plugins.switch_on("far", {"address": other["address"], "key": "wrong"})
    assert plugins.models() == []
    with pytest.raises(plugins.PluginError, match="nobody there"):
        plugins.switch_on("far", {"address": "http://127.0.0.1:9", "key": "x"})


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
    volta.do({"op": "plugin", "do": "on", "name": "far", "settings": {"address": other["address"], "key": "s3cret"}})
    assert volta.said[-1]["problem"] == "" and volta.said[-1]["plugins"][0]["on"]
    volta.load(NAME)
    volta.do({"op": "plugin", "do": "off", "name": "far"})
    assert volta.link is None and volta.model is None and not volta.said[-1]["plugins"][0]["on"]


def test_low_memory_here_does_not_unload_it(other, volta, monkeypatch):
    from atelier.detect import system
    monkeypatch.setattr(system, "mem_available_mb", lambda: 1)
    on(other)
    volta.load(NAME)
    todo = queue.Queue()
    k = keeper.Keeper(volta, todo, lambda *a, **d: None, DEFAULTS)
    k.look(k.used + 1)
    k.look(k.used + 60)
    assert todo.empty()
    k.look(k.used + 1e6)  # but the other PC gets its memory back when nobody works
    assert todo.get_nowait()["why"] == "idle"


@pytest.fixture
def github(tmp_path, monkeypatch):
    """The list and its files, without a network."""
    monkeypatch.setattr(plugins, "data_dir", lambda: tmp_path)
    files = {"far-1.0.0/far/plugin.toml": TOML.encode(), "far-1.0.0/far/plugin.py": CODE.encode()}
    entry = {"name": "far", "title": "Far", "about": "A test", "rights": "None", "version": "1.0.0", "api": 1, "tag": "far-1.0.0",
             "sha256": {f: hashlib.sha256(files[f"far-1.0.0/far/{f}"]).hexdigest() for f in plugins.FILES}}

    def get(path):
        return json.dumps({"plugins": [entry]}).encode() if path == "main/index.json" else files[path]
    monkeypatch.setattr(plugins, "_get", get)
    return entry, files


def test_none_until_added(github, tmp_path):
    assert plugins.shown() == [] and plugins.models() == []
    assert plugins.offered()[0]["here"] == ""
    plugins.add("far")
    assert not plugins.shown()[0]["on"] and plugins.offered()[0]["here"] == "1.0.0"
    plugins._write("far", {"settings": {"address": "x"}})
    plugins.add("far")  # a new version keeps the settings
    assert plugins.shown()[0]["fields"][0]["value"] == "x"
    plugins.remove("far")
    assert plugins.shown() == [] and not list((tmp_path / "plugins").iterdir())


def test_changed_file_is_refused(github, tmp_path):
    github[1]["far-1.0.0/far/plugin.py"] += b"# changed"
    with pytest.raises(plugins.PluginError, match="Prüfsumme"):
        plugins.add("far")
    assert plugins.shown() == [] and not (tmp_path / "plugins").exists()


@pytest.mark.parametrize("change", [{"name": "../far"}, {"tag": "../../x"}, {"api": 2}])
def test_odd_entry_is_refused(github, change):
    github[0].update(change)
    with pytest.raises(plugins.PluginError):
        plugins.add(github[0]["name"])


def test_offline_loads_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(plugins, "data_dir", lambda: tmp_path)
    offline.enable()
    try:
        with pytest.raises(plugins.PluginError, match="Offline"):
            plugins.offered()
    finally:
        offline.disable()


def test_volta_adds_and_removes(github, tmp_path):
    said = []
    v = Volta(DEFAULTS, lambda event, **d: said.append(d))
    v.do({"op": "plugin", "do": "find"})
    assert said[-1]["offers"][0]["name"] == "far" and said[-1]["plugins"] == []
    v.do({"op": "plugin", "do": "add", "name": "far"})
    assert said[-1]["plugins"][0]["name"] == "far" and said[-1]["problem"] == ""
    v.do({"op": "plugin", "do": "remove", "name": "far"})
    assert said[-1]["plugins"] == []
    v.close()


@pytest.fixture
def fake_server(monkeypatch):
    """Loading a model without llama-server."""
    done = []

    class Fake(serve.Server):
        def models(self):
            return [{"name": "small"}]

        def fit(self, name):
            pass

        def load(self, name):
            done.append(name)
            self.server = type("S", (), {"proc": type("P", (), {"poll": lambda s: None})(), "stop": lambda s: done.append("gone")})()
    monkeypatch.setattr(serve, "Server", Fake)
    monkeypatch.setattr(serve, "another", lambda: False)
    return done


def test_share_a_model(other, volta, fake_server):
    volta.do({"op": "plugin", "do": "share", "name": "far", "model": "small"})
    code = volta.said[-1]["shared"]["code"]
    assert volta.said[-1]["problem"] == "" and fake_server == ["small"]
    with pytest.raises(Refused, match="teilt"):  # never two models at the same time
        volta.load("small")
    volta.do({"op": "plugin", "do": "unshare", "name": "far"})
    assert volta.said[-1]["shared"] is None and fake_server == ["small", "gone"]
    on(other)  # new settings keep the code
    volta.do({"op": "plugin", "do": "share", "name": "far", "model": "small"})
    assert volta.said[-1]["shared"]["code"] == code
    volta.do({"op": "plugin", "do": "newcode", "name": "far", "model": "small"})
    assert volta.said[-1]["shared"]["code"] != code and fake_server.count("gone") == 2
    volta.do({"op": "plugin", "do": "remove", "name": "far"})
    assert volta.said[-1]["shared"] is None and fake_server.count("gone") == 3


def test_how_the_other_pc_is_doing(other, volta):
    on(other)
    volta.look_there("far")
    assert volta.said[-1]["event"] == "plugin_pc" and volta.said[-1]["now"]["pc"] == ["Card"]
    volta.look_there("gone")
    assert volta.said[-1]["now"] is None and volta.said[-1]["problem"]


def test_this_pc_says_no_names(monkeypatch):
    from atelier import detect
    monkeypatch.setattr(detect, "memory", lambda: {"ram_total_mb": 15880, "gpus": [{"name": "NVIDIA GeForce GTX 1660 SUPER"}]})
    assert serve.this_pc() == ["GTX 1660 SUPER", "16 GB RAM"]


def test_share_only_models_of_this_pc(other, volta, fake_server):
    volta.do({"op": "plugin", "do": "share", "name": "far", "model": NAME})
    assert "nicht auf diesem PC" in volta.said[-1]["problem"] and volta.said[-1]["shared"] is None


def test_attached_ends_with_the_connection(monkeypatch, capsys):
    class Proc:
        def poll(self):
            return None

    class Fake(serve.Server):
        def load(self, name):
            self.server = type("S", (), {"proc": Proc(), "stop": lambda s: done.append(name)})()

        def fit(self, name):
            pass
    done, (r, w) = [], os.pipe()
    monkeypatch.setattr(serve, "Server", Fake)
    monkeypatch.setattr(serve, "another", lambda: False)
    monkeypatch.setenv("ATELIER_LANG", "de")
    t = threading.Thread(target=serve.attached, args=(DEFAULTS, "m", 1, None, "en", os.fdopen(r)))
    t.start()
    time.sleep(0.5)
    assert t.is_alive() and not done
    os.close(w)
    t.join(5)
    assert not t.is_alive() and done == ["m"]
    assert json.loads(capsys.readouterr().out.splitlines()[0])["event"] == "ready"


def test_list_is_only_json(capsys, monkeypatch):
    monkeypatch.setattr(serve.Volta, "usable", lambda self: [{"name": "a", "rooms": [{"size": 8192, "fits": True}], "thinks": "no", "fits": True, "need_mb": 5}])
    assert serve.offer(DEFAULTS) == 0
    assert json.loads(capsys.readouterr().out)["models"][0]["ctx"] == 8192
