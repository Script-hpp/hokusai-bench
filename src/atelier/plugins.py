"""Plugins: parts that only some people need. Hokusai ships none. The user adds one from the list in our own repository
(github.com/Script-hpp/hokusai-plugins), then switches it on. GitHub is asked only when the user opens the Plugins page or runs `bench plugins find`.

A plugin is a folder in <data>/plugins with a plugin.toml and a plugin.py. It runs with the same rights as Hokusai, so only
that list is read, and every file must have the checksum of the list. The code of a plugin that is off is never run.

A plugin that brings models has two functions:
    check(settings) -> [{"id", "ctx", "thinks"}]            the models it offers right now
    connect(settings, model id, began) -> link, models      link has .base_url, .key, .alive() and .stop(). began(link) is
                                                            called at once, so that the user can stop a long start
A plugin that offers a model of this PC to others has `share = "…"` (the words on the button) in plugin.toml and:
    share(port, key, seed) -> link                          link has .code, which the user gives to the other PC, .alive()
                                                            and .stop(). The same seed gives the same code
It may have `look(settings) -> {"pc": [words], "ms", "busy", "models": [{"id", "ctx", "gb"}]}`: how the other side is doing now.
helper(command) starts a program that ends together with Hokusai.

Settings live in <data>/plugins.json, readable by the user alone.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tomllib
import types
from pathlib import Path
from typing import Any, Callable

import httpx

from atelier import offline
from atelier.config import data_dir
from atelier.hub import tr

API = 1  # what a plugin may expect from Hokusai. Rises only when old plugins would break
SOURCE = "https://raw.githubusercontent.com/Script-hpp/hokusai-plugins"
FILES = ("plugin.toml", "plugin.py")
NAME, TAG = re.compile(r"[a-z][a-z0-9-]{0,40}"), re.compile(r"[a-z0-9][a-z0-9.-]{0,80}")
MOST = 1_000_000  # bytes of one file


class PluginError(Exception):
    """A sentence for the user."""


# -- the list, and what is on this PC -------------------------------------------------------
def _get(path: str) -> bytes:
    if offline.report()["active"]:
        raise PluginError(tr("Im Offline-Modus lässt sich kein Plugin laden.", "Offline mode cannot load a plugin."))
    data = b""
    try:
        with httpx.stream("GET", f"{SOURCE}/{path}", timeout=20) as r:
            r.raise_for_status()
            for part in r.iter_bytes():
                data += part
                if len(data) > MOST:
                    raise PluginError(tr("Diese Datei ist zu groß.", "This file is too large."))
    except httpx.HTTPError:
        raise PluginError(tr("Die Liste der Plugins ist gerade nicht erreichbar.", "The list of plugins cannot be reached right now.")) from None
    return data


def _entries() -> dict[str, dict[str, Any]]:
    try:
        found = json.loads(_get("main/index.json"))["plugins"]
        return {p["name"]: p for p in found if NAME.fullmatch(p["name"]) and TAG.fullmatch(p["tag"]) and all(isinstance(p[k], str) for k in ("title", "about", "rights", "version"))
                and all(isinstance(p["sha256"][f], str) for f in FILES) and isinstance(p["api"], int)}
    except (ValueError, KeyError, TypeError):
        raise PluginError(tr("Die Liste der Plugins ist nicht lesbar.", "The list of plugins cannot be read.")) from None


def offered() -> list[dict[str, Any]]:
    """The list, for the display. Asks GitHub."""
    have = manifests()
    return [{**{k: p[k] for k in ("name", "title", "about", "rights", "version")}, "works": p["api"] == API, "here": have[n]["version"] if n in have else ""} for n, p in _entries().items()]


def add(name: str) -> None:
    """Load a plugin, or its new version. It stays off until the user switches it on."""
    if not (p := _entries().get(name)):
        raise PluginError(tr(f"Es gibt kein Plugin {name}.", f"There is no plugin called {name}."))
    if p["api"] != API:
        raise PluginError(tr("Dieses Plugin passt nicht zu dieser Version von Hokusai. Aktualisiere Hokusai.", "This plugin does not fit this version of Hokusai. Update Hokusai."))
    files = {f: _get(f"{p['tag']}/{name}/{f}") for f in FILES}
    for f, data in files.items():
        if hashlib.sha256(data).hexdigest() != p["sha256"][f]:
            raise PluginError(tr("Die Prüfsumme stimmt nicht. Das Plugin wurde nicht geladen.", "The checksum is wrong. The plugin was not added."))
    new, to = _folder() / f".{name}.new", _folder() / name
    shutil.rmtree(new, ignore_errors=True)
    new.mkdir(parents=True)
    for f, data in files.items():
        (new / f).write_bytes(data)
    if to.exists():
        shutil.rmtree(to)
    new.rename(to)


def remove(name: str) -> None:
    """The plugin and everything the user typed for it."""
    _manifest(name)
    _write(name, None)
    shutil.rmtree(_folder() / name)


def _folder() -> Path:
    return data_dir() / "plugins"


def manifests() -> dict[str, dict[str, Any]]:
    out = {}
    for f in sorted(_folder().glob("*/plugin.toml")):
        try:
            m = tomllib.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if NAME.fullmatch(f.parent.name) and m.get("name") == f.parent.name and m.get("api") == API:
            out[m["name"]] = m
    return out


def _manifest(name: str) -> dict[str, Any]:
    if name not in (all := manifests()):
        raise PluginError(tr(f"Das Plugin {name} ist nicht geladen.", f"The plugin {name} has not been added."))
    return all[name]


def _code(name: str) -> Any:
    _manifest(name)
    file = _folder() / name / "plugin.py"
    module = types.ModuleType(f"hokusai_plugin_{name.replace('-', '_')}")
    module.__file__ = str(file)
    exec(compile(file.read_bytes(), str(file), "exec"), module.__dict__)  # noqa: S102 - the user added it
    return module


# -- settings -------------------------------------------------------------------------------
def _file() -> Path:
    return data_dir() / "plugins.json"


def _read() -> dict[str, dict[str, Any]]:
    try:
        d = json.loads(_file().read_text(encoding="utf-8"))
        return {k: v for k, v in d.items() if isinstance(v, dict)} if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(name: str, state: dict[str, Any] | None) -> None:
    all = {k: v for k, v in {**_read(), name: state}.items() if v is not None}
    new = _file().with_suffix(".new")
    new.unlink(missing_ok=True)
    with os.fdopen(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:
        json.dump(all, f, indent=2)
    os.replace(new, _file())


def shown() -> list[dict[str, Any]]:
    """For the display. Of a secret only whether there is one, never its value."""
    have, out = _read(), []
    for name, m in manifests().items():
        s = have.get(name, {})
        values = s.get("settings") or {}
        out.append({"name": name, "title": m["title"], "about": m["about"], "rights": m["rights"], "version": m["version"], "share": m.get("share", ""), "more": m.get("more"), "on": bool(s.get("on")), "models": [x["id"] for x in s.get("models") or []],
                    "fields": [{**f, "secret": bool(f.get("secret")), "optional": bool(f.get("optional")), "more": bool(f.get("more")), "set": bool(values.get(f["key"])), "value": "" if f.get("secret") else values.get(f["key"], "")} for f in m["field"]]})
    return out


def switch_on(name: str, given: dict[str, Any]) -> list[dict[str, Any]]:
    """Save the settings, try them, and switch on only when it works. An empty secret keeps the saved one."""
    m, old = _manifest(name), _read().get(name, {})
    known = old.get("settings") or {}
    settings = {f["key"]: str(given.get(f["key"]) or ("" if f["key"] in given and not f.get("secret") else known.get(f["key"], ""))).strip() for f in m["field"]}
    if missing := [f["label"] for f in m["field"] if not settings[f["key"]] and not f.get("optional")]:
        raise PluginError(tr(f"Es fehlt: {', '.join(missing)}.", f"Missing: {', '.join(missing)}."))
    where = next((f["key"] for f in m["field"] if not f.get("secret")), None)
    if where and settings[where] != known.get(where):  # a saved secret never goes to another place
        settings.update({f["key"]: str(given.get(f["key"]) or "").strip() for f in m["field"] if f.get("secret")})
    rest = {k: v for k, v in old.items() if k == "share"}
    _write(name, {**rest, "on": False, "settings": settings, "models": []})
    models = _code(name).check(settings)
    _write(name, {**rest, "on": True, "settings": settings, "models": models})
    return models


def look(name: str) -> dict[str, Any] | None:
    """How the other PC is doing now. Asks it, so this can take seconds. None: the plugin cannot tell."""
    state, code = _read().get(name, {}), _code(name)
    return code.look(state["settings"]) if state.get("on") and hasattr(code, "look") else None


def switch_off(name: str) -> None:
    _manifest(name)
    _write(name, {**_read().get(name, {}), "on": False})


# -- a model of this PC for others ----------------------------------------------------------
def helper(command: list[str], **how: Any) -> subprocess.Popen:
    from atelier.server import _die_with_parent, _windows_job_assign
    if sys.platform == "win32":
        p = subprocess.Popen(command, creationflags=0x0800_0000, **how)
        _windows_job_assign(p)
        return p
    return subprocess.Popen(command, **({"preexec_fn": _die_with_parent} if sys.platform.startswith("linux") else {}), **how)


def share_keys(name: str, fresh: bool = False) -> dict[str, str]:
    """What makes the code. It stays the same until the user wants a new one, which makes the old code useless."""
    if not _manifest(name).get("share"):
        raise PluginError(tr(f"Das Plugin {name} kann kein Modell teilen.", f"The plugin {name} cannot share a model."))
    state = _read().get(name, {})
    if fresh or not state.get("share"):
        state["share"] = {"key": secrets.token_urlsafe(24), "seed": secrets.token_hex(32)}
        _write(name, state)
    return state["share"]


def share(name: str, port: int, keys: dict[str, str]) -> Any:
    if offline.report()["active"]:
        raise PluginError(tr("Im Offline-Modus lässt sich kein Modell teilen.", "Offline mode cannot share a model."))
    return _code(name).share(port, keys["key"], keys["seed"])


# -- models ---------------------------------------------------------------------------------
def models() -> list[dict[str, Any]]:
    """Models of the plugins that are on, as of the last contact: listing them must not wait for a network."""
    have = _read()
    return [{**x, "name": f"{x['id']}@{name}", "plugin": name, "title": m["title"]} for name, m in manifests().items() if have.get(name, {}).get("on") for x in have[name].get("models") or []]


def connect(model: dict[str, Any], began: Callable[[Any], None] = lambda link: None) -> tuple[Any, dict[str, Any]]:
    """A link to this model, and what the other side says about it now."""
    name = model["plugin"]
    state = _read().get(name, {})
    link, now = _code(name).connect(state["settings"], model["id"], began)
    try:
        if not any(x["id"] == model["id"] for x in now):  # a server of the user has another model now
            _write(name, {**state, "models": now})
        if found := next((x for x in now if x["id"] == model["id"]), None):
            return link, found
        raise PluginError(tr(f"Dort läuft jetzt ein anderes Modell: {', '.join(x['id'] for x in now) or 'keines'}. Wähle es in der Liste.",
                             f"Another model runs there now: {', '.join(x['id'] for x in now) or 'none'}. Choose it in the list."))
    except BaseException:
        link.stop()
        raise
