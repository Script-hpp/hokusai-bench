"""Models in a format our engine cannot read are found before a download and before a start."""
import struct

import httpx
import pytest

from atelier import darwin, hub, llamacpp, models, quantpeek
from atelier.config import load_config
from atelier.detect import gguf


def blob(*kinds: int) -> bytes:
    def text(s):
        return struct.pack("<Q", len(s)) + s.encode()
    out = b"GGUF" + struct.pack("<IQQ", 3, len(kinds), 2)
    out += text("general.architecture") + struct.pack("<I", 8) + text("m")
    out += text("tokenizer.chat_template") + struct.pack("<I", 8) + text("x")
    for i, kind in enumerate(kinds):
        out += text(f"blk.{i}.attn_q.weight") + struct.pack("<IQIQ", 1, 64, kind, 64 * i)
    return out + b"\0" * (-len(out) % 32) + b"\0" * 64 * len(kinds)


@pytest.fixture
def english(monkeypatch):
    monkeypatch.setenv("ATELIER_LANG", "en")


def test_types_the_engine_reads():
    assert gguf.foreign_type([0, 12, 30, 43]) is None
    assert gguf.foreign_type([0, 10102]) == 10102 and gguf.foreign_type([44]) == 44
    assert gguf.foreign_type([31]) == 31  # removed from llama.cpp


def test_the_reason_names_magnitude(english, monkeypatch):
    cfg = load_config()
    monkeypatch.setattr(llamacpp, "managed_bin_dirs", lambda: ["/x"])
    assert llamacpp.blocked(None, cfg) is None
    assert "only Magnitude can read" in llamacpp.blocked(10102, cfg) and "tensor type 50" in llamacpp.blocked(50, cfg)
    monkeypatch.setattr(llamacpp, "managed_bin_dirs", lambda: [])  # an own build may know newer types
    assert llamacpp.blocked(50, cfg) is None and llamacpp.blocked(10102, cfg)


def test_a_local_model_is_shown_but_not_started(tmp_path, english, monkeypatch):
    from atelier.euler import studio
    (tmp_path / "models").mkdir()
    (tmp_path / "models" / "a-EQ2.gguf").write_bytes(blob(0, 10102))
    (tmp_path / "models" / "b-Q4_K_M.gguf").write_bytes(blob(0, 12))
    monkeypatch.setattr(studio, "data_dir", lambda: tmp_path)
    monkeypatch.setattr("atelier.detect.model_dirs", lambda cfg: [tmp_path / "models"])
    monkeypatch.setattr(gguf, "ollama_dirs", lambda extra=None: [])
    monkeypatch.setattr(studio.Studio, "free_mb", staticmethod(lambda: 64000.0))
    s = studio.Studio(load_config())
    found = {m["name"]: m for m in s.usable()}
    assert not found["a-EQ2"]["fits"] and found["b-Q4_K_M"]["fits"] and not found["b-Q4_K_M"]["blocked"]
    with pytest.raises(studio.Refused, match="only Magnitude"):
        s.load("a-EQ2")
    memory = {"ram_total_mb": 64000, "unified": True, "gpus": []}
    assert [g["name"] for g in darwin.contenders(s.models(), load_config(), memory, "balanced")] == ["b-Q4_K_M"]


def repo(monkeypatch, tmp_path, blobs):
    def handler(req):
        lo, hi = map(int, req.headers["Range"].removeprefix("bytes=").split("-"))
        return httpx.Response(206, content=blobs[req.url.path.rsplit("/", 1)[1]][lo:hi + 1])
    files = [hub.RepoFile(n, [n], len(b), [""], gguf.quant_from_name(n), part_sizes=[len(b)]) for n, b in blobs.items()]
    info = hub.RepoInfo(repo="o/a", revision="r" * 40, gated=False, license=None, files=files)
    monkeypatch.setattr(hub, "client", lambda timeout=30: httpx.Client(transport=httpx.MockTransport(handler)))
    monkeypatch.setattr(hub, "repo_info", lambda *a, **k: info)
    monkeypatch.setattr(darwin, "data_dir", lambda: tmp_path)


def test_no_download_of_a_foreign_format(tmp_path, english, monkeypatch):
    repo(monkeypatch, tmp_path, {"a-EQ2.gguf": blob(10102)})
    cfg = load_config()
    cfg["paths"]["download_dir"] = str(tmp_path / "models")
    with pytest.raises(hub.HubError, match="only Magnitude"):
        models.pull(cfg, "o/a")
    assert not (tmp_path / "models").exists()
    with pytest.raises(darwin.NoneReadable):
        darwin.versions("o/a")


def test_readable_versions_stay(tmp_path, monkeypatch):
    repo(monkeypatch, tmp_path, {"a-EQ2.gguf": blob(10102), "a-Q4_K_M.gguf": blob(12)})
    assert [v["name"] for v in darwin.versions("o/a")] == ["a-Q4_K_M.gguf"]
    assert [v["name"] for v in darwin.versions("o/a")] == ["a-Q4_K_M.gguf"]  # from the cache


def test_split_files_are_read_together(tmp_path):
    for i, kind in enumerate((12, 10103), 1):
        (tmp_path / f"a-{i:05d}-of-00002.gguf").write_bytes(blob(kind))
    assert gguf.inspect(tmp_path / "a-00001-of-00002.gguf").foreign_type == 10103
    assert quantpeek.peek_local([tmp_path / "a-00001-of-00002.gguf"])["bytes"] == 64


def test_the_engine_log_gives_the_same_reason(tmp_path, english):
    from atelier.server import LlamaServer
    log = tmp_path / "s.log"
    log.write_text("E gguf_init_from_reader: tensor 'token_embd.weight' has invalid ggml type 10102. should be in [0, 44)\n")
    assert "only Magnitude" in str(LlamaServer("x", [], log)._failure())
