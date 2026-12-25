import os
import hashlib
import dataclasses
import json

import httpx
import pytest

from atelier import hub, models
from atelier.config import DEFAULTS


def tree(*entries):
    return [{"type": "file", "path": p, "size": s, "lfs": {"oid": h}} for p, s, h in entries]


def test_group_files_joins_split_parts_and_sorts_models_first():
    files = hub.group_files(tree(
        ("mmproj-F16.gguf", 900, "m"),
        ("big/Model-Q8_0-00002-of-00002.gguf", 50, "b"),
        ("big/Model-Q8_0-00001-of-00002.gguf", 100, "a"),
        ("Model-Q4_K_M.gguf", 70, "c"),
        ("half/Other-00001-of-00003.gguf", 10, "x"),  # incomplete upload: skipped
        ("README.md", 1, ""),
    ))
    assert [f.kind for f in files] == ["model", "model", "mmproj"]
    split = files[1]
    assert split.parts == ["big/Model-Q8_0-00001-of-00002.gguf", "big/Model-Q8_0-00002-of-00002.gguf"]
    assert split.size == 150 and split.part_sizes == [100, 50] and split.sha256 == ["a", "b"]
    assert split.quant == "Q8_0"


def test_pick_file_prefers_q4_k_m_and_matches_quant():
    info = hub.RepoInfo("o/r", "0" * 40, files=hub.group_files(tree(
        ("M-Q2_K.gguf", 10, ""), ("M-Q4_K_M.gguf", 20, ""), ("M-UD-Q4_K_XL.gguf", 22, ""))))
    assert hub.pick_file(info, None).name == "M-Q4_K_M.gguf"
    assert hub.pick_file(info, "q2_k").name == "M-Q2_K.gguf"
    assert hub.pick_file(info, "ud-q4_k_xl").name == "M-UD-Q4_K_XL.gguf"
    with pytest.raises(hub.HubError):
        hub.pick_file(info, "Q8_0")


def test_helper_files_are_never_recommended():
    info = hub.RepoInfo("o/r", "0" * 40, files=hub.group_files(tree(
        ("dflash-M-Q4_K_M.gguf", 2, ""), ("newhelper-M-Q4_K_M.gguf", 3, ""), ("M-UD-IQ2_S.gguf", 238, ""), ("M-UD-Q3_K_M.gguf", 300, ""))))
    assert [f.kind for f in info.files].count("aux") == 1
    assert hub.pick_file(info, None).name == "M-UD-Q3_K_M.gguf"
    assert hub.pick_file(info, None, lambda size: size < 250).name == "M-UD-IQ2_S.gguf"


def test_repo_name_is_checked():
    for bad in ("../etc", "nur-name", "a/../b"):
        with pytest.raises(hub.HubError):
            hub.check_repo(bad)
    hub.check_repo("Qwen/Qwen3-4B-GGUF")


def test_folder_name():
    assert hub.folder_name("unsloth/Qwen3-1.7B-GGUF", "Q4_K_M") == "qwen3-1.7b-q4_k_m"


def _serve(payload: bytes, honor_range: bool = True):
    def handler(req: httpx.Request) -> httpx.Response:
        rng = req.headers.get("range")
        if rng and honor_range:
            start = int(rng.split("=")[1].rstrip("-"))
            return httpx.Response(206, content=payload[start:])
        return httpx.Response(200, content=payload)
    return httpx.Client(transport=httpx.MockTransport(handler))


@pytest.mark.parametrize("honor_range", [True, False])
def test_download_resumes_and_checks_hash(tmp_path, honor_range):
    payload = bytes(range(256)) * 5000
    sha = hashlib.sha256(payload).hexdigest()
    dest = tmp_path / "m.gguf"
    (tmp_path / "m.gguf.part").write_bytes(payload[:300_000])  # earlier, interrupted download
    seen = []
    digest = hub.download_file(_serve(payload, honor_range), "o/r", "rev", "m.gguf", dest, sha,
                               len(payload), lambda d, t: seen.append(d))
    assert digest == sha and dest.read_bytes() == payload
    assert not (tmp_path / "m.gguf.part").exists()
    if honor_range:
        assert seen[0] > 300_000  # continued, did not start over


def test_download_rejects_wrong_hash(tmp_path):
    with pytest.raises(hub.HubError, match="SHA-256"):
        hub.download_file(_serve(b"abc"), "o/r", "rev", "m.gguf", tmp_path / "m.gguf", "0" * 64, 3)
    assert not (tmp_path / "m.gguf").exists() and not (tmp_path / "m.gguf.part").exists()


def test_reference_set_is_complete():
    ref = models.reference_set()
    ids = [m.id for m in ref["models"]]
    assert len(ids) == len(set(ids))
    for m in ref["models"]:
        assert len(m.sha256) == 64 and len(m.revision) == 40 and m.size > 0
        assert m.tier in models.TIERS
    assert {m.tier for m in ref["models"] if m.quick} == {"XS", "S", "M", "L"}


def test_fit_levels():
    cfg = DEFAULTS
    assert models.fit(4 * 2**30, cfg, total_mb=32768)["level"] == "ok"
    assert models.fit(30 * 2**30, cfg, total_mb=32768)["level"] == "tight"
    assert models.fit(60 * 2**30, cfg, total_mb=32768)["level"] == "too_big"
    assert models.fit(1, cfg, total_mb=0)["level"] == "unknown"


def test_reference_status_uses_cached_hash(tmp_path, monkeypatch):
    ref = models.reference_set()["models"][0]
    folder = tmp_path / "models" / ref.id
    folder.mkdir(parents=True)
    f = folder / ref.file
    with open(f, "wb") as fh:  # sparse file of the right size
        fh.truncate(ref.size)
    cfg = json.loads(json.dumps(DEFAULTS))
    cfg["paths"]["model_dirs"] = [str(tmp_path / "models")]
    cfg["paths"]["download_dir"] = str(tmp_path / "models")
    row = next(r for r in models.reference_status(cfg) if r["id"] == ref.id)
    assert row["status"] == "unverified"
    models.hash_cache().put(f, ref.sha256)
    row = next(r for r in models.reference_status(cfg) if r["id"] == ref.id)
    assert row["status"] == "ok"
    models.hash_cache().put(f, "0" * 64)
    row = next(r for r in models.reference_status(cfg) if r["id"] == ref.id)
    assert row["status"] == "different"


def test_pull_refuses_offline():
    with pytest.raises(hub.HubError, match="Offline"):
        models.pull(DEFAULTS, "qwen3-4b", offline=True)


def _whoami(status=200):
    def handler(req):
        assert req.headers["authorization"].startswith("Bearer hf_")
        return httpx.Response(status, json={"auth": {"accessToken": {"role": "read"}}})
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_token_saved_private_and_used(monkeypatch):
    monkeypatch.delenv("HF_TOKEN", raising=False)
    tok = "hf_" + "a" * 30
    assert hub.save_token(tok + "\n", _whoami())["role"] == "read"
    path = hub.token_path()
    assert path.read_text(encoding="utf-8") == tok
    if os.name == "posix":
        assert path.stat().st_mode & 0o777 == 0o600
    assert hub.token_status() == {"set": True, "source": "file"}
    assert hub.client().headers["authorization"] == f"Bearer {tok}"
    monkeypatch.setenv("HF_TOKEN", "hf_" + "b" * 30)
    assert hub.get_token() == ("hf_" + "b" * 30, "env")
    monkeypatch.delenv("HF_TOKEN")
    assert hub.delete_token()
    assert hub.token_status()["set"] is False
    assert "authorization" not in hub.client().headers


def test_token_rejected():
    with pytest.raises(hub.HubError, match="hf_"):
        hub.check_token("geheim")
    with pytest.raises(hub.HubError, match="ungültig"):
        hub.save_token("hf_" + "c" * 30, _whoami(401))
    assert not hub.token_path().exists()


def test_pick_file_without_wish_takes_best_fitting():
    info = hub.RepoInfo("o/r", "0" * 40, files=hub.group_files(tree(
        ("M-Q2_K.gguf", 10, ""), ("M-Q4_K_M.gguf", 40, ""), ("M-Q3_K_M.gguf", 25, ""), ("M-BF16.gguf", 5, ""))))
    assert hub.pick_file(info, None, fits=lambda s: s <= 50).name == "M-Q4_K_M.gguf"
    assert hub.pick_file(info, None, fits=lambda s: s <= 30).name == "M-Q3_K_M.gguf"
    assert hub.pick_file(info, None, fits=lambda s: False).name == "M-Q2_K.gguf"


def test_score_compute():
    from atelier import score
    fast = {"pp512@d0": 3000.0, "tg128@d0": 30.0, "pp512@d4096": 3000.0, "tg128@d4096": 30.0}
    res = {"qwen3-1.7b": fast, "qwen3-4b": {**fast, "tg128@d4096": None}}
    s = score.compute(res, {"qwen3-32b": "too_big"})
    assert s["models"]["qwen3-1.7b"]["score"] == round(10 * (30 * 30 * 300 * 300) ** 0.25)  # 949
    assert s["models"]["qwen3-4b"]["score"] is None
    assert s["tiers"]["XS"]["score"] == 949 and s["tiers"]["S"]["status"] == "incomplete"
    assert s["tiers"]["M"]["status"] == "not_measured" and s["tiers"]["XL"]["status"] == "too_big"
    assert s["overall"] == 949 and not s["complete"] and s["missing_tiers"] == ["S", "M", "L"]


def test_needs_split(monkeypatch):
    from atelier import models
    monkeypatch.setattr(models, "pc_memory", lambda: {"unified": False, "gpus": [{"vram_total_mb": 6144}]})
    assert not models.needs_split(3 * 2**30)        # 3 GB model on a 6 GB card: all on the GPU
    assert models.needs_split(5 * 2**30)            # 5 GB + buffers > 6 GB: split with RAM
    monkeypatch.setattr(models, "pc_memory", lambda: {"unified": True, "gpus": []})
    assert not models.needs_split(20 * 2**30) and models.dedicated_vram_mb() == 0


def test_score_own_models_apart():
    from atelier import score
    fast = {"pp512@d0": 3000.0, "tg128@d0": 30.0, "pp512@d4096": 3000.0, "tg128@d4096": 30.0}
    s = score.compute({"qwen3-1.7b": fast, "my-hf-model": fast}, {})
    assert s["models"]["my-hf-model"]["tier"] == "own" and s["models"]["my-hf-model"]["score"] == 949
    assert not s["models"]["my-hf-model"]["reference"]
    assert s["tiers"]["XS"]["models"] == 1 and s["overall"] == 949  # own model not in the total


def _serve_ranges(payload: bytes, honor_range: bool = True, fail_once: set | None = None):
    """Mock CDN with closed ranges (bytes=a-b). fail_once: piece starts that error on the first try."""
    fails = set(fail_once or ())
    seen: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        rng = req.headers.get("range")
        seen.append(rng or "")
        if rng and honor_range:
            a, _, b = rng.split("=")[1].partition("-")
            a, b = int(a), int(b) if b else len(payload) - 1
            if a in fails:
                fails.discard(a)
                raise httpx.ReadError("connection reset")
            return httpx.Response(206, content=payload[a:b + 1])
        return httpx.Response(200, content=payload)
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return client, seen


@pytest.fixture
def small_pieces(monkeypatch):
    monkeypatch.setattr(hub, "PIECE", 1000)
    monkeypatch.setattr(hub, "PARALLEL_MIN", 2000)


def test_parallel_download_in_pieces(tmp_path, small_pieces):
    payload = bytes(range(256)) * 40  # 10 240 bytes = 11 pieces
    sha = hashlib.sha256(payload).hexdigest()
    c, seen = _serve_ranges(payload, fail_once={3000})
    hashed = []
    digest = hub.download_file(c, "o/r", "rev", "m.gguf", tmp_path / "m.gguf", sha, len(payload),
                               connections=4, hash_progress=lambda d, t: hashed.append(d))
    assert digest == sha and (tmp_path / "m.gguf").read_bytes() == payload
    assert sum(1 for r in seen if r) >= 11 and hashed
    assert not list(tmp_path.glob("*.part*"))


def test_parallel_download_resumes_from_state(tmp_path, small_pieces):
    payload = bytes(range(256)) * 40
    sha = hashlib.sha256(payload).hexdigest()
    part = tmp_path / "m.gguf.part"
    part.write_bytes(payload[:2500])
    (tmp_path / "m.gguf.part.json").write_text(json.dumps(
        {"size": len(payload), "piece": 1000, "done": {"0": 1000, "1": 1000, "2": 500}}))
    c, seen = _serve_ranges(payload)
    assert hub.download_file(c, "o/r", "rev", "m.gguf", tmp_path / "m.gguf", sha, len(payload),
                             connections=3) == sha
    assert "bytes=0-999" not in seen and "bytes=2500-2999" in seen


def test_parallel_download_falls_back_without_range(tmp_path, small_pieces):
    payload = bytes(range(256)) * 40
    sha = hashlib.sha256(payload).hexdigest()
    c, _ = _serve_ranges(payload, honor_range=False)
    assert hub.download_file(c, "o/r", "rev", "m.gguf", tmp_path / "m.gguf", sha, len(payload)) == sha
    assert (tmp_path / "m.gguf").read_bytes() == payload


def test_fit_unified_has_no_tight():
    """Unified memory: GPU buffers cannot be paged out, so too big is too big."""
    assert models.fit(30 * 2**30, DEFAULTS, total_mb=32768, unified=True)["level"] == "too_big"
    assert models.fit(4 * 2**30, DEFAULTS, total_mb=32768, unified=True)["level"] == "ok"
    # Qwen4-35B-A3B UD-Q2_K_XL (27.7 GB) on the 30.7 GB test laptop: was killed while loading.
    assert models.fit(27_681_796_384, DEFAULTS, total_mb=31446, unified=True)["level"] == "too_big"


def test_cpu_tensor_args():
    big = {"file_size": 26 * 2**30, "cpu_tensor_bytes": 10 * 2**30}
    assert models.cpu_tensor_args(big) == ["-ot", "per_layer_token_embd=CPU", "-lm", "mmap", "-lzm", "on"]
    assert models.gpu_bytes(big) == 16 * 2**30
    assert models.cpu_tensor_args({"file_size": 1}) == [] and models.gpu_bytes({"file_size": 7}) == 7


def test_the_context_counts_on_the_graphics_card(monkeypatch):
    """Qwen3 14B with 32k tokens on a card with 12 GB: the file fits, the file with the context does not."""
    from atelier import server
    from atelier.config import load_config
    from atelier.detect.gguf import context_bytes
    meta = {"general.architecture": "qwen3", "qwen3.block_count": 40, "qwen3.embedding_length": 5120, "qwen3.attention.head_count": 40,
            "qwen3.attention.head_count_kv": 8, "qwen3.attention.key_length": 128, "qwen3.attention.value_length": 128}
    per = context_bytes(meta)
    assert per * 32768 == 5 * 2**30 and context_bytes({**meta, "general.architecture": "gemma4"}) == 0
    monkeypatch.setattr(models, "memory", lambda: {"unified": False, "gpus": [{"vram_total_mb": 12288, "vram_free_mb": None}]})
    monkeypatch.setattr(models, "_MEM_CACHE", {})
    m = {"name": "m", "path": "/x/none.gguf", "file_size": int(8.6 * 2**30), "context_bytes": per}
    old = {"server_args": ["-lm", "mlock", "--n-cpu-moe", "0"]}
    args = server.server_args(m, load_config(), old, 32768, vision=False)
    assert args[args.index("-ngl") + 1] == "auto" and "--n-cpu-moe" not in args and "mlock" in args
    small = server.server_args(m, load_config(), old, 4096, vision=False)
    assert small[small.index("-ngl") + 1] != "auto" and "--n-cpu-moe" in small
    assert "2560" in server.server_args(m, load_config(), old, 4096, vision=False, careful=True)


def test_qwen4_context_is_known_before_the_first_load(monkeypatch):
    """The careful guess was 64 KB per token. A card with 12 GB then got 7.6 GB at the first load and 9 GB at the second."""
    from atelier.detect.gguf import context_bytes
    q = "qwen4exp."
    meta = {"general.architecture": "qwen4exp", q + "block_count": 41, q + "nextn_predict_layers": 1, q + "embedding_length": 2048, q + "attention.head_count": 16, q + "attention.head_count_kv": 2,
            q + "attention.key_length": 256, q + "attention.value_length": 256, q + "attention.indexer.key_length": 128, q + "full_attention_interval": 4}
    per = context_bytes(meta)
    assert per * 12288 == 300 * 2**20  # llama.cpp's log for this context: 240 MiB and 60 MiB
    monkeypatch.setattr(models, "dedicated_vram_mb", lambda fresh=False: 11500)
    m = {"name": "q", "file_size": int(23.8 * 2**30), "cpu_tensor_bytes": int(10.7 * 2**30), "expert_bytes": int(10.8 * 2**30), "block_count": 41}
    guessed, known = (int(models.split_by_hand({**m, "context_bytes": b}, 32768)[-1]) for b in (0, per))
    assert known <= guessed - 4  # so many layers more on the card


def test_a_full_card_gets_a_second_try(monkeypatch, tmp_path):
    from atelier.euler import studio
    from atelier.server import CardFull
    monkeypatch.setattr(models, "dedicated_vram_mb", lambda fresh=False: 12288)
    monkeypatch.setattr(studio, "emit", lambda *a, **k: None)
    tries = []

    class Server:
        proc = type("P", (), {"poll": lambda self: None, "pid": 0})()

        def __init__(self, careful=False):
            self.careful = careful
            self.log_path = tmp_path / "log"

        def start(self):
            tries.append(self.careful)
            if not self.careful:
                raise CardFull("full")

        def stop(self):
            pass
    s = studio.Studio.__new__(studio.Studio)
    s.stop, s.root, s.loading = __import__("threading").Event(), tmp_path, None
    assert s.started("m", Server).careful and tries == [False, True]


def test_a_model_with_a_table_is_divided_by_hand(monkeypatch):
    """Qwen4 on a card with 12 GB: --fit does nothing beside the -ot for its table."""
    from atelier import server
    from atelier.config import load_config
    gb = 2**30
    qwen4 = {"name": "q", "path": "/x/none.gguf", "file_size": int(23.8 * gb), "cpu_tensor_bytes": int(10.7 * gb), "expert_bytes": int(11.5 * gb), "block_count": 41, "is_moe": True}

    def args(vram, **k):
        monkeypatch.setattr(models, "memory", lambda: {"unified": not vram, "gpus": [{"vram_total_mb": vram, "vram_free_mb": vram}] if vram else []})
        monkeypatch.setattr(models, "_MEM_CACHE", {})
        a = server.server_args(qwen4, load_config(), {"server_args": ["--n-cpu-moe", "0"]}, 32768, vision=False, **k)
        assert "-ot" in a and a.count("-ngl") == 1 and a.count("--n-cpu-moe") <= 1
        return a[a.index("-ngl") + 1], int(a[a.index("--n-cpu-moe") + 1])
    layers, off = args(11500)
    assert layers == "999" and 15 <= off <= 30
    assert args(11500, careful=True) == ("999", 41) and args(24000) == ("99", 0)
    layers, off = args(3000)
    assert off == 41 and int(layers) < 41
    assert args(0)[1] == 0


def test_the_first_model_fits_the_pc():
    from atelier.config import load_config
    names = lambda disk=500 * 2**30, **pc: [m["id"] for m in models.starters(load_config(), free_disk=disk, **pc)]  # noqa: E731
    assert names(total_mb=32000, unified=True) == ["qwen4-35b-a3b-ud-iq2_s", "qwen3.5-9b-q4_k_m"]
    assert names(total_mb=44000, unified=False)[0] == "qwen4-35b-a3b-ud-iq2_s"
    assert names(total_mb=16000, unified=True) == ["qwen3.5-9b-q4_k_m", "qwen3-4b"]
    assert names(total_mb=8000, unified=True) == ["qwen3-1.7b"]
    assert names(total_mb=3000, unified=True) == []
    assert names(disk=10 * 2**30, total_mb=32000, unified=True) == ["qwen3.5-9b-q4_k_m", "qwen3-4b"]


def test_working_model_is_in_the_starter_set_but_not_in_the_score(tmp_path, monkeypatch):
    ref = models.reference_set()
    m = ref["work"][0]
    assert m.quick and m.id not in {x.id for x in ref["models"]} and models.STARTERS[0]["id"] == m.id
    assert sum(size for _, _, size in m.pieces()) == m.size and m.table < m.size
    # Small files instead of 25 GB: Windows really reserves the space.
    m = dataclasses.replace(m, size=300, parts=[{**p, "size": 100} for p in m.parts])
    monkeypatch.setattr(models, "all_references", lambda: [m])
    cfg = json.loads(json.dumps(DEFAULTS))
    cfg["paths"]["model_dirs"] = [str(tmp_path)]
    cfg["paths"]["download_dir"] = str(tmp_path)
    folder = tmp_path / m.id
    folder.mkdir()
    state = lambda: next(r for r in models.reference_status(cfg) if r["id"] == m.id)["status"]  # noqa: E731
    for i, (name, _, size) in enumerate(m.pieces()):
        with open(folder / name, "wb") as fh:
            fh.truncate(size)
        assert state() == ("unverified" if i else "different")   # one part alone is not the model
    for name, sha, _ in m.pieces():
        assert state() == "unverified"
        models.hash_cache().put(folder / name, sha)
    assert state() == "ok"
    models.hash_cache().put(folder / name, "0" * 64)
    assert state() == "different"


def test_only_known_sources_get_a_mark():
    assert hub.trust("Qwen/Qwen3-8B-GGUF")["level"] == "official"
    assert hub.trust("unsloth/gemma-4-12b-it-GGUF", ["google/gemma-4-12B-it"]) == {"level": "verified", "maker": "google"}
    assert hub.trust("bartowski/X-Uncensored-GGUF", "OpenUncensored/X-Uncensored") is None   # known converter, changed model
    assert hub.trust("unsloth/something-GGUF") is None
    assert hub.trust("Qwen/Qwen9-not-out-yet")["level"] == "official"   # new models of a known maker need no update
    assert hub.trust("someone/Qwen4-35B-A3B-GGUF", "Qwen/Qwen4-35B-A3B") is None   # everybody can name a source
    assert hub.trust("qwen/Qwen4") is None and hub.trust("Owen/Qwen4") is None
