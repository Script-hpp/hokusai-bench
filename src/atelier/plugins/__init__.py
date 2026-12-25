"""Plugins: parts that only some people need. Each is a folder here with a plugin.toml and a plugin.py, and off until
the user switches it on. The code of a plugin that is off is never imported.

A plugin that brings models has two functions:
    check(settings) -> [{"id", "ctx", "thinks"}]            the models it offers right now
    connect(settings, model id, began) -> link, models      link has .base_url, .key, .alive() and .stop(). began(link) is
                                                            called at once, so that the user can stop a long start

Only plugins that ship with Hokusai are read. Settings live in <data>/plugins.json, readable by the user alone.
"""

from __future__ import annotations

import importlib
import json
import os
import tomllib
from pathlib import Path
from typing import Any, Callable

from atelier.config import data_dir
from atelier.hub import tr

HERE = Path(__file__).parent


class PluginError(Exception):
    """A sentence for the user."""


def _file() -> Path:
    return data_dir() / "plugins.json"


def _read() -> dict[str, dict[str, Any]]:
    try:
        d = json.loads(_file().read_text(encoding="utf-8"))
        return {k: v for k, v in d.items() if isinstance(v, dict)} if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(name: str, state: dict[str, Any]) -> None:
    new = _file().with_suffix(".new")
    new.unlink(missing_ok=True)
    with os.fdopen(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:
        json.dump({**_read(), name: state}, f, indent=2)
    os.replace(new, _file())


def manifests() -> dict[str, dict[str, Any]]:
    return {(m := tomllib.loads(f.read_text(encoding="utf-8")))["name"]: {**m, "folder": f.parent.name} for f in sorted(HERE.glob("*/plugin.toml"))}


def _manifest(name: str) -> dict[str, Any]:
    if name not in (all := manifests()):
        raise PluginError(tr(f"Es gibt kein Plugin {name}.", f"There is no plugin called {name}."))
    return all[name]


def _code(name: str) -> Any:
    return importlib.import_module(f"atelier.plugins.{_manifest(name)['folder']}.plugin")


def shown() -> list[dict[str, Any]]:
    """For the display. Of a secret only whether there is one, never its value."""
    have, out = _read(), []
    for name, m in manifests().items():
        s = have.get(name, {})
        values = s.get("settings") or {}
        out.append({"name": name, "title": m["title"], "about": m["about"], "rights": m["rights"], "on": bool(s.get("on")), "models": [x["id"] for x in s.get("models") or []],
                    "fields": [{**f, "secret": bool(f.get("secret")), "optional": bool(f.get("optional")), "set": bool(values.get(f["key"])), "value": "" if f.get("secret") else values.get(f["key"], "")} for f in m["field"]]})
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
    _write(name, {"on": False, "settings": settings, "models": []})
    models = _code(name).check(settings)
    _write(name, {"on": True, "settings": settings, "models": models})
    return models


def switch_off(name: str, forget: bool = False) -> None:
    _manifest(name)
    _write(name, {} if forget else {**_read().get(name, {}), "on": False})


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
