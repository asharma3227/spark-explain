"""Find the configured provider: the built-in command provider or a plugin.

A plugin is any installed package that declares an entry point in the
``spark_explain.providers`` group. The entry point is a callable that takes
the ``suggest.options`` mapping from the config file and returns an object
with a ``name`` and a ``suggest(request)`` method (see :class:`Provider`).
"""

from __future__ import annotations

from importlib.metadata import entry_points

from ..config import COMMAND_ENV, Config
from .command import CommandProvider
from .provider import Provider, ProviderError

GROUP = "spark_explain.providers"


def available_plugins() -> list[str]:
    return sorted(ep.name for ep in entry_points(group=GROUP))


def get_provider(config: Config) -> Provider:
    if config.provider == "command":
        if not config.command:
            where = config.path or "~/.config/spark-explain/config.yaml"
            raise ProviderError(
                f"no suggestion command is configured; set suggest.command in {where} or {COMMAND_ENV}"
            )
        return CommandProvider(config.command, timeout=config.timeout)
    matches = [ep for ep in entry_points(group=GROUP) if ep.name == config.provider]
    if not matches:
        known = ", ".join(["command", *available_plugins()])
        raise ProviderError(f"unknown suggestion provider {config.provider!r}; available: {known}")
    try:
        provider = matches[0].load()(dict(config.options))
    except Exception as exc:  # a broken plugin must not break the report
        raise ProviderError(f"could not start provider {config.provider!r}: {exc}") from None
    if not callable(getattr(provider, "suggest", None)):
        raise ProviderError(f"provider {config.provider!r} has no suggest() method")
    return provider
