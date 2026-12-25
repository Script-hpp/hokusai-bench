"""Open a page of the project in the user's browser, unseen, use it, and tell what it shows.

No driver and no new dependency: Chrome, Edge, Brave, Chromium and Firefox all can start without a window, open one
address and save a picture. They take the picture when the page has loaded. A script that our server puts into the
page holds the loading back with one picture that is answered late. Meanwhile it clicks and types what was asked,
collects errors and sends back what the page shows.

The page is code of a model: the browser starts with an empty profile, so it knows no logins, and every address but
our server is refused through a proxy setting, also other programs on this PC.
"""

from __future__ import annotations

import functools
import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote, unquote, urlsplit

from atelier.volta import tools as T
from atelier.volta.start import _Pages

LIMIT, STEPS, SIZE = 40, 12, (1100, 760)
PHONE = (500, 850)  # no browser makes a window narrower than about 500
CHROMES = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge", "microsoft-edge-stable", "brave-browser")
WINDOWS = (("Google/Chrome/Application/chrome.exe", "chrome"), ("Microsoft/Edge/Application/msedge.exe", "chrome"),
           ("BraveSoftware/Brave-Browser/Application/brave.exe", "chrome"), ("Mozilla Firefox/firefox.exe", "firefox"))
MACS = (("Google Chrome.app/Contents/MacOS/Google Chrome", "chrome"), ("Microsoft Edge.app/Contents/MacOS/Microsoft Edge", "chrome"),
        ("Brave Browser.app/Contents/MacOS/Brave Browser", "chrome"), ("Firefox.app/Contents/MacOS/firefox", "firefox"))

SCRIPT = r"""(()=>{
const steps=__STEPS__,post=window.fetch.bind(window),later=window.setTimeout.bind(window),J=JSON.stringify,said=[],did=[];
const hold=new Image();hold.src='/volta-hold';
const add=(k,t)=>{if(said.length<30)said.push([k,String(t).slice(0,400)])};
const say=a=>a.map(x=>{if(x instanceof Error)return x.stack||x.message;if(typeof x==='object')try{return J(x)}catch{}return String(x)}).join(' ');
for(const k of['error','warn','log']){const old=console[k];console[k]=(...a)=>{add(k,say(a));old.apply(console,a)}}
const file=u=>String(u||'').replace(location.origin+'/','');
addEventListener('error',e=>{const t=e.target;if(t===hold)return;if(t&&t!==window&&t.tagName)add('missing',file(t.src||t.href||t.tagName));else add('error',`${e.message} (${file(e.filename)}:${e.lineno})`)},true);
addEventListener('unhandledrejection',e=>add('error','Promise: '+say([e.reason])));
window.alert=t=>add('alert',t);window.confirm=t=>{add('confirm, answered yes',t);return true};window.prompt=t=>{add('prompt, answered with nothing',t);return ''};
const wait=ms=>new Promise(r=>later(r,ms)),seen=e=>e.getClientRects().length>0;
const find=what=>{
  if(/^[#.\[]/.test(what))try{const e=document.querySelector(what);if(e)return e}catch{}
  const all=[...document.querySelectorAll('button,a,input,select,textarea,summary,label,[role=button],[onclick]'),...document.querySelectorAll('body *')].filter(seen),low=what.toLowerCase();
  const name=e=>[(e.innerText||'').trim(),e.value,e.placeholder,e.getAttribute('aria-label'),e.title,e.id,e.name].filter(x=>typeof x==='string'&&x).map(x=>x.toLowerCase());
  return all.find(e=>name(e).includes(low))||all.reverse().find(e=>name(e).some(x=>x.includes(low)))};
const mouse=(e,x,y)=>{for(const t of['pointerdown','mousedown','pointerup','mouseup'])e.dispatchEvent(new(t[0]==='p'?PointerEvent:MouseEvent)(t,{bubbles:true,cancelable:true,clientX:x,clientY:y,button:0}));e.dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true,composed:true,clientX:x,clientY:y,button:0}))};
const CODES={ArrowLeft:37,ArrowUp:38,ArrowRight:39,ArrowDown:40,Enter:13,Escape:27,Space:32,Tab:9,Backspace:8,Shift:16};
const key=(t,k)=>{const name=k==='Space'?' ':k,n=CODES[k]||k.toUpperCase().charCodeAt(0),e=new KeyboardEvent(t,{key:name,code:CODES[k]?k:/^\d$/.test(k)?'Digit'+k:'Key'+k.toUpperCase(),bubbles:true,cancelable:true});
  for(const p of['keyCode','which'])Object.defineProperty(e,p,{get:()=>n});(document.activeElement||document.body).dispatchEvent(e)};
let field=null;
const act=async s=>{
  const [,verb,rest]=/^\s*(\w+)\s*([\s\S]*?)\s*$/.exec(s)||[],n=parseInt(rest);
  if(verb==='wait')return wait(Math.min(5000,n||500));
  if(verb==='scroll')return scrollTo(0,rest==='bottom'?document.documentElement.scrollHeight:n||0);
  if(verb==='press'||verb==='hold'){const[k,ms]=rest.split(/\s+/);key('keydown',k);await wait(verb==='hold'?Math.min(5000,+ms||500):60);return key('keyup',k)}
  if(verb==='click'){
    const at=/^(\d+)\s*,\s*(\d+)$/.exec(rest);let e,x,y;
    if(at){[x,y]=[+at[1],+at[2]];e=document.elementFromPoint(x,y)}else{e=find(rest.replace(/^["'“]|["'”]$/g,''));if(e){e.scrollIntoView({block:'center'});const r=e.getBoundingClientRect();[x,y]=[r.x+r.width/2,r.y+r.height/2]}}
    if(!e)throw`nothing on the page is called ${rest}`;
    if(e.disabled)throw`${rest} is disabled`;
    e.focus?.();if(/^(INPUT|TEXTAREA|SELECT)$/.test(e.tagName))field=e;return mouse(e,x,y)}
  if(verb==='type'){
    const e=field&&field.isConnected?field:[...document.querySelectorAll('input:not([type=checkbox]):not([type=radio]):not([type=button]):not([type=submit]),textarea')].find(seen);
    if(!e)throw'there is no field to type into';
    e.focus();const set=Object.getOwnPropertyDescriptor(Object.getPrototypeOf(e),'value')?.set;set?set.call(e,rest):e.value=rest;
    for(const t of['input','change'])e.dispatchEvent(new Event(t,{bubbles:true}));return}
  throw'unknown step. Known: click, type, press, hold, wait, scroll'};
const facts=()=>{const d=document.documentElement,b=document.body,out={title:document.title,text:(b?.innerText||'').replace(/\n{2,}/g,'\n').trim().slice(0,2500)};
  out.controls=[...document.querySelectorAll('button,a[href],input,select,textarea')].filter(seen).slice(0,30).map(e=>`${e.tagName.toLowerCase()}${e.id?'#'+e.id:''} ${J((e.innerText||e.value||e.placeholder||'').trim().slice(0,40))}${e.disabled?' (disabled)':''}`);
  if(d.scrollWidth>innerWidth+2)out.wide=[d.scrollWidth,innerWidth];
  const tag=e=>e.tagName.toLowerCase()+(e.id?'#'+e.id:'')+(typeof e.className==='string'&&e.className.trim()?'.'+e.className.trim().split(/\s+/)[0]:'');
  out.gone=[...document.querySelectorAll('body *')].filter(e=>{if(!seen(e)||e.ownerSVGElement)return false;const c=getComputedStyle(e);if(c.visibility!=='visible')return false;const w=e.offsetWidth,h=e.offsetHeight;
    if(/^(CANVAS|IMG|VIDEO|svg)$/.test(e.tagName)){const q=e.getBoundingClientRect();return q.width<1||q.height<1}
    return w<2&&h>20&&c.overflowX!=='visible'&&(e.children.length>0||e.textContent.trim()!=='')}).slice(0,5).map(e=>{const q=e.getBoundingClientRect();return[tag(e),Math.round(q.width),Math.round(q.height)]});
  out.canvas=[...document.querySelectorAll('canvas')].slice(0,4).map(c=>`${c.width}x${c.height}`);return out};
const go=async()=>{await wait(700);for(const s of steps){try{await act(s);did.push([s,''])}catch(e){did.push([s,String(e?.message||e)])}await wait(200)}
  await wait(200);let f={};try{f=facts()}catch(e){add('error',e)}
  post('/volta-said',{method:'POST',body:J({said,did,...f})})};
document.readyState==='loading'?document.addEventListener('DOMContentLoaded',go):go();
document.currentScript?.remove()})()"""


@functools.cache
def browser() -> tuple[str, str] | None:
    """Path and kind of a browser on this PC. Firefox last, it needs longer."""
    if sys.platform == "win32":
        for base in dict.fromkeys(filter(None, (os.environ.get(k) for k in ("ProgramFiles", "ProgramFiles(x86)", "LocalAppData")))):
            for name, kind in WINDOWS:
                if (p := Path(base, name)).is_file():
                    return str(p), kind
        return None
    if sys.platform == "darwin":
        return next(((str(p), kind) for name, kind in MACS for base in ("/Applications", Path.home() / "Applications") if (p := Path(base, name)).is_file()), None)
    if found := next((p for c in CHROMES if (p := shutil.which(c))), None):
        return found, "chrome"
    return (p, "firefox") if (p := shutil.which("firefox")) else None


class _Held(_Pages):
    """The page server of the app, with our script in every page."""

    def do_GET(self) -> None:  # noqa: N802
        if not self.path.startswith("/"):  # sent here as to a proxy: another address
            return self.send_error(403)
        name = unquote(urlsplit(self.path).path).lstrip("/")
        if name == "volta-hold":
            self.server.done.wait(LIMIT)
            self.send_response(204)
            return self.end_headers()
        super().do_GET()

    def do_CONNECT(self) -> None:  # noqa: N802
        self.send_error(403)

    def do_POST(self) -> None:  # noqa: N802
        size = int(self.headers.get("Content-Length") or 0)
        if self.path != "/volta-said" or size > 200_000 or self.server.done.is_set():
            return self.send_error(404)
        try:
            data = json.loads(self.rfile.read(size))
            self.server.said = data if isinstance(data, dict) else {}
        except ValueError:
            return self.send_error(400)
        self.send_response(204)
        self.end_headers()
        self.server.done.set()

    def translate_path(self, path: str) -> str:
        """Built pages ask for /assets/…, meant from their own folder."""
        real = super().translate_path(path)
        near = Path(self.directory, self.server.near, unquote(urlsplit(path).path).lstrip("/"))
        return str(near) if not Path(real).exists() and near.exists() else real

    def send_head(self) -> Any:
        p = Path(self.translate_path(self.path))
        if p.suffix.lower() not in (".html", ".htm") or not p.is_file():
            return super().send_head()
        import io
        text = p.read_text(encoding="utf-8", errors="replace")
        script = f"<script>{SCRIPT.replace(chr(10), ' ').replace('__STEPS__', json.dumps(self.server.steps).replace('<', chr(92) + 'u003c'))}</script>"
        m = re.search(r"<head\b[^>]*>|<html\b[^>]*>|<!doctype[^>]*>", text, re.I)  # on the same line, so that line numbers in errors stay right
        if m and (h := re.search(r"<head\b[^>]*>", text, re.I)):
            m = h
        at = m.end() if m else 0
        data = (text[:at] + script + text[at:]).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        return io.BytesIO(data)


def _command(path: str, kind: str, home: Path, port: int, url: str, size: tuple[int, int]) -> list[str]:
    profile, shot = home / "profile", home / "page.png"
    profile.mkdir()
    if kind == "chrome":
        return [path, "--headless", f"--user-data-dir={profile}", f"--window-size={size[0]},{size[1]}", f"--screenshot={shot}", "--hide-scrollbars", "--mute-audio",
                "--no-first-run", "--no-default-browser-check", "--disable-extensions", "--disable-background-networking", "--disable-component-update", "--disable-sync",
                "--enable-unsafe-swiftshader", "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
                f"--proxy-server=http://127.0.0.1:{port}", f"--proxy-bypass-list=<-loopback>;127.0.0.1:{port}", url]
    prefs: dict[str, Any] = {"network.proxy.type": 1, "network.proxy.http": "127.0.0.1", "network.proxy.http_port": port, "network.proxy.ssl": "127.0.0.1", "network.proxy.ssl_port": port,
                             "network.proxy.no_proxies_on": f"127.0.0.1:{port}", "network.proxy.allow_hijacking_localhost": True, "media.peerconnection.enabled": False,
                             "network.dns.disablePrefetch": True, "datareporting.policy.dataSubmissionEnabled": False, "app.update.enabled": False, "media.volume_scale": "0.0"}
    (profile / "user.js").write_text("".join(f"user_pref({json.dumps(k)}, {json.dumps(v)});\n" for k, v in prefs.items()), encoding="utf-8")
    return [path, "--headless", "--no-remote", "--profile", str(profile), f"--window-size={size[0]},{size[1]}", "--screenshot", str(shot), url]


def visit(root: Path, name: str, steps: list[str], phone: bool = False, stopped: Callable[[], bool] = lambda: False) -> tuple[dict[str, Any], bytes]:
    """What the page said (said, did, title, text, controls …), and a picture as PNG. Empty when the browser gave none."""
    found = browser()
    if not found:
        raise T.ToolError("there is no browser on this PC that Volta can use. Chrome, Edge, Brave, Chromium and Firefox work")
    p = T.inside(root, name)
    if p.is_dir():
        p = p / "index.html"
    if p.suffix.lower() not in (".html", ".htm") or not p.is_file():
        raise T.ToolError(f"{name} is not an HTML file of this project")
    path = T.rel(root, p)
    if any(x.startswith(".") for x in Path(path).parts):
        raise T.ToolError("pages in hidden folders cannot be opened")
    # The browser of a Snap package may write only below its own folder.
    snap = Path.home() / "snap" / Path(found[0]).name / "common"
    home = Path(tempfile.mkdtemp(prefix="volta-page-", dir=snap if snap.is_dir() else None))
    handler = type("Held", (_Held,), {"key": secrets.token_urlsafe(24)})
    web = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(handler, directory=str(root)))
    web.daemon_threads, web.done, web.said, web.steps, web.near = True, threading.Event(), None, steps[:STEPS], str(Path(path).parent)
    port, proc = web.server_address[1], None
    threading.Thread(target=web.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{port}/{quote(path)}?volta-key={handler.key}"
        how: dict[str, Any] = {"start_new_session": True} if sys.platform != "win32" else {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | 0x0800_0000}
        proc = subprocess.Popen(_command(*found, home, port, url, PHONE if phone else SIZE), cwd=home, env={**T.clean_env(), "MOZ_HEADLESS": "1"},
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **how)
        end, shot = time.monotonic() + LIMIT, home / "page.png"
        while proc.poll() is None and time.monotonic() < end and not stopped():
            time.sleep(0.05)
        late = proc.poll() is None
        while not late and web.said is not None and not shot.is_file() and time.monotonic() < end and not stopped():
            time.sleep(0.1)  # on Windows the first process may end before the picture is there
            end = min(end, time.monotonic() + 4)
        if web.said is None and not stopped():
            raise T.ToolError(f"{path} did not answer for {LIMIT} s. A script of the page probably runs in an endless loop" if late else "the browser could not open the page")
        return web.said or {}, shot.read_bytes() if shot.is_file() else b""
    except OSError as exc:
        raise T.ToolError(f"the browser could not start: {exc}") from None
    finally:
        web.done.set()
        if proc:
            _end(proc)
        web.shutdown()
        web.server_close()
        for _ in range(10):  # helpers of the browser write for a moment longer
            shutil.rmtree(home, ignore_errors=True)
            if not home.exists():
                break
            time.sleep(0.1)


def _end(proc: subprocess.Popen) -> None:
    try:
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)
        else:
            os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass
    proc.wait(5)


def report(d: dict[str, Any]) -> tuple[bool, str, str]:
    """Is the page all right, one line for the user, and the text for the model."""
    said = [(str(k), str(t)) for k, t in d.get("said") or []]
    failed = [(str(s), str(w)) for s, w in d.get("did") or [] if w]
    bad = [f"{t} could not be loaded" + (" (only this check browser is offline. The link can still work in the browser of the user, so do not say that there is no internet. To check the page here, download the file into the project)" if t.startswith(("http:", "https:", "//")) else "") if k == "missing" else t for k, t in said if k in ("error", "missing")]
    lines = [f"title: {d.get('title') or '(none)'}"]
    if bad:
        lines += ["errors:", *(f"- {b}" for b in bad)]
    if d.get("did"):
        lines += ["steps:", *(f"- {s}: {w or 'done'}" for s, w in d["did"])]
    if other := [f"- {k}: {t}" for k, t in said if k not in ("error", "missing")]:
        lines += ["messages:", *other]
    if d.get("wide"):
        lines.append(f"the content is {d['wide'][0]} px wide, but the window only {d['wide'][1]} px")
    gone = [f"{t} is {w} px wide and {h} px high" for t, w, h in d.get("gone") or []]
    if gone:  # no error for the browser, but the user sees nothing there
        lines += ["cannot be seen, although it is not hidden:", *(f"- {g}. Nobody sees what is in it. Unless that is on purpose, give it a size" for g in gone)]
    if d.get("canvas"):
        lines.append(f"canvas: {', '.join(d['canvas'])}")
    if d.get("controls"):
        lines += ["controls:", *(f"- {c}" for c in d["controls"])]
    lines += ["visible text:", d.get("text") or "(none)"]
    n = len(bad)
    short = f"{n} error{'' if n == 1 else 's'}: {bad[0]}" if bad else f"Step failed: {failed[0][0]}: {failed[0][1]}" if failed else "Works" + (f", {len(d['did'])} step{'' if len(d['did']) == 1 else 's'} done" if d.get("did") else "") + (f", but {gone[0]}" if gone else "")
    return not bad and not failed, short[:140], "\n".join(lines)
