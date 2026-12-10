"""OpenAI-compatible brain driver for external model routers.

Design notes:
- Profiles live in config.json under ``brains`` (gitignored file).
- Secrets (api_key) never leave the machine: admin API masks them and
  ``config.save`` restores the stored value on the ``[REDACTED]`` sentinel.
- Community/free routers may inject their own system prompts and read every
  token you send — treat them as untrusted. Never route sensitive context
  (credentials, file contents, personal data) through them.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from typing import Any


class BrainError(Exception):
    """Raised when a brain call fails (config, network, or upstream error)."""


def _profile(cfg_brains: dict[str, Any], profile_id: str) -> dict[str, Any]:
    profiles = (cfg_brains or {}).get("profiles") or {}
    prof = profiles.get(profile_id)
    if not isinstance(prof, dict):
        raise BrainError(f"unknown brain profile: {profile_id}")
    base = str(prof.get("base_url") or "").strip().rstrip("/")
    key = str(prof.get("api_key") or "").strip()
    model = str(prof.get("model") or "").strip()
    if not base or not key or not model:
        raise BrainError(f"profile '{profile_id}' incomplete: base_url/api_key/model required")
    return {"base": base, "key": key, "model": model, "max_tokens": prof.get("max_tokens")}


def _request(url: str, api_key: str, payload: dict[str, Any] | None, timeout: float) -> dict[str, Any]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        headers={
            "Authorization": "Bearer " + api_key,
            "Content-Type": "application/json",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) WindowsPCAgent/1.6",
            "Accept": "application/json",
        },
        method="POST" if data is not None else "GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", "replace")[:300]
        except Exception:
            pass
        raise BrainError(f"HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise BrainError(f"network error: {exc.reason}") from exc
    except (TimeoutError, OSError) as exc:
        raise BrainError(f"timeout/connection error: {exc}") from exc
    try:
        return json.loads(body)
    except ValueError as exc:
        raise BrainError(f"invalid JSON from upstream: {body[:200]}") from exc


def chat(
    cfg_brains: dict[str, Any],
    profile_id: str,
    messages: list[dict[str, Any]],
    *,
    max_tokens: int | None = None,
    timeout: float = 90.0,
) -> dict[str, Any]:
    """Run one chat completion against the given brain profile."""
    prof = _profile(cfg_brains, profile_id)
    payload = {
        "model": prof["model"],
        "messages": messages,
        "max_tokens": int(max_tokens or prof.get("max_tokens") or 1024),
    }
    started = time.time()
    data = _request(prof["base"] + "/chat/completions", prof["key"], payload, timeout)
    elapsed = round(time.time() - started, 2)
    choices = data.get("choices") or []
    message = (choices[0].get("message") or {}) if choices else {}
    usage = data.get("usage") or {}
    return {
        "ok": True,
        "profile": profile_id,
        "model": data.get("model") or prof["model"],
        "content": str(message.get("content") or ""),
        "reasoning": str(message.get("reasoning") or "")[:400],
        "finish_reason": choices[0].get("finish_reason") if choices else None,
        "usage": {k: usage.get(k) for k in ("prompt_tokens", "completion_tokens", "total_tokens")},
        "elapsed": elapsed,
    }


def quota(cfg_brains: dict[str, Any], profile_id: str, timeout: float = 15.0) -> dict[str, Any]:
    """Best-effort quota probe (GET /v1/quota). Returns available=False when unsupported."""
    prof = _profile(cfg_brains, profile_id)
    try:
        data = _request(prof["base"] + "/quota", prof["key"], None, timeout)
    except BrainError as exc:
        return {"available": False, "reason": str(exc)}
    return {
        "available": True,
        "remaining": data.get("remaining"),
        "used": data.get("used"),
        "max_total_tokens": data.get("max_total_tokens"),
        "resets": data.get("resets"),
    }


def status(cfg_brains: dict[str, Any], *, with_quota: bool = False) -> dict[str, Any]:
    """Masked overview of every profile for the admin API."""
    profiles_out: dict[str, Any] = {}
    for pid, prof in ((cfg_brains or {}).get("profiles") or {}).items():
        if not isinstance(prof, dict):
            continue
        key = str(prof.get("api_key") or "")
        entry = {
            "label": prof.get("label") or pid,
            "base_url": prof.get("base_url") or "",
            "model": prof.get("model") or "",
            "api_key_set": bool(key.strip()),
            "api_key": ("[REDACTED]" if key.strip() else ""),
        }
        if with_quota and key.strip() and str(prof.get("base_url") or "").strip():
            try:
                entry["quota"] = quota(cfg_brains, pid)
            except Exception as exc:  # never fail status over quota probing
                entry["quota"] = {"available": False, "reason": str(exc)}
        profiles_out[pid] = entry
    return {"active": (cfg_brains or {}).get("active") or "gemini-web", "profiles": profiles_out}
