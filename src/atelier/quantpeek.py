"""What is inside a quantized model that is not on this PC yet?

A GGUF file starts with a list of its tensors. Hugging Face serves parts of a file, so the list can be
read without downloading the model: a few MB for the first version of a repo, some 100 KB for every
further one. The list gives the exact bytes of every tensor, and from that follow
- the size of the parts that matter for the split between graphics memory and RAM,
- the bytes read per token (decides the speed),
- the expected loss of quality: every bit less per weight makes the rounding error about four times
  larger, so the loss of a version is the mean of 4^-bits over all weights (`noise`).
`noise` only ranks versions of the same model. It says nothing about other models.
"""

from __future__ import annotations

import io
import struct
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import httpx

from atelier import hub
from atelier.detect.gguf import CPU_TENSORS, GGUFError, _read, _read_str, _read_value, foreign_type

FIRST = 12 * 2**20     # vocabulary of a large model included
LIMIT = 96 * 2**20
AROUND = 1 << 16       # the metadata of two versions of a model differ by a few hundred bytes


class _Short(Exception):
    """The part that was read ends before the list does."""


def _tensors(fh: io.BytesIO, count: int) -> list[tuple[str, int, int, int]]:
    """[(name, weights, offset, type)]"""
    out = []
    try:
        for _ in range(count):
            name = _read_str(fh)
            n = 1
            for _ in range(_read(fh, "<I")):
                n *= _read(fh, "<Q")
            kind = _read(fh, "<I")
            out.append((name, n, _read(fh, "<Q"), kind))
    except (GGUFError, struct.error) as exc:
        raise _Short from exc
    return out


def parse(data: bytes) -> dict[str, Any]:
    """Start of a GGUF file: metadata, tensors, and where the list of tensors starts and ends."""
    fh = io.BytesIO(data)
    if fh.read(4) != b"GGUF":
        raise GGUFError("not a GGUF file")
    try:
        _read(fh, "<I")
        count, n_kv = _read(fh, "<Q"), _read(fh, "<Q")
        meta = {}
        for _ in range(n_kv):
            key = _read_str(fh)
            meta[key] = _read_value(fh, _read(fh, "<I"), keep_arrays=False)
    except (GGUFError, struct.error) as exc:
        raise _Short from exc
    start = fh.tell()
    return {"meta": meta, "count": count, "start": start, "tensors": _tensors(fh, count), "end": fh.tell()}


def sizes(tensors: list[tuple[str, int, int, int]], end: int, file_size: int, align: int = 32) -> list[tuple[str, int, int]]:
    """[(name, weights, bytes)], from the distance to the next tensor."""
    data_len = file_size - -(-end // align) * align
    order = sorted(tensors, key=lambda t: t[2])
    stops = [t[2] for t in order[1:]] + [data_len]
    return [(name, n, max(0, stop - off)) for (name, n, off, _), stop in zip(order, stops)]


def summary(rows: list[tuple[str, int, int]], meta: dict[str, Any]) -> dict[str, Any]:
    arch = meta.get("general.architecture")
    experts, used = meta.get(f"{arch}.expert_count") or 0, meta.get(f"{arch}.expert_used_count") or 0
    out = {"params": 0, "bytes": 0, "expert_bytes": 0, "cpu_bytes": 0, "embed_bytes": 0, "core_bytes": 0, "expert_read": used / experts if experts else 0.0, "active_bytes": 0.0, "noise": 0.0,
           "blocks": int(meta.get(f"{arch}.block_count") or 0), "moe": bool(experts and used)}
    weights = 0
    for name, n, size in rows:
        out["params"] += n
        out["bytes"] += size
        if name.startswith(CPU_TENSORS):
            out["cpu_bytes"] += size
            continue
        if "_exps" in name:
            out["expert_bytes"] += size
        elif name.startswith("token_embd"):   # only one row is read per token, llama.cpp keeps it in RAM
            out["embed_bytes"] += size
        else:
            out["core_bytes"] += size
        if n >= 1 << 16:   # norms and biases always stay precise
            out["noise"] += n * 4.0 ** -(size * 8 / n)
            weights += n
    out["noise"] /= max(1, weights)
    out["active_bytes"] = out["core_bytes"] + out["expert_bytes"] * out["expert_read"]
    out["bits"] = out["bytes"] * 8 / max(1, out["params"])
    return out


def _range(c: httpx.Client, url: str, start: int, stop: int) -> bytes:
    """Bytes start..stop-1. The stream is closed if the server sends the whole file instead."""
    with c.stream("GET", url, headers={"Range": f"bytes={start}-{stop - 1}"}) as r:
        if r.status_code != 206:
            raise hub.HubError(hub.tr(f"Dateikopf nicht lesbar (HTTP {r.status_code})", f"Could not read the file header (HTTP {r.status_code})"))
        return r.read()


def _whole(c: httpx.Client, url: str, size: int) -> dict[str, Any]:
    want, data = FIRST, b""
    while True:
        data += _range(c, url, len(data), min(size, want))
        try:
            return parse(data)
        except _Short:
            if want >= min(size, LIMIT):
                raise GGUFError("header too large") from None
            want *= 2


def _near(c: httpx.Client, url: str, size: int, like: dict[str, Any]) -> dict[str, Any] | None:
    """The list of another version: same first tensor, almost the same place."""
    lo = max(0, like["start"] - AROUND)
    data = _range(c, url, lo, min(size, like["end"] + AROUND))
    name = like["tensors"][0][0].encode()
    at = data.find(struct.pack("<Q", len(name)) + name)
    if at < 0:
        return None
    fh = io.BytesIO(data[at:])
    try:
        rows = _tensors(fh, like["count"])
    except _Short:
        return None
    if [r[:2] for r in rows] != [r[:2] for r in like["tensors"]]:
        return None
    return {**like, "tensors": rows, "end": lo + at + fh.tell()}


def peek(repo: str, files: list[hub.RepoFile], revision: str = "main", c: httpx.Client | None = None) -> dict[str, dict[str, Any]]:
    """file name -> summary. Versions that cannot be read are left out."""
    c = c or hub.client()

    def url(name: str) -> str:
        return f"{hub.HF}/{repo}/resolve/{revision}/{name}"

    def read(f: hub.RepoFile, like: dict[str, Any] | None) -> tuple[dict[str, Any], dict[str, Any]]:
        rows, head, types = [], None, set()
        for name, size in zip(f.parts, f.part_sizes):
            h = _near(c, url(name), size, like) if like and len(f.parts) == 1 else None
            h = h or _whole(c, url(name), size)
            head = head or h
            types |= {t[3] for t in h["tensors"]}
            align = head["meta"].get("general.alignment")
            rows += sizes(h["tensors"], h["end"], size, align if isinstance(align, int) and align > 0 else 32)
        return {**summary(rows, head["meta"]), "foreign_type": foreign_type(types)}, head

    out: dict[str, dict[str, Any]] = {}
    first = next((f for f in files if len(f.parts) == 1), None)
    like = None
    if first:
        out[first.name], like = read(first, None)

    def safe(f: hub.RepoFile) -> tuple[str, dict[str, Any] | None]:
        try:
            return f.name, read(f, like)[0]
        except (httpx.HTTPError, hub.HubError, GGUFError):
            return f.name, None
    with ThreadPoolExecutor(8) as pool:
        out.update((n, s) for n, s in pool.map(safe, [f for f in files if f is not first]) if s)
    return out


def peek_local(paths: list[Path]) -> dict[str, Any]:
    rows, meta = [], {}
    for p in paths:
        with open(p, "rb") as fh:
            data = b""
            while True:
                data += fh.read(FIRST)
                try:
                    h = parse(data)
                    break
                except _Short:
                    if len(data) >= min(p.stat().st_size, LIMIT):
                        raise GGUFError("header too large") from None
        meta = meta or h["meta"]
        align = meta.get("general.alignment")
        rows += sizes(h["tensors"], h["end"], p.stat().st_size, align if isinstance(align, int) and align > 0 else 32)
    return summary(rows, meta)
