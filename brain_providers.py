"""
Built-in brain providers.

Each class implements BrainBase and registers itself on import:

    openai-compatible  any /v1/chat/completions endpoint (OpenAI, OpenRouter,
                       Groq, Together, DeepInfra, Fireworks, local routers...)
    ollama             local Ollama daemon (/api/chat, no key needed)
    custom-http        user-supplied endpoint + JSON body/response pointers

Adding another provider: subclass BrainBase in this file and call
register_brain("<id>", YourBrain). Profiles pick it via brains.profiles.<id>.provider.
"""

from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

from brain_core import (
    BrainBase,
    BrainProviderError,
    http_json,
    register_brain,
)

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) WindowsPCAgent/1.6"


def _dot_get(obj: Any, dotted: str, default: Any = None) -> Any:
    """Read ``a.b.0.c`` from nested dict/list. Empty path returns obj."""
    cur = obj
    for part in [p for p in str(dotted or "").split(".") if p]:
        if isinstance(cur, dict):
            cur = cur.get(part)
        elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            return default
        if cur is None:
            return default
    return cur


class OpenAICompatibleBrain(BrainBase):
    """Any OpenAI-compatible ``/chat/completions`` endpoint."""

    REQUIRED = ("base_url", "model")

    def __init__(self, config: Dict[str, Any]):
        super().__init__(config)
        self.base_url = str(self.config.get("base_url") or "").strip().rstrip("/")
        self.api_key = str(self.config.get("api_key") or "").strip()
        self.model = str(self.config.get("model") or "").strip()
        self.default_max_tokens = int(self.config.get("max_tokens") or 1024)
        self.timeout = float(self.config.get("timeout") or 90.0)

    def _chat_path(self) -> str:
        return str(self.config.get("chat_path") or "/chat/completions").strip()

    def _headers(self) -> Dict[str, str]:
        h = {"Content-Type": "application/json", "Accept": "application/json", "User-Agent": UA}
        if self.api_key:
            h["Authorization"] = "Bearer " + self.api_key
        return h

    def chat(
        self,
        messages: List[Dict[str, Any]],
        *,
        max_tokens: Optional[int] = None,
        temperature: Optional[float] = None,
        timeout: Optional[float] = None,
        **kwargs: Any,
    ) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "max_tokens": int(max_tokens or self.default_max_tokens),
        }
        if temperature is not None:
            payload["temperature"] = float(temperature)
        extra = self.config.get("extra_body")
        if isinstance(extra, dict):
            payload.update(extra)

        started = time.time()
        data = http_json(
            self.base_url + self._chat_path(),
            payload=payload,
            headers=self._headers(),
            timeout=float(timeout or self.timeout),
        )
        elapsed = round(time.time() - started, 2)

        choices = data.get("choices") or []
        message = (choices[0].get("message") or {}) if choices else {}
        usage = data.get("usage") or {}
        return {
            "content": str(message.get("content") or ""),
            "reasoning": str(message.get("reasoning") or "")[:400],
            "model": data.get("model") or self.model,
            "usage": {
                "prompt_tokens": usage.get("prompt_tokens"),
                "completion_tokens": usage.get("completion_tokens"),
                "total_tokens": usage.get("total_tokens"),
            },
            "finish_reason": choices[0].get("finish_reason") if choices else None,
            "elapsed": elapsed,
            "raw": data,
        }

    def quota(self) -> Dict[str, Any]:
        quota_path = str(self.config.get("quota_path") or "").strip()
        if not quota_path:
            return {"available": False, "reason": "no quota_path configured"}
        try:
            data = http_json(self.base_url + quota_path, headers=self._headers(), timeout=15.0)
        except BrainProviderError as exc:
            return {"available": False, "reason": str(exc)}
        return {
            "available": True,
            "remaining": data.get("remaining"),
            "used": data.get("used"),
            "max_total_tokens": data.get("max_total_tokens"),
            "resets": data.get("resets"),
        }

    def health_check(self) -> Dict[str, Any]:
        try:
            http_json(self.base_url + "/models", headers=self._headers(), timeout=15.0)
            return {"healthy": True, "details": {"status": "ok"}}
        except BrainProviderError as exc:
            return {"healthy": False, "details": {"error": str(exc)}}


class OllamaBrain(BrainBase):
    """Local Ollama daemon. No API key; ``base_url`` defaults to 127.0.0.1:11434."""

    REQUIRED = ("model",)

    def __init__(self, config: Dict[str, Any]):
        cfg = dict(config or {})
        cfg.setdefault("base_url", "http://127.0.0.1:11434")
        super().__init__(cfg)
        self.base_url = str(self.config.get("base_url") or "").strip().rstrip("/")
        self.model = str(self.config.get("model") or "").strip()
        self.default_max_tokens = int(self.config.get("max_tokens") or 1024)
        self.timeout = float(self.config.get("timeout") or 120.0)

    def chat(
        self,
        messages: List[Dict[str, Any]],
        *,
        max_tokens: Optional[int] = None,
        temperature: Optional[float] = None,
        timeout: Optional[float] = None,
        **kwargs: Any,
    ) -> Dict[str, Any]:
        options: Dict[str, Any] = {"num_predict": int(max_tokens or self.default_max_tokens)}
        if temperature is not None:
            options["temperature"] = float(temperature)
        payload = {"model": self.model, "messages": messages, "stream": False, "options": options}

        started = time.time()
        data = http_json(
            self.base_url + "/api/chat",
            payload=payload,
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            timeout=float(timeout or self.timeout),
        )
        elapsed = round(time.time() - started, 2)
        message = data.get("message") or {}
        prompt_tokens = data.get("prompt_eval_count")
        completion_tokens = data.get("eval_count")
        total = (prompt_tokens or 0) + (completion_tokens or 0)
        return {
            "content": str(message.get("content") or ""),
            "reasoning": "",
            "model": data.get("model") or self.model,
            "usage": {
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": total or None,
            },
            "finish_reason": data.get("done_reason"),
            "elapsed": elapsed,
            "raw": data,
        }

    def health_check(self) -> Dict[str, Any]:
        try:
            http_json(self.base_url + "/api/tags", timeout=10.0)
            return {"healthy": True, "details": {"status": "ok"}}
        except BrainProviderError as exc:
            return {"healthy": False, "details": {"error": str(exc)}}


# Register built-in providers (importing this module registers them all).
register_brain("openai-compatible", OpenAICompatibleBrain)
register_brain("ollama", OllamaBrain)
# "custom-http" = user-supplied OpenAI-compatible endpoint (fathur/stb style).
register_brain("custom-http", OpenAICompatibleBrain, override=True)

