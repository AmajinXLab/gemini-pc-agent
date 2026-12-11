"""Brain API facade over the pluggable registry (``brain_core`` + ``brain_providers``).

Design notes:
- Profiles live in config.json under ``brains`` (gitignored file).
- Secrets (api_key) never leave the machine: admin API masks them and
  ``config.save`` restores the stored value on the ``[REDACTED]`` sentinel.
- Community/free routers may inject their own system prompts and read every
  token you send — treat them as untrusted. Never route sensitive context
  (credentials, file contents, personal data) through them.
- Profile config key ``provider`` selects the brain class:
    - ``custom-http`` / ``openai-compatible`` : any OpenAI-compatible /chat/completions
    - ``ollama`` : local Ollama daemon
  When ``provider`` is omitted, ``custom-http`` is assumed (backward compat with
  existing fathur/stb-style profiles).
"""

from __future__ import annotations

from typing import Any

# Ensure built-in providers are registered before any facade call.
import brain_providers  # noqa: F401  (registers openai-compatible / ollama / custom-http)

from brain_core import BrainConfigError, BrainProviderError, get_brain, get_registry

__all__ = ["BrainError", "chat", "quota", "status"]

_DEFAULT_PROVIDER = "custom-http"


class BrainError(Exception):
    """Raised when a brain call fails (config, network, or upstream error)."""


def _resolve_provider(prof: dict[str, Any]) -> str:
    provider = str(prof.get("provider") or "").strip()
    return provider or _DEFAULT_PROVIDER


def _get_brain(cfg_brains: dict[str, Any], profile_id: str):
    profiles = (cfg_brains or {}).get("profiles") or {}
    prof = profiles.get(profile_id)
    if not isinstance(prof, dict):
        raise BrainError(f"unknown brain profile: {profile_id}")
    provider = _resolve_provider(prof)
    try:
        get_registry().get_provider(provider)  # BrainConfigError when unknown
    except BrainConfigError:
        raise BrainError(f"unknown brain provider: {provider}")
    try:
        return get_brain(provider, dict(prof))
    except BrainConfigError as exc:
        raise BrainError(str(exc))


def chat(
    cfg_brains: dict[str, Any],
    profile_id: str,
    messages: list[dict[str, Any]],
    *,
    max_tokens: int | None = None,
    timeout: float = 90.0,
) -> dict[str, Any]:
    """Run one chat completion against the given brain profile."""
    brain = _get_brain(cfg_brains, profile_id)
    try:
        result = brain.chat(messages, max_tokens=max_tokens, timeout=timeout)
    except BrainProviderError as exc:
        raise BrainError(str(exc)) from exc
    out = dict(result)
    out["ok"] = True
    out["profile"] = profile_id
    return out


def quota(cfg_brains: dict[str, Any], profile_id: str, timeout: float = 15.0) -> dict[str, Any]:
    """Best-effort quota probe. Returns available=False when unsupported/errored."""
    brain = _get_brain(cfg_brains, profile_id)
    try:
        return brain.quota()
    except BrainProviderError as exc:
        return {"available": False, "reason": str(exc)}


def status(cfg_brains: dict[str, Any], *, with_quota: bool = False) -> dict[str, Any]:
    """Masked overview of every profile for the admin API."""
    profiles_out: dict[str, Any] = {}
    for pid, prof in ((cfg_brains or {}).get("profiles") or {}).items():
        if not isinstance(prof, dict):
            continue
        key = str(prof.get("api_key") or "")
        entry = {
            "label": prof.get("label") or pid,
            "provider": prof.get("provider") or _DEFAULT_PROVIDER,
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
