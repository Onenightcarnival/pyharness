from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from typing import Any

from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from pyxis_harness_models import LLMConfig, LLMConfigError, ModelRegistry, split_spec, translate_options, type_info
from pyxis_harness_models.config import _freeze
from pyxis_harness_models.registry import PROBE_PROMPT

from .chat_completions import KINDS, model_class
from .transport import client_options, replace_clients

ModelFactory = Callable[..., BaseChatModel]


class EchoChatModel(BaseChatModel):
    """Placeholder model without credentials; replies with the last human message."""

    prefix: str = "echo: "

    @property
    def _llm_type(self) -> str:
        return "pyxis-harness-echo"

    def _generate(
        self, messages: list[BaseMessage], stop: Any = None, run_manager: Any = None, **kwargs: Any
    ) -> ChatResult:
        last = next((m for m in reversed(messages) if m.type == "human"), None)
        text = last.text if last is not None else ""
        reply = (
            f"{self.prefix}{text}\n\n"
            "(Placeholder model. Configure a model service in the Web UI settings or with PYH_MODEL.)"
        )
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=reply))])

    def bind_tools(self, tools: Any, **kwargs: Any) -> EchoChatModel:
        return self


class LLMService(ModelRegistry):
    """The model registry of the harness's own engine: it resolves ``route:model`` specs to LangChain chat models."""

    name = "pyxis-harness-llm"

    def __init__(self, ctx: Any, config: LLMConfig) -> None:
        super().__init__(ctx, config)
        self._providers: dict[str, tuple[ModelFactory, str]] = {}
        self._cache: dict[Any, BaseChatModel] = {}

    async def start(self) -> None:
        await super().start()
        self._providers["echo"] = (lambda model, **kw: EchoChatModel(), self.ctx.entry_id)

    def invalidate(self) -> None:
        self._cache.clear()

    # ------------------------------------------------------------------ provider types
    def register(self, provider: str, factory: ModelFactory) -> Callable[[], Any]:
        """
        Register ``factory(model_name, **options) -> BaseChatModel`` as provider type ``provider``; returns the
        disposer.
        """
        if provider in self._providers:
            raise LLMConfigError(f"provider {provider!r} is already registered by {self._providers[provider][1]!r}")
        owner = self.caller.entry_id
        self._providers[provider] = (factory, owner)
        self._cache.clear()
        return self.caller.on_dispose(lambda: (self._providers.pop(provider, None), self._cache.clear()))

    def providers(self) -> dict[str, str]:
        """Registered provider types: ``type -> owning entry``."""
        return {name: owner for name, (_, owner) in self._providers.items()}

    # ------------------------------------------------------------------ models
    def _plan(self, spec: str | None, overrides: dict[str, Any]) -> tuple[str, str, str, dict[str, Any]]:
        """``(spec, route, model, options)`` of a model request; ``None`` selects ``config.default``."""
        spec = spec or self.config.default
        if not spec:
            raise LLMConfigError("no model: llm.config.default unset (PYH_MODEL, or the Web UI settings)")
        route, model = split_spec(spec)
        if not route:
            raise LLMConfigError(f"model spec {spec!r} needs the form route:model")
        return spec, route, model, self.options_for(route, model, **overrides)

    def _construct(self, spec: str, route: str, model: str, options: dict[str, Any]) -> BaseChatModel:
        kind = self.route_type(route)
        if kind in self._providers:
            return self._providers[kind][0](model, **translate_options("", options))
        info = type_info(kind)
        if info["package"] is None:
            raise LLMConfigError(f"unknown provider type {kind!r} for route {route!r}")
        if not info["installed"]:
            raise LLMConfigError(
                f"provider {kind!r} needs the {info['package']} package "
                f"(pip install {info['package'].replace('_', '-')})"
            )
        try:
            translated = translate_options(kind, options)
            arguments: dict[str, Any] = {**translated, **client_options(kind, translated)}
            if kind in KINDS:
                arguments.setdefault("stream_usage", True)  # ask the service for the usage of a stream
                built = model_class(kind)(model=model, **arguments)
            else:
                built = init_chat_model(model, model_provider=kind, **arguments)
            replace_clients(kind, built, translated)
        except Exception as exc:
            raise LLMConfigError(f"cannot initialise model {spec!r}: {exc}") from exc
        return built

    def resolve(self, spec: str | None = None, **overrides: Any) -> BaseChatModel:
        """Chat model for ``spec`` (``route:model``); ``None`` selects ``config.default``. Instances are cached."""
        spec, route, model, options = self._plan(spec, overrides)
        key = (spec, _freeze(options))
        if key not in self._cache:
            self._cache[key] = self._construct(spec, route, model, options)
        return self._cache[key]

    def build(self, spec: str | None = None, **overrides: Any) -> BaseChatModel:
        """A new chat model for ``spec`` with ``overrides``; not cached. For per-request parameters."""
        return self._construct(*self._plan(spec, overrides))

    async def probe(self, route: str, model: str, timeout: float = 60.0, **overrides: Any) -> dict[str, Any]:
        """
        One short completion with ``route:model``; ``overrides`` (base_url, api_key, type) win over the saved
        route.
        """
        if not route or not model:
            raise LLMConfigError("route and model are required")
        chat = self.resolve(f"{route}:{model}", **overrides)
        started = time.monotonic()
        try:
            reply = await asyncio.wait_for(chat.ainvoke([HumanMessage(content=PROBE_PROMPT)]), timeout)
        except TimeoutError:
            raise LLMConfigError(f"no reply within {timeout:.0f}s") from None
        except Exception as exc:
            raise LLMConfigError(f"{type(exc).__name__}: {exc}") from exc
        finally:
            if overrides:
                self._cache.clear()  # probe options are not the saved route
        text = reply.text if hasattr(reply, "text") else str(reply.content)
        return {"ok": True, "reply": (text or "").strip()[:400], "latency_ms": int((time.monotonic() - started) * 1000)}
