"""Live easel: a local web page (127.0.0.1 only) that shows every canvas change right away."""

from __future__ import annotations

import json
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from atelier.config import data_dir
from atelier.pixelfont import svg_text


def state_file() -> Path:
    d = data_dir() / "easel"
    d.mkdir(parents=True, exist_ok=True)
    return d / "state.json"


PAGE = """<!DOCTYPE html><html lang="de"><head><meta charset="utf-8"><title>Atelier · Live-Staffelei</title>
<style>
body{margin:0;min-height:100vh;display:grid;place-items:center;background:#2b2433;color:#f2eee5;
 font:14px/1.5 system-ui,sans-serif}
.wrap{text-align:center}
.easel{display:inline-block;padding:22px;background:#3b2f2a;border-radius:4px;box-shadow:0 20px 40px #0008}
canvas{display:block;image-rendering:pixelated;background:
 repeating-conic-gradient(#e9e5dc 0 25%,#fbf9f4 0 50%) 0 0/24px 24px}
.legs{width:220px;height:40px;margin:0 auto;border-left:10px solid #3b2f2a;border-right:10px solid #3b2f2a;
 transform:perspective(60px) rotateX(20deg)}
.info{margin-top:14px;color:#cfc8b8}
.pal{display:flex;gap:6px;justify-content:center;margin-top:10px}
.pal span{width:22px;height:22px;border-radius:3px;border:1px solid #0006;font-size:11px;line-height:22px;color:#0009}
.title{margin-bottom:18px}
</style></head><body><div class="wrap"><div class="title">TITLE</div>
<div class="easel"><canvas id="c" width="512" height="512" aria-label="Leinwand"></canvas></div><div class="legs"></div>
<div class="pal" id="pal"></div><div class="info" id="info">Warte auf ein Modell, das zeichnet …</div></div>
<script>
const c=document.getElementById('c'),ctx=c.getContext('2d');let last='';
function draw(s){if(!s.grid){if(!s.image)return;const i=new Image();i.onload=()=>{c.width=c.height=512;ctx.drawImage(i,0,0,512,512);};i.src=s.image;
 document.getElementById('pal').innerHTML='';document.getElementById('info').textContent=`3D · ${s.steps} Formen · zuletzt: ${s.last||'–'}`;return;}
 const w=s.width,h=s.height,px=Math.floor(512/Math.max(w,h));c.width=w*px;c.height=h*px;
 ctx.clearRect(0,0,c.width,c.height);
 s.grid.forEach((row,y)=>[...row].forEach((ch,x)=>{const col=s.palette[ch];if(col){ctx.fillStyle=col;ctx.fillRect(x*px,y*px,px,px);}
   else if(!(ch in s.palette)){ctx.fillStyle='#ff00ff';ctx.fillRect(x*px,y*px,px,px);}}));
 document.getElementById('pal').innerHTML=Object.entries(s.palette).filter(([k,v])=>v)
   .map(([k,v])=>`<span style="background:${v}" title="${k} ${v}">${k}</span>`).join('');
 document.getElementById('info').textContent=`${w}×${h} · Schritt ${s.steps} · zuletzt: ${s.last||'–'}`;}
async function poll(){try{const r=await fetch('/state',{cache:'no-store'});if(r.ok){const t=await r.text();
 if(t!==last){last=t;draw(JSON.parse(t));}}}catch(e){} setTimeout(poll,250);}
poll();
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args) -> None:  # quiet
        pass

    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path == "/":
            page = PAGE.replace("TITLE", svg_text("LIVE-STAFFELEI", 4, "#f2eee5", shadow="#b13e53"))
            self._send(200, page.encode(), "text/html; charset=utf-8")
        elif self.path == "/state":
            path = state_file()
            if path.exists():
                self._send(200, path.read_bytes(), "application/json")
            else:
                self._send(404, b"{}", "application/json")
        else:
            self._send(404, b"", "text/plain")


def serve_easel(port: int = 7777, open_browser: bool = True) -> int:
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"Live-Staffelei: {url}  (Strg+C beendet)")
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


def demo_state() -> dict:
    return json.loads(state_file().read_text(encoding="utf-8")) if state_file().exists() else {}
