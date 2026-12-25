"""Volta opens pages of the project in a real browser. Without a browser on the PC these tests are skipped."""

import io
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from PIL import Image

from atelier.volta import browser
from atelier.volta.agent import Agent
from atelier.volta.tools import ToolError
from tests.test_volta import call, project, turn  # noqa: F401

needs = pytest.mark.skipif(not browser.browser(), reason="no browser on this PC")

GAME = """<!doctype html>
<html><head><title>Coins</title></head><body style="background:#103050;color:#fff">
<h1 id=score>Score 0</h1><button id=go>Start</button><input placeholder="Your name"><p id=hello></p><canvas width=300 height=150></canvas>
<script type="module" src="app/game.js"></script>
<script>
document.querySelector("input").oninput = e => hello.textContent = "Hello " + e.target.value;
fetch("http://127.0.0.1:PORT/secret").then(() => hello.title = "LEAK").catch(() => {});
</script>
<script src="https://example.com/three.js"></script>
<script>
missing();</script></body></html>"""
CODE = """let on = false, n = 0;
document.getElementById("go").onclick = () => { on = true; console.log("started"); };
addEventListener("keydown", e => { if (on && e.key === "ArrowRight") { n += 1; document.getElementById("score").textContent = "Score " + n; } });
const c = document.querySelector("canvas").getContext("2d"); c.fillStyle = "#ff0000"; c.fillRect(0, 0, 300, 150);
"""


@needs
def test_a_game_is_opened_played_and_seen(tmp_path):
    asked = []

    class Other(BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append(self.path)
            self.send_response(200)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()

        def log_message(self, *a):
            pass
    other = HTTPServer(("127.0.0.1", 0), Other)
    threading.Thread(target=other.serve_forever, daemon=True).start()
    (tmp_path / "app").mkdir()
    (tmp_path / "index.html").write_text(GAME.replace("PORT", str(other.server_address[1])))
    (tmp_path / "app/game.js").write_text(CODE)
    data, shot = browser.visit(tmp_path, "index.html", ["press ArrowRight", "click Start", "press ArrowRight", "press ArrowRight", "click Your name", "type Ada", "click Nowhere"])
    other.shutdown()
    ok, short, text = browser.report(data)
    assert not asked, "the page reached another program on this PC"
    assert "Score 2" in text and "Hello Ada" in text and "- log: started" in text
    assert "https://example.com/three.js could not be loaded" in text and "index.html:11)" in text
    assert "only this check browser is offline" in text  # a model once told the user that there was no internet
    assert not ok and short.startswith("2 errors") and "- click Nowhere: nothing on the page is called Nowhere" in text
    im = Image.open(io.BytesIO(shot)).convert("RGB")
    assert im.width >= 1000 and (255, 0, 0) in {c for _, c in im.getcolors(1 << 24)}


@needs
def test_an_endless_loop_ends(tmp_path, monkeypatch):
    monkeypatch.setattr(browser, "LIMIT", 6)
    (tmp_path / "a.html").write_text("<script>while (true) {}</script>")
    with pytest.raises(ToolError, match="endless loop"):
        browser.visit(tmp_path, "a.html", [])


def test_only_pages_of_the_project(tmp_path, monkeypatch):
    monkeypatch.setattr(browser, "browser", lambda: ("/none", "chrome"))
    (tmp_path / "a.txt").write_text("x")
    for name in ("a.txt", "none.html", "../x.html"):
        with pytest.raises(ToolError):
            browser.visit(tmp_path, name, [])
    monkeypatch.setattr(browser, "browser", lambda: None)
    with pytest.raises(ToolError, match="no browser"):
        browser.visit(tmp_path, "a.html", [])


def test_the_report_names_what_is_wrong():
    assert browser.report({"title": "T", "text": "hi", "did": [["click Go", ""]]})[:2] == (True, "Works, 1 step done")
    ok, short, text = browser.report({"wide": [900, 500], "did": [["click Go", "Go is disabled"]]})
    assert not ok and short == "Step failed: click Go: Go is disabled" and "900 px wide" in text


def test_the_model_gets_the_picture(project, tmp_path, monkeypatch):  # noqa: F811
    png = io.BytesIO()
    Image.new("RGB", (40, 30), "red").save(png, "PNG")
    monkeypatch.setattr(browser, "browser", lambda: ("/any", "chrome"))
    monkeypatch.setattr(browser, "visit", lambda root, path, steps, phone, stopped: ({"title": "Shop", "text": "Buy", "did": [[s, ""] for s in steps]}, png.getvalue()))
    events, asked, seen = [], [], []
    a = Agent(project, tmp_path / "home", lambda event, **d: events.append({"event": event, **d}), lambda **q: asked.append(q) or "yes")
    a.open_eyes = lambda server: True
    turns = iter([turn(call("open_page", path="index.html", steps=["click Buy"])), turn(text="It works.")])

    def chat(msgs, **k):
        seen.append(msgs)
        return next(turns)
    a.work("look at the page", chat, 8192)
    out = next(m["content"] for m in a.msgs if m["role"] == "tool")
    step = next(s for s in a.steps.values() if s["kind"] == "check")
    assert "- click Buy: done" in out and out.endswith("(The picture follows.)") and not asked
    assert step["state"] == "ok" and step["sub"] == "Works, 1 step done"
    assert any(isinstance(m["content"], list) and m["content"][0]["type"] == "image_url" for m in seen[-1])
    assert next(e for e in events if e["event"] == "used")["pictures"][0].startswith("data:image/jpeg")
    monkeypatch.setattr(browser, "browser", lambda: None)
    assert "open_page" not in [t["function"]["name"] for t in a.tools()]


@needs
def test_content_that_nobody_can_see(tmp_path):
    """From a real order: the track shrank to nothing inside a flex column, and every check said that the page works."""
    page = """<body><div style="display:flex;flex-direction:column;align-items:center"><div id="area"><div class="track" style="position:relative;width:100%;height:75px;overflow:hidden{more}">
    <div style="position:absolute">runner</div></div></div></div>
    <div style="height:0;overflow:hidden">closed on purpose</div><div style="display:none"><canvas width="0"></canvas></div></body>"""
    (tmp_path / "a.html").write_text(page.replace("{more}", ""), encoding="utf-8")
    ok, short, text = browser.report(browser.visit(tmp_path, "a.html", [])[0])
    assert ok and short == "Works, but div.track is 0 px wide and 75 px high"
    assert text.count("Nobody sees") == 1
    (tmp_path / "b.html").write_text(page.replace("{more}", ";width:300px"), encoding="utf-8")
    assert browser.report(browser.visit(tmp_path, "b.html", [])[0])[1] == "Works"
