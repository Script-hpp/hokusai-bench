"""Start and stop llama-server. Only one model is loaded at a time."""

from __future__ import annotations

import os
import re
import secrets
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import httpx

from atelier.detect.gguf import GGUFInfo


class ServerError(RuntimeError):
    pass


class CardFull(ServerError):
    """The graphics card ran out of memory while the model was loaded."""


# Servers started by this process; stopped on exit and on SIGTERM (see stop_all).
_RUNNING: set["LlamaServer"] = set()
_JOB: Any = None


def stop_all() -> None:
    for srv in list(_RUNNING):
        try:
            srv.stop()
        except Exception:  # noqa: BLE001 - best effort while shutting down
            pass


def _die_with_parent() -> None:
    """Linux: the kernel sends SIGKILL to the server when `bench` ends (prctl PR_SET_PDEATHSIG)."""
    try:
        import ctypes
        import signal
        ctypes.CDLL("libc.so.6", use_errno=True).prctl(1, signal.SIGKILL)
    except Exception:  # noqa: BLE001 - not fatal, stop_all still runs on normal exit
        pass


def _windows_job_assign(proc: subprocess.Popen) -> None:
    """Windows: a job object that kills its processes when its last handle closes (when `bench` ends)."""
    global _JOB
    try:
        import ctypes
        from ctypes import wintypes

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        if _JOB is None:
            job = k32.CreateJobObjectW(None, None)

            class BASIC(ctypes.Structure):
                _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                            ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                            ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                            ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                            ("SchedulingClass", wintypes.DWORD)]

            class IO(ctypes.Structure):
                _fields_ = [(n, ctypes.c_uint64) for n in ("r", "w", "o", "rb", "wb", "ob")]

            class EXT(ctypes.Structure):
                _fields_ = [("Basic", BASIC), ("Io", IO), ("ProcessMemoryLimit", ctypes.c_size_t),
                            ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                            ("PeakJobMemoryUsed", ctypes.c_size_t)]

            info = EXT()
            info.Basic.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))  # Extended limits
            _JOB = job
        k32.AssignProcessToJobObject(_JOB, wintypes.HANDLE(int(proc._handle)))
    except Exception:  # noqa: BLE001 - not fatal, stop_all still runs on normal exit
        pass


_MB = r"([\d.]+) MiB"


def parse_memory(log: str) -> dict[str, Any] | None:
    """Where the model sits after loading, from llama-server's log (-lv 4).

    layers_gpu/layers_total: "offloaded 20/37 layers to GPU". *_gpu_mb / *_cpu_mb: model, KV cache and
    compute buffers per side; buffers named CPU or *_Host count as RAM. None if the log says nothing.
    """
    out: dict[str, Any] = {}
    m = re.search(r"offloaded (\d+)/(\d+) layers to GPU", log)
    if m:
        out["layers_gpu"], out["layers_total"] = int(m.group(1)), int(m.group(2))
    for kind, key in (("model", "model"), ("KV", "kv"), ("compute", "compute")):
        for dev, mb in re.findall(rf"(\S+) {kind} buffer size =\s*{_MB}", log):
            side = "cpu" if dev.upper().startswith("CPU") or dev.endswith("_Host") else "gpu"
            out[f"{key}_{side}_mb"] = round(out.get(f"{key}_{side}_mb", 0) + float(mb), 1)
    m = re.search(r"projected to use (\d+) MiB of device memory vs\. (\d+) MiB of free", log)
    if m:
        out["projected_mb"], out["free_mb"] = int(m.group(1)), int(m.group(2))
    if not out:
        return None
    total = out.get("layers_total")
    cpu_model, gpu_model = out.get("model_cpu_mb", 0), out.get("model_gpu_mb", 0)
    # Split: layers left on the CPU, or most weights in RAM (MoE experts via -ncmoe count as layers on GPU).
    out["split"] = bool((total and out.get("layers_gpu", total) < total)
                        or (gpu_model + cpu_model and cpu_model > 0.3 * (gpu_model + cpu_model)))
    return out


def major_faults(pid: int) -> int | None:
    """Major page faults of a process so far (Linux: field 12 of /proc/<pid>/stat), else None.

    A major fault means a page had to be read from disk. For a model with an n-gram table that is
    mostly table rows that were not (or no longer) in the page cache.
    """
    try:
        stat = Path(f"/proc/{pid}/stat").read_text(encoding="ascii", errors="replace")
    except OSError:
        return None
    # The process name (field 2) may contain spaces; the fields after it start with field 3.
    rest = stat.rsplit(")", 1)[-1].split()
    try:
        return int(rest[12 - 3])
    except (IndexError, ValueError):
        return None


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def server_args(model: GGUFInfo | dict, cfg: dict, tuned: dict | None, ctx: int,
                vision: bool, careful: bool = False) -> list[str]:
    """careful: the graphics card was full at the last try. Leave more room there, the rest of the model goes to RAM."""
    info = model if isinstance(model, dict) else model.to_dict()
    scfg = cfg["server"]
    from atelier.models import cpu_tensor_args, crowded, has_cpu_tensors, lazy_safe, split_by_hand

    # A model larger than the graphics card's own memory: let llama.cpp's --fit (on by default)
    # choose how many layers stay on the GPU, the rest runs from RAM. Unified memory: all on GPU.
    split = careful or crowded(info, ctx, fresh=True)
    by_hand = split_by_hand(info, ctx, careful) if split and has_cpu_tensors(info) else []
    layers = by_hand or ["-ngl", "auto" if split else str(scfg["ngl"])]
    args = ["-m", info["path"], *layers, *cpu_tensor_args(info), "-fa", scfg["flash_attn"],
            "-c", str(ctx), "-np", "1", "--no-webui", "--jinja"]
    if scfg.get("cache_ram_mb") is not None:
        args += ["--cache-ram", str(int(scfg["cache_ram_mb"]))]
    if info.get("template_fix"):
        args += ["--chat-template-file", str(Path(__file__).parent / "templates" / info["template_fix"])]
    if vision and info.get("mmproj"):
        args += ["--mmproj", info["mmproj"]]
    extra = list((tuned or {}).get("server_args", []))
    if split and "--n-cpu-moe" in extra:  # measured while there was more room; --fit only works when it is not set by hand
        i = extra.index("--n-cpu-moe")
        del extra[i:i + 2]
    override = cfg.get("models", {}).get(info["name"], {})
    extra += list(override.get("server_args", []))
    extra += list(scfg.get("extra_args", []))
    if careful and not by_hand:
        extra += ["-fitt", "2560"]
    # n-gram table: tuned or configured load modes must not switch lazy mode off again.
    return args + lazy_safe(info, extra)


def guess_ahead(binary: str) -> list[str]:
    """Let the engine propose text that already stood in the talk; the model checks it in one step and keeps
    only what it would have written itself. Much faster when code is changed, no loss elsewhere
    (docs/darwin.md). Only for our own fixed engine: other builds may not know the option. Kepler does
    not use it, its numbers must stay comparable."""
    from atelier.llamacpp import builds

    return ["--spec-type", "ngram-simple"] if builds()["tag"] in str(binary) else []


class LlamaServer:
    """Context manager around one llama-server process bound to 127.0.0.1 with a random key."""

    def __init__(self, binary: str, args: list[str], log_path: Path, startup_timeout_s: float = 600,
                 env: dict[str, str] | None = None):
        self.env = dict(env or {})
        self.binary = binary
        self.args = args
        self.log_path = log_path
        self.startup_timeout_s = startup_timeout_s
        self.port = free_port()
        self.api_key = secrets.token_urlsafe(24)
        self.proc: subprocess.Popen | None = None
        self.load_seconds: float | None = None

    def major_faults(self) -> int | None:
        return major_faults(self.proc.pid) if self.proc and self.proc.poll() is None else None

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    @property
    def public_args(self) -> list[str]:
        """Flags for the report: no key, no paths."""
        out: list[str] = [f"{k}={v}" for k, v in self.env.items()]
        skip = False
        for a in self.args:
            if skip:
                skip = False
                continue
            if a in ("-m", "--mmproj", "--chat-template-file"):
                skip = True
                if a != "-m":
                    out.append(a)
                continue
            out.append(a)
        return out

    def start(self) -> "LlamaServer":
        """Start llama-server. It is tied to this process: if `bench` dies (also when killed hard,
        e.g. Stop in the app), the server dies too, so no model stays loaded in memory."""
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        log = open(self.log_path, "wb")
        # -lv 4: the log then says how many layers sit on the GPU and how big model/KV buffers are
        # (memory_report). Not in public_args: it changes no result.
        cmd = [self.binary, *self.args, "--host", "127.0.0.1", "--port", str(self.port),
               "--api-key", self.api_key, "-lv", "4"]
        kwargs: dict[str, Any] = {}
        if sys.platform != "win32":
            kwargs["start_new_session"] = True
        if sys.platform.startswith("linux"):
            kwargs["preexec_fn"] = _die_with_parent
        t0 = time.perf_counter()
        self.proc = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT,
                                     env={**os.environ, **self.env}, **kwargs)
        log.close()
        _RUNNING.add(self)
        if sys.platform == "win32":
            _windows_job_assign(self.proc)
        deadline = t0 + self.startup_timeout_s
        with httpx.Client(timeout=2.0, trust_env=False) as http:
            while time.perf_counter() < deadline:
                if self.proc.poll() is not None:
                    raise self._failure()
                try:
                    if http.get(f"{self.base_url}/health").status_code == 200:
                        self.load_seconds = time.perf_counter() - t0
                        return self
                except httpx.HTTPError:
                    pass
                time.sleep(0.5)
        self.stop()
        raise ServerError(f"llama-server nicht bereit nach {self.startup_timeout_s:.0f} s")

    def memory_report(self) -> dict[str, Any] | None:
        try:
            return parse_memory(self.log_path.read_text(errors="replace", encoding="utf-8"))
        except OSError:
            return None

    def _failure(self) -> ServerError:
        try:
            tail = self.log_path.read_text(errors="replace", encoding="utf-8").splitlines()[-15:]
        except OSError:
            tail = []
        text = "\n".join(tail)
        from atelier.hub import tr
        hint = tr("llama-server beendet sich beim Start", "The AI engine stopped while it started")
        low = text.lower()
        if "out of memory" in low or "failed to allocate" in low or "erroroutofdevicememory" in low:
            return CardFull(tr("Die Grafikkarte hat nicht genug freien Speicher für dieses Modell mit diesem Kontext. Wähle weniger Kontext oder ein kleineres Modell. "
                      "Läuft daneben Ollama oder LM Studio, beende es: Es hält Modelle im Speicher der Karte.",
                      "The graphics card has not enough free memory for this model with this much context. Choose less context or a smaller model. "
                      "If Ollama or LM Studio is running, quit it: it keeps models in the memory of the card."))
        if kind := re.search(r"invalid ggml type (\d+)", low):  # found at detection already, except with an own llama.cpp
            from atelier.llamacpp import blocked
            return ServerError(blocked(int(kind.group(1))) or f"{hint}.\n{text}")
        elif self.proc is not None and self.proc.returncode == -9:
            # SIGKILL without a message in the log: on Linux usually the kernel's OOM killer.
            hint += tr(" (vom System beendet, vermutlich zu wenig Arbeitsspeicher)", " (ended by the system, probably not enough memory)")
        return ServerError(f"{hint}. {tr('Letzte Zeilen', 'Last lines')}:\n{text}")

    def stop(self) -> None:
        _RUNNING.discard(self)
        if not self.proc or self.proc.poll() is not None:
            return
        self.proc.terminate()
        try:
            self.proc.wait(timeout=20)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait(timeout=10)

    def __enter__(self) -> "LlamaServer":
        return self.start()

    def __exit__(self, *exc) -> None:
        self.stop()


def start_with_ctx_fallback(binary: str, model: dict, cfg: dict, tuned: dict | None, vision: bool,
                            log_path: Path, ctx_wanted: int | None = None) -> tuple[LlamaServer, int]:
    """Start with the needed context; halve it on failure (down to 8192)."""
    ctx = max(cfg["server"]["ctx_size"], ctx_wanted or 0)
    ctx = min(ctx, model.get("context_length") or ctx)
    last: Exception | None = None
    while ctx >= 8192:
        srv = LlamaServer(binary, server_args(model, cfg, tuned, ctx, vision), log_path,
                          cfg["server"]["startup_timeout_s"], env=(tuned or {}).get("env"))
        try:
            return srv.start(), ctx
        except ServerError as exc:
            last = exc
            ctx //= 2
    raise ServerError(str(last))
