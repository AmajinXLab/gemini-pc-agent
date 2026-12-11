"""
Brain Core - pluggable brain architecture.

BrainBase      abstract provider contract (chat / quota / health_check / get_info)
BrainRegistry  name -> provider class mapping
http_json()    shared JSON transport with uniform error mapping

Providers register themselves from brain_providers.py; brain_api.py is the
facade the admin server talks to.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional, Tuple, Type


class BrainError(Exception):
    """Base exception for brain operations."""


class BrainConfigError(BrainError):
    """Configuration error (missing/invalid profile field)."""


class BrainProviderError(BrainError):
    """Provider/API error with optional HTTP status and body."""

    def __init__(self, message: str, status_code: int = 0, response: str = ""):
        super().__init__(message)
        self.status_code = status_code
        self.response = response


def http_json(
    url: str,
    *,
    payload: Optional[Dict[str, Any]] = None,
    headers: Optional[Dict[str, str]] = None,
    timeout: float = 60.0,
) -> Any:
    """POST (when payload given) or GET ``url`` and decode the JSON reply."""
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        headers=headers or {"Accept": "application/json"},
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
        raise BrainProviderError(f"HTTP {exc.code}: {detail}", exc.code, detail) from exc
    except urllib.error.URLError as exc:
        raise BrainProviderError(f"network error: {exc.reason}") from exc
    except (TimeoutError, OSError) as exc:
        raise BrainProviderError(f"timeout/connection error: {exc}") from exc
    try:
        return json.loads(body)
    except ValueError as exc:
        raise BrainProviderError(f"invalid JSON from upstream: {body[:200]}") from exc


class BrainBase(ABC):
    """Abstract base class for all brain implementations.

    Subclasses declare ``REQUIRED`` config keys; the constructor raises
    BrainConfigError when one is missing or blank.
    """

    REQUIRED: Tuple[str, ...] = ()

    def __init__(self, config: Dict[str, Any]):
        self.config: Dict[str, Any] = dict(config or {})
        self.name = str(self.config.get("name") or "unnamed")
        self.label = str(self.config.get("label") or self.name)
        missing = [k for k in self.REQUIRED if not str(self.config.get(k) or "").strip()]
        if missing:
            raise BrainConfigError(
                f"{self.__class__.__name__}: missing {', '.join(missing)}"
            )

    @abstractmethod
    def chat(
        self,
        messages: List[Dict[str, Any]],
        *,
        max_tokens: Optional[int] = None,
        temperature: Optional[float] = None,
        timeout: Optional[float] = None,
        **kwargs: Any,
    ) -> Dict[str, Any]:
        """Run one completion.

        Returns: content, model, usage{prompt_tokens, completion_tokens,
        total_tokens}, finish_reason, elapsed, raw.
        """

    def quota(self) -> Dict[str, Any]:
        """Best-effort quota probe. Override when the provider exposes one."""
        return {"available": False, "reason": "not_implemented"}

    def health_check(self) -> Dict[str, Any]:
        """Reachability probe. Return {'healthy': bool, 'details': dict}."""
        return {"healthy": False, "details": {"reason": "not_implemented"}}

    def get_info(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "label": self.label,
            "provider": self.__class__.__name__,
            "type": self.config.get("type") or "",
        }


class BrainRegistry:
    """Name -> provider class map. Instances are cheap; nothing is cached."""

    def __init__(self) -> None:
        self._providers: Dict[str, Type[BrainBase]] = {}

    def register(self, name: str, provider_class: Type[BrainBase], override: bool = False) -> None:
        if name in self._providers and not override:
            raise ValueError(f"brain provider '{name}' already registered")
        self._providers[name] = provider_class

    def unregister(self, name: str) -> bool:
        return self._providers.pop(name, None) is not None

    def get_provider(self, name: str) -> Type[BrainBase]:
        try:
            return self._providers[name]
        except KeyError:
            raise BrainConfigError(
                f"unknown brain provider: {name} (known: {', '.join(sorted(self._providers))})"
            ) from None

    def create(self, name: str, config: Dict[str, Any]) -> BrainBase:
        return self.get_provider(name)(config)

    def list_providers(self) -> List[str]:
        return sorted(self._providers)


_registry = BrainRegistry()


def get_registry() -> BrainRegistry:
    return _registry


def register_brain(name: str, provider_class: Type[BrainBase], override: bool = False) -> None:
    _registry.register(name, provider_class, override=override)


def get_brain(name: str, config: Dict[str, Any]) -> BrainBase:
    return _registry.create(name, config)


def list_brains() -> List[str]:
    return _registry.list_providers()
