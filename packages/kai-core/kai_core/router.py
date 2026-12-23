"""Model router: holds providers, the active selection and resolves models."""
from __future__ import annotations

from typing import Any

from .errors import ProviderNotFound
from .types import ModelInfo


class ModelRouter:
    def __init__(self) -> None:
        self._providers: dict[str, Any] = {}
        self.active_provider: str = "ollama"
        self.active_model: str = ""

    def register(self, name: str, provider: Any) -> None:
        self._providers[name] = provider

    def unregister(self, name: str) -> None:
        self._providers.pop(name, None)

    def providers(self) -> dict[str, Any]:
        return dict(self._providers)

    def provider(self, name: str | None = None) -> Any:
        key = name or self.active_provider
        if key not in self._providers:
            raise ProviderNotFound(f"provider '{key}' is not configured", code="provider_not_found")
        return self._providers[key]

    def set_active(self, provider: str, model: str) -> None:
        if provider not in self._providers:
            raise ProviderNotFound(f"provider '{provider}' is not configured", code="provider_not_found")
        self.active_provider = provider
        self.active_model = model

    def resolve(self, ref: str | None = None) -> tuple[str, str]:
        """Resolve 'provider:model' or a bare model name (active provider) to (provider, model)."""
        if ref:
            if ":" in ref and ref.split(":", 1)[0] in self._providers:
                p, m = ref.split(":", 1)
                return p, m
            return self.active_provider, ref
        if not self.active_model:
            raise ProviderNotFound("no active model selected", code="no_active_model")
        return self.active_provider, self.active_model

    async def list_models(self) -> list[ModelInfo]:
        out: list[ModelInfo] = []
        errors: list[dict[str, str]] = []
        for name, prov in self._providers.items():
            try:
                models = await prov.list_models()
                for m in models:
                    if not m.provider:
                        m.provider = name
                out.extend(models)
            except Exception as e:  # keep other providers usable
                errors.append({"provider": name, "error": str(e)})
        return out

    async def list_models_with_errors(self) -> tuple[list[ModelInfo], list[dict[str, str]]]:
        out: list[ModelInfo] = []
        errors: list[dict[str, str]] = []
        for name, prov in self._providers.items():
            try:
                models = await prov.list_models()
                for m in models:
                    if not m.provider:
                        m.provider = name
                out.extend(models)
            except Exception as e:
                errors.append({"provider": name, "error": str(e)})
        return out, errors
