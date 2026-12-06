"""LLM backends behind one interface, with an on-disk response cache.

Spec strings select a backend:
  claude:<model>[@effort]   Claude Code CLI in headless mode (`claude -p`), uses the
                            logged-in Claude subscription. e.g. claude:sonnet, claude:opus@low
  ollama:<model>            local model served by Ollama, e.g. ollama:qwen2.5:7b-instruct
  openai:<model>            any OpenAI-compatible endpoint (vLLM, llama.cpp server, Groq...)
                            via OPENAI_BASE_URL / OPENAI_API_KEY

Responses are cached by (spec, system, user) under data/cache/llm so that
re-running evaluations does not spend quota again. Set RAG5G_NO_CACHE=1 to bypass.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import tempfile
import threading
import time
from dataclasses import asdict, dataclass
from urllib.parse import urlparse

import requests

from .config import DATA

CACHE = DATA / "cache" / "llm"


@dataclass
class Completion:
    text: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    latency_s: float = 0.0
    cached: bool = False


class LLMError(RuntimeError):
    pass


class QuotaExhausted(LLMError):
    """Subscription/session limit or call budget reached: every further call would fail too."""


# Process-wide accounting. Uncached calls are capped by RAG5G_MAX_CALLS (default 150) so a
# misconfigured evaluation cannot drain a subscription's 5-hour usage window.
_lock = threading.Lock()
STATS = {"new": 0, "cached": 0, "input_tokens": 0, "output_tokens": 0}
_quota_error: str | None = None


def max_calls() -> int:
    return int(os.environ.get("RAG5G_MAX_CALLS", "150"))


def stats_line() -> str:
    s = STATS
    return (f"LLM calls: {s['new']} new (budget {max_calls()}), {s['cached']} cached; "
            f"new tokens in={s['input_tokens']:,} out={s['output_tokens']:,}")  # fmt: skip


class LLM:
    spec: str
    metered: bool = True  # counts against RAG5G_MAX_CALLS (False for local models)

    def _complete(self, system: str, user: str) -> Completion:
        raise NotImplementedError

    def complete(self, system: str, user: str) -> Completion:
        global _quota_error
        key = hashlib.sha256(json.dumps([self.spec, system, user]).encode()).hexdigest()
        path = CACHE / key[:2] / f"{key}.json"
        if path.exists() and not os.environ.get("RAG5G_NO_CACHE"):
            with _lock:
                STATS["cached"] += 1
            return Completion(**{**json.loads(path.read_text()), "cached": True})
        with _lock:
            if _quota_error:
                raise QuotaExhausted(_quota_error)
            if self.metered and STATS["new"] >= max_calls():
                _quota_error = f"call budget RAG5G_MAX_CALLS={max_calls()} reached"
                raise QuotaExhausted(_quota_error)
            STATS["new"] += 1
        t0 = time.time()
        try:
            out = self._complete(system, user)
        except QuotaExhausted as e:
            with _lock:
                _quota_error = str(e)  # stop every other worker before it spawns a call
            raise
        out.latency_s = round(time.time() - t0, 2)
        with _lock:
            STATS["input_tokens"] += out.input_tokens
            STATS["output_tokens"] += out.output_tokens
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(out)))
        return out


class ClaudeCLI(LLM):
    """`claude -p` with the agent prompt replaced and every tool disabled: a plain completion."""

    def __init__(self, model: str, effort: str | None = None, timeout: int = 600, retries: int = 3):
        self.model, self.effort, self.timeout, self.retries = model, effort, timeout, retries
        self.spec = f"claude:{model}" + (f"@{effort}" if effort else "")

    def _complete(self, system: str, user: str) -> Completion:
        cmd = [
            "claude", "-p",
            "--model", self.model,
            "--system-prompt", system,
            "--tools", "",
            "--safe-mode",
            "--no-session-persistence",
            "--output-format", "json",
        ]  # fmt: skip
        if self.effort:
            cmd += ["--effort", self.effort]
        last = None
        for attempt in range(self.retries):
            # Run outside the repo so no project settings/CLAUDE.md leak into the call.
            r = subprocess.run(
                cmd, input=user, capture_output=True, text=True, timeout=self.timeout, cwd=tempfile.gettempdir()
            )
            try:
                out = json.loads(r.stdout)
            except json.JSONDecodeError:
                last = f"exit {r.returncode}: {r.stdout[-500:]} {r.stderr[-500:]}"
            else:
                if not out.get("is_error") and r.returncode == 0:
                    usage = out.get("usage", {})
                    models = list(out.get("modelUsage", {}))
                    return Completion(
                        text=out["result"].strip(),
                        model=models[0] if models else self.model,
                        input_tokens=usage.get("input_tokens", 0)
                        + usage.get("cache_read_input_tokens", 0)
                        + usage.get("cache_creation_input_tokens", 0),
                        output_tokens=usage.get("output_tokens", 0),
                    )
                last = f"{out.get('terminal_reason')}: {out.get('result')}"
            if re.search(r"limit|429|rate", last or "", re.I):  # retrying will not help
                raise QuotaExhausted(f"{self.spec}: {last}")
            time.sleep(5 * (attempt + 1))
        raise LLMError(f"{self.spec} failed: {last}")


class Ollama(LLM):
    metered = False

    def __init__(self, model: str, host: str | None = None, num_ctx: int = 16384):
        self.model, self.num_ctx = model, num_ctx
        self.host = host or os.environ.get("OLLAMA_HOST", "http://localhost:11434")
        self.spec = f"ollama:{model}"

    def _complete(self, system: str, user: str) -> Completion:
        r = requests.post(
            f"{self.host}/api/chat",
            json={
                "model": self.model,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                "stream": False,
                "options": {"temperature": 0, "num_ctx": self.num_ctx},
            },
            timeout=1800,
        )
        r.raise_for_status()
        d = r.json()
        return Completion(
            text=d["message"]["content"].strip(),
            model=self.model,
            input_tokens=d.get("prompt_eval_count", 0),
            output_tokens=d.get("eval_count", 0),
        )


class OpenAICompatible(LLM):
    def __init__(self, model: str):
        self.model = model
        self.base = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
        self.key = os.environ.get("OPENAI_API_KEY", "")
        self.spec = f"openai:{model}@{self.base}"
        # A server on this machine (vLLM, llama.cpp, LM Studio) costs nothing; a remote API is metered.
        self.metered = urlparse(self.base).hostname not in {"localhost", "127.0.0.1", "::1", "0.0.0.0"}

    def _complete(self, system: str, user: str) -> Completion:
        r = requests.post(
            f"{self.base}/chat/completions",
            headers={"Authorization": f"Bearer {self.key}"} if self.key else {},
            json={
                "model": self.model,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                "temperature": 0,
            },
            timeout=1800,
        )
        r.raise_for_status()
        d = r.json()
        usage = d.get("usage", {})
        return Completion(
            text=d["choices"][0]["message"]["content"].strip(),
            model=self.model,
            input_tokens=usage.get("prompt_tokens", 0),
            output_tokens=usage.get("completion_tokens", 0),
        )


def get_llm(spec: str) -> LLM:
    backend, _, rest = spec.partition(":")
    if backend == "claude":
        model, _, effort = rest.partition("@")
        return ClaudeCLI(model, effort or None)
    if backend == "ollama":
        return Ollama(rest)
    if backend == "openai":
        return OpenAICompatible(rest)
    raise ValueError(f"unknown LLM spec {spec!r} (use claude:<m>, ollama:<m> or openai:<m>)")
