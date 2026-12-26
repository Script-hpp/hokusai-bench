"""OpenAI-compatible chat client with streaming and timing measurement."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any, Callable

import httpx


@dataclass
class Completion:
    content: str = ""
    reasoning: str = ""
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    finish_reason: str | None = None
    prompt_tokens: int | None = None
    output_tokens: int | None = None
    reasoning_tokens: int | None = None
    ttft_s: float | None = None
    total_s: float = 0.0
    prefill_tps: float | None = None
    decode_tps: float | None = None
    timings_source: str = "none"  # "server" (llama.cpp timings) or "client" (estimated)
    token_times: list[float] = field(default_factory=list)
    raw_usage: dict[str, Any] | None = None

    def message(self) -> dict[str, Any]:
        """Assistant message for the conversation history."""
        msg: dict[str, Any] = {"role": "assistant", "content": self.content or None}
        if self.tool_calls:
            msg["tool_calls"] = self.tool_calls
        return msg


class ChatError(RuntimeError):
    pass


class ChatTimeout(TimeoutError):
    """Time limit hit while streaming; `partial` holds what arrived so far."""

    def __init__(self, msg: str, partial: Completion | None = None):
        super().__init__(msg)
        self.partial = partial


class ChatClient:
    def __init__(self, base_url: str, api_key: str | None = None, model: str | None = None,
                 timeout_s: float = 300.0):
        self.base_url = base_url.rstrip("/")
        self.model = model
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        self._effort_ok = True  # False once a chat template refused reasoning_effort next to enable_thinking=false
        # A model on this PC is never asked through the proxy of the network.
        local = httpx.URL(self.base_url).host in ("127.0.0.1", "localhost", "::1")
        self.http = httpx.Client(headers=headers, timeout=httpx.Timeout(timeout_s, connect=10.0), trust_env=not local)

    def close(self) -> None:
        self.http.close()

    def models(self) -> list[str]:
        r = self.http.get(f"{self.base_url}/v1/models")
        r.raise_for_status()
        return [m.get("id") for m in r.json().get("data", [])]

    def props(self) -> dict[str, Any] | None:
        try:
            r = self.http.get(f"{self.base_url}/props")
            if r.status_code == 200 and r.headers.get("content-type", "").startswith("application/json"):
                return r.json()
        except httpx.HTTPError:
            pass
        return None

    def chat(self, messages: list[dict[str, Any]], *, tools: list[dict] | None = None,
             max_tokens: int = 2048, temperature: float | None = None, seed: int | None = None,
             reasoning: str = "default", response_format: dict | None = None,
             deadline: float | None = None, extra: dict[str, Any] | None = None,
             record_token_times: bool = False,
             on_text: Callable[[str], None] | None = None,
             on_piece: Callable[[Completion], None] | None = None) -> Completion:
        """on_text gets the whole answer so far after every piece of text, on_piece everything so far after every
        piece of any kind (also reasoning and tool calls). An exception they raise ends the request."""
        body: dict[str, Any] = {
            "messages": messages,
            "max_tokens": max_tokens,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        if self.model:
            body["model"] = self.model
        if temperature is not None:
            body["temperature"] = temperature
        if seed is not None:
            body["seed"] = seed
        if tools:
            body["tools"] = tools
        if response_format:
            body["response_format"] = response_format
        if reasoning == "off":
            body["chat_template_kwargs"] = {"enable_thinking": False}
            if self._effort_ok:  # gpt-oss cannot switch reasoning off, only down; it ignores enable_thinking
                body["reasoning_effort"] = "low"
        elif reasoning == "on":
            body["chat_template_kwargs"] = {"enable_thinking": True}
        if extra:
            body.update(extra)
        try:
            return self._stream(body, deadline, record_token_times, on_text, on_piece)
        except ChatError as exc:
            # Qwen4's template rejects the pair as conflicting. Off is what we want, so send only that.
            if "reasoning_effort" not in body or "Conflicting thinking settings" not in str(exc):
                raise
            self._effort_ok = False
            del body["reasoning_effort"]
            return self._stream(body, deadline, record_token_times, on_text, on_piece)

    def _stream(self, body: dict, deadline: float | None, record: bool,
                on_text: Callable[[str], None] | None = None,
                on_piece: Callable[[Completion], None] | None = None) -> Completion:
        out = Completion()
        calls: dict[int, dict[str, Any]] = {}
        t0 = time.perf_counter()
        timings = None
        try:
            with self.http.stream("POST", f"{self.base_url}/v1/chat/completions", json=body) as r:
                if r.status_code != 200:
                    r.read()
                    raise ChatError(f"HTTP {r.status_code}: {r.text[:600]}")
                for line in r.iter_lines():
                    if deadline and time.perf_counter() > deadline:
                        out.total_s = time.perf_counter() - t0
                        raise ChatTimeout("Zeitlimit überschritten", out)
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    chunk = json.loads(data)
                    if chunk.get("error"):
                        raise ChatError(str(chunk["error"])[:300])
                    if chunk.get("usage"):
                        out.raw_usage = chunk["usage"]
                    if chunk.get("timings"):
                        timings = chunk["timings"]
                    for choice in chunk.get("choices") or []:
                        delta = choice.get("delta") or {}
                        got = False
                        if delta.get("content"):
                            out.content += delta["content"]
                            got = True
                            if on_text:
                                on_text(out.content)
                        rc = delta.get("reasoning_content") or delta.get("reasoning")
                        if rc:
                            out.reasoning += rc
                            got = True
                        for tc in delta.get("tool_calls") or []:
                            got = True
                            slot = calls.setdefault(tc.get("index", len(calls)), {
                                "id": tc.get("id") or f"call_{len(calls)}", "type": "function",
                                "function": {"name": "", "arguments": ""}})
                            if tc.get("id"):
                                slot["id"] = tc["id"]
                            fn = tc.get("function") or {}
                            slot["function"]["name"] += fn.get("name") or ""
                            slot["function"]["arguments"] += fn.get("arguments") or ""
                        if got:
                            if on_piece:
                                out.tool_calls = [calls[i] for i in sorted(calls)]
                                on_piece(out)
                            now = time.perf_counter() - t0
                            if out.ttft_s is None:
                                out.ttft_s = now
                            if record:
                                out.token_times.append(now)
                        if choice.get("finish_reason"):
                            out.finish_reason = choice["finish_reason"]
        except httpx.TimeoutException as exc:
            out.total_s = time.perf_counter() - t0
            raise ChatTimeout("Zeitlimit überschritten", out) from exc
        out.total_s = time.perf_counter() - t0
        out.tool_calls = [calls[i] for i in sorted(calls)]

        usage = out.raw_usage or {}
        out.prompt_tokens = usage.get("prompt_tokens")
        out.output_tokens = usage.get("completion_tokens")
        details = usage.get("completion_tokens_details") or {}
        out.reasoning_tokens = details.get("reasoning_tokens")
        if timings:
            out.timings_source = "server"
            out.prefill_tps = timings.get("prompt_per_second")
            out.decode_tps = timings.get("predicted_per_second")
            out.prompt_tokens = out.prompt_tokens or timings.get("prompt_n")
            out.output_tokens = out.output_tokens or timings.get("predicted_n")
        elif out.output_tokens and out.ttft_s is not None and out.total_s > out.ttft_s:
            out.timings_source = "client"
            out.decode_tps = out.output_tokens / (out.total_s - out.ttft_s)
            if out.prompt_tokens and out.ttft_s > 0:
                out.prefill_tps = out.prompt_tokens / out.ttft_s
        return out
