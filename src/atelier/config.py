"""Configuration: built-in defaults, optionally overridden by bench.toml."""

from __future__ import annotations

import copy
import sys
import tomllib
from pathlib import Path
from typing import Any

import platformdirs

APP = "atelier"

DEFAULTS: dict[str, Any] = {
    "paths": {
        # Searched for GGUF files (in addition to the standard caches).
        "model_dirs": [
            "~/llm-bench/models",
            "~/.cache/llama.cpp",
            "~/.cache/huggingface/hub",
            "~/.lmstudio/models",
        ],
        # Extra Ollama model stores (in addition to $OLLAMA_MODELS, ~/.ollama/models and the
        # Linux service folders). Ollama's blobs are GGUF files without extension.
        "ollama_dirs": [],
        # Searched for llama-server / llama-bench (in addition to PATH).
        "llama_cpp_dirs": ["~/llm-bench/llama.cpp/build/bin", "~/llama.cpp/build/bin"],
        # true: use the own build from llama_cpp_dirs even when `bench llama install` downloaded one.
        "prefer_own_llama_cpp": False,
        "results_dir": "results",
        # Downloaded models go here, one folder per model (bench models pull).
        "download_dir": "~/llm-bench/models",
    },
    "ports": {
        "known": {
            "llama.cpp": 8080,
            "ollama": 11434,
            "lmstudio": 1234,
            "vllm": 8000,
            "jan": 1337,
        },
        "extra": [],
    },
    "protocol": {
        "repetitions_full": 3,
        "repetitions_quick": 1,
        "repetitions_standard": 1,
        "temperature": 0.6,
        "seed": 42,
        "warmup": 1,
        "cooldown_s": 20,
        "task_timeout_s": 300,
        "system_prompt": (
            "Du bist ein hilfreicher Assistent. Antworte genau und halte dich an das "
            "verlangte Ausgabeformat."
        ),
    },
    "updates": {"check": True},  # ask GitHub once a day for a new version
    "server": {
        # Context of the server; raised automatically when a task needs more (ctx:N in its needs).
        "ctx_size": 16384,
        "ngl": 99,
        "flash_attn": "on",
        "startup_timeout_s": 600,
        # llama-server keeps old prompt states in RAM (--cache-ram, default 8 GB). On shared-memory
        # GPUs that RAM is missing for the model; 0 turns it off. The KV cache of the slot still reuses
        # the common prefix of agent turns.
        "cache_ram_mb": 0,
        # Compute buffers and KV cache on top of the model file, used for the RAM check before loading.
        "overhead_mb": 2048,
        "extra_args": [],
    },
    "jury": {
        # Local vision model that rates sprites against the asked motif (estimate, shown apart).
        "model": "jury-qwen3-vl-8b",
    },
    "memory": {
        # Volta and Euler (keeper.py): an unused model leaves the memory after this time. 0 = never.
        "idle_minutes": 10,
        # Below this much free memory it leaves after 30 seconds without an order.
        "low_mb": 1500,
    },
    "tuning": {
        # auto: tune untuned GGUF models at the start of `bench run`.
        "mode": "auto",
        "load_modes": ["none", "mmap"],
        "ncmoe": [0, 1, 2, 4],
        # GPU memory limit in percent of RAM for shared-memory Intel GPUs (Mesa ANV_SYS_MEM_LIMIT).
        # 0 = driver default (75 %). Only tried when enough RAM is free.
        "heap_percent": [0, 85, 90],
        "kv_types": ["f16", "q8_0"],
        # RAM kept free for the desktop when a higher GPU memory limit is tried (MB).
        "ram_reserve_mb": 1536,
        # Unified memory: desktop and graphics driver live in the same RAM as the model.
        "unified_reserve_mb": 2048,
        # Models with an n-gram table (Qwen4), unified memory only: RAM left for the page cache that
        # holds the table's hot rows. First guess, to be calibrated with major_faults in runs.jsonl.
        "page_cache_reserve_mb": 3072,
    },
    "warnings": {
        "cpu_busy_percent": 25,
        "net_busy_mbit": 5,
    },
    # Optional project score: weights per suite or task group.
    "weights": {},
    # Overall Atelier score: weights of the areas A Tempo, B Qualität, C Werkzeuge, D Pixel-Art, E 3D, F Vektor.
    # Areas that were not run are left out of the mean (not counted as 0).
    # Report language: report.html in this language, the other one next to it (report.en.html / report.de.html).
    "report": {"lang": "de"},
    "score": {"weights": {"A": 20, "B": 25, "C": 20, "D": 15, "E": 10, "F": 10}},
    # Per-model overrides, keyed by model name:
    # [models."qwen3.6-35b-a3b"] capabilities = {vision = false}, server_args = ["-ncmoe", "2"]
    "models": {},
    "tasks": {"extra_dirs": []},
}


def deep_merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = deep_merge(out[key], value)
        else:
            out[key] = value
    return out


def config_paths() -> list[Path]:
    return [
        Path(platformdirs.user_config_dir(APP)) / "bench.toml",
        Path.cwd() / "bench.toml",
    ]


def load_config(explicit: str | None = None) -> dict[str, Any]:
    cfg = copy.deepcopy(DEFAULTS)
    paths = [Path(explicit)] if explicit else config_paths()
    for path in paths:
        try:
            if not path.is_file():
                continue
            text = path.read_text(encoding="utf-8")
        except OSError as exc:
            if explicit:
                raise
            print(f"bench.toml: {exc}", file=sys.stderr)  # a folder without access: go on with the defaults
            continue
        cfg = deep_merge(cfg, tomllib.loads(text))
        cfg["_source"] = str(path)
    return cfg


def data_dir() -> Path:
    path = Path(platformdirs.user_data_dir(APP))
    path.mkdir(parents=True, exist_ok=True)
    return path


def expand(p: str) -> Path:
    return Path(p).expanduser()
