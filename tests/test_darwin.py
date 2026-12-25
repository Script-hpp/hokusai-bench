import struct

import httpx
import pytest

from atelier import darwin, hub, quantpeek
from atelier.config import load_config


def gguf(bits: int, pad: int = 0) -> bytes:
    """Two experts layers, one dense tensor and the embedding; `bits` for the experts."""
    def text(s):
        return struct.pack("<Q", len(s)) + s.encode()
    kv = [("general.architecture", 8, text("m")), ("m.expert_count", 4, struct.pack("<I", 8)),
          ("m.expert_used_count", 4, struct.pack("<I", 2)), ("m.block_count", 4, struct.pack("<I", 2)), ("note", 8, text("x" * pad))]
    n = 1 << 17
    tensors = [("token_embd.weight", n, 8), ("blk.0.attn_q.weight", n, 8), ("blk.0.ffn_up_exps.weight", n, bits), ("blk.1.ffn_up_exps.weight", n, bits)]
    out, off = b"GGUF" + struct.pack("<IQQ", 3, len(tensors), len(kv)), 0
    for k, t, v in kv:
        out += text(k) + struct.pack("<I", t) + v
    for name, count, b in tensors:
        out += text(name) + struct.pack("<IQIQ", 1, count, 0, off)
        off += count * b // 8
    return out + b"\0" * (-len(out) % 32) + b"\0" * off


def test_peek_reads_versions_without_download():
    blobs = {"a-Q4_K_M.gguf": gguf(4), "a-Q2_K.gguf": gguf(2, pad=300)}
    asked = []

    def handler(req):
        lo, hi = map(int, req.headers["Range"].removeprefix("bytes=").split("-"))
        asked.append((lo, hi))
        return httpx.Response(206, content=blobs[req.url.path.rsplit("/", 1)[1]][lo:hi + 1])
    files = [hub.RepoFile(n, [n], len(b), [""], n[2:-5], part_sizes=[len(b)]) for n, b in blobs.items()]
    with httpx.Client(transport=httpx.MockTransport(handler)) as c:
        got = quantpeek.peek("o/a", files, c=c)
    four, two = got["a-Q4_K_M.gguf"], got["a-Q2_K.gguf"]
    n = 1 << 17
    assert four["expert_bytes"] == n and two["expert_bytes"] == n // 2 and four["embed_bytes"] == four["core_bytes"] == n
    assert four["active_bytes"] == n + n / 4 and four["moe"] and two["noise"] > 10 * four["noise"]
    assert len(asked) == 2


def test_peek_refuses_a_server_that_sends_everything():
    f = hub.RepoFile("a.gguf", ["a.gguf"], 10**9, [""], "Q4_K_M", part_sizes=[10**9])
    with httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, content=b"GGUF"))) as c, pytest.raises(hub.HubError):
        quantpeek.peek("o/a", [f], c=c)


def version(quant, gb, noise, core=2.0):
    g = 1e9
    return {"quant": quant, "name": quant, "bytes": gb * g, "bits": 4.0, "cpu_bytes": 0, "embed_bytes": 0, "core_bytes": core * g,
            "expert_bytes": (gb - core) * g, "expert_read": 1 / 32, "active_bytes": core * g + (gb - core) * g / 32, "noise": noise, "moe": True}


VERSIONS = [version("Q2", 12.3, .029), version("Q3", 16.8, .0095), version("Q4", 22.4, .0013), version("Q8", 36.9, .00001)]


def test_unified_memory_takes_the_most_precise_that_fits():
    rows = darwin.rank(VERSIONS, load_config(), {"unified": True, "ram_total_mb": 31443, "gpus": []}, measured={"Q3": 34.1})
    assert rows[0]["quant"] == "Q4" and rows[-1]["quant"] == "Q8" and not rows[-1]["fits"]
    assert next(r for r in rows if r["quant"] == "Q3")["tps_source"] == "measured" and 25 < rows[0]["tps"] < 34
    assert "Q8" in darwin.reason(rows[0], rows)


def test_split_puts_what_every_token_needs_on_the_card():
    p = darwin.place(VERSIONS[2], 12288)
    assert p["card"] == pytest.approx(10240 * 2**20) and p["card"] + p["ram"] == pytest.approx(22.4e9)
    assert p["ram_read"] < 0.5e9 < 2e9 < p["card_read"]
    small = darwin.place(VERSIONS[2], 3072)
    assert small["ram_read"] > p["ram_read"]
    memory = {"unified": False, "ram_total_mb": 32000, "gpus": [{"vram_total_mb": 12288}]}
    rows = darwin.rank(VERSIONS, load_config(), memory)
    assert rows[0]["quant"] == "Q4" and rows[0]["tps"] is None   # nothing measured here: no invented speed


def test_pick_takes_the_strongest_that_is_fast_enough():
    field = [{"name": n} for n in ("qwen4-35b-a3b", "gemma4-26b-a4b", "qwen3-4b", "somebody-7b")]
    speeds = {"qwen4-35b-a3b": 9.0, "gemma4-26b-a4b": 20.0, "qwen3-4b": 40.0, "somebody-7b": 50.0}
    win, why = darwin.pick(speeds, field, "balanced")
    assert win == "gemma4-26b-a4b" and set(why) == set(speeds)
    assert darwin.pick(speeds, field, "strong")[0] == "qwen4-35b-a3b" and darwin.pick(speeds, field, "fast")[0] == "qwen3-4b"
    assert darwin.pick({"qwen3-4b": 3.0}, field, "fast")[0] == "qwen3-4b"   # nothing is fast enough: the fastest
    assert darwin.pick({}, field, "fast") == (None, {})


def test_compete_reuses_measurements_and_tells_the_whole_story(monkeypatch, tmp_path):
    from atelier import detect, runner, speed, tuning
    g = {"path": "/m/a.gguf", "name": "qwen3-4b", "file_size": 2 * 2**30, "chat_template": True, "quant": "Q4_K_M", "row": {}}
    old = {"created": "2026-12-22T10:00:00", "chosen": {"tg_tps": 40.0, "threads": 0}, "trials": [{"ok": True, "turn_s": 9.0}, {"ok": True, "turn_s": 8.0}]}
    monkeypatch.setattr(darwin, "data_dir", lambda: tmp_path)
    monkeypatch.setattr(darwin.models, "memory", lambda: {"ram_total_mb": 32000, "unified": True, "gpus": []})
    monkeypatch.setattr(detect, "detect", lambda cfg: {"llama_cpp": {"bench": "b", "devices": [{"name": "X"}]}, "device_profile_hash": "h", "models": [g], "power": {"battery": None}})
    monkeypatch.setattr(darwin, "contenders", lambda *a: [g, {**g, "name": "big"}])
    monkeypatch.setattr(tuning.TuningStore, "get", lambda self, key: old if "qwen3-4b" in key else None)
    monkeypatch.setattr(runner, "ram_need_mb", lambda *a, **k: 1000)
    monkeypatch.setattr(speed, "llama_bench", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("no")))
    seen = []
    assert darwin.compete(load_config(), "balanced", lambda event, **d: seen.append((event, d)), offline=True) == 0
    events = [e for e, _ in seen if e != "memory"]
    assert events == ["probe", "models", "measure", "measured", "measure", "measured", "winner", "versions", "tuning", "trial", "trial", "result"]
    last = seen[-1][1]
    assert last["name"] == "qwen3-4b" and last["first_turn"] == 9.0 and last["turn"] == 8.0 and seen[0][1]["laptop"] is False
    darwin.use("qwen3-4b")
    assert darwin.chosen() == "qwen3-4b"


def test_quality_comes_from_our_tests_or_is_missing():
    got = darwin.quality(["qwen3.6-35b-a3b", "qwen4-35b-a3b-ud-q2_k_xl", "somebody-7b"])
    assert len(got["qwen3.6-35b-a3b"]["tasks"]) >= 8 and got["qwen4-35b-a3b-ud-q2_k_xl"]["place"] == 1
    assert got["somebody-7b"] == {"tasks": {}, "place": None, "of": 7}


def test_speed_of_an_unknown_model_comes_from_models_measured_here():
    memory = {"unified": True, "ram_total_mb": 31443, "gpus": []}
    slow, fast = (darwin.rank(VERSIONS, load_config(), memory, pace_=p)[0] for p in (0.8, 1.2))
    assert slow["tps_source"] == "similar" and fast["tps"] == pytest.approx(slow["tps"] * 1.5, rel=0.02)
    known = darwin.rank(VERSIONS, load_config(), memory, measured={"Q3": 34.1}, pace_=9.0)   # its own versions count more
    assert known == darwin.rank(VERSIONS, load_config(), memory, measured={"Q3": 34.1})


def test_nvfp4_is_only_recommended_on_nvidia():
    both = [{**VERSIONS[0], "quant": "Q4_K_XL"}, {**VERSIONS[0], "quant": "NVFP4", "noise": VERSIONS[0]["noise"] * 0.9}]
    first = lambda gpu, **kw: darwin.rank(both, load_config(), {"unified": False, "ram_total_mb": 64000, "gpus": [{"name": gpu, "vram_total_mb": 16384}]}, **kw)[0]["quant"]  # noqa: E731
    assert first("NVIDIA GeForce RTX 5080") == "NVFP4" and first("AMD Radeon RX 9070") == "Q4_K_XL"
    assert first("AMD Radeon RX 9070", measured={"NVFP4": 30.0}) == "NVFP4"   # measured here: no reason to doubt it
