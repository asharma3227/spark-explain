"""User configuration, read from a small YAML file.

The file is optional. It is looked for at ``$SPARK_EXPLAIN_CONFIG``, then
``$XDG_CONFIG_HOME/spark-explain/config.yaml``, then
``~/.config/spark-explain/config.yaml``::

    suggest:
      provider: command          # the built-in provider, or an installed plugin's name
      command: [my-suggester, --json]
      timeout: 120               # seconds
      options: {}                # passed to plugin providers
    redact:
      patterns: ['acme-[a-z]+-bucket']   # extra regexes to hide

``SPARK_EXPLAIN_SUGGEST_COMMAND`` overrides ``suggest.command``.
"""

from __future__ import annotations

import os
import shlex
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

CONFIG_ENV = "SPARK_EXPLAIN_CONFIG"
COMMAND_ENV = "SPARK_EXPLAIN_SUGGEST_COMMAND"


class ConfigError(Exception):
    pass


@dataclass
class Config:
    provider: str = "command"
    command: list[str] = field(default_factory=list)
    timeout: float = 120.0
    options: dict[str, Any] = field(default_factory=dict)
    redact_patterns: list[str] = field(default_factory=list)
    path: Path | None = None  # the file this came from, if any


def config_path() -> Path:
    if os.environ.get(CONFIG_ENV):
        return Path(os.environ[CONFIG_ENV])
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "spark-explain" / "config.yaml"


def _section(data: dict[str, Any], name: str, where: Path) -> dict[str, Any]:
    value = data.get(name) or {}
    if not isinstance(value, dict):
        raise ConfigError(f"{where}: '{name}' must be a mapping")
    return value


def load_config(path: Path | None = None) -> Config:
    path = path or config_path()
    config = Config()
    if path.is_file():
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError as exc:
            raise ConfigError(f"{path}: not valid YAML: {exc}") from None
        if not isinstance(data, dict):
            raise ConfigError(f"{path}: must be a mapping")
        suggest = _section(data, "suggest", path)
        redact = _section(data, "redact", path)
        config.path = path
        config.provider = str(suggest.get("provider", config.provider))
        command = suggest.get("command", [])
        if isinstance(command, str):
            command = shlex.split(command)
        if not isinstance(command, list) or not all(isinstance(c, str) for c in command):
            raise ConfigError(f"{path}: 'suggest.command' must be a string or a list of strings")
        config.command = command
        timeout = suggest.get("timeout", config.timeout)
        if not isinstance(timeout, (int, float)) or isinstance(timeout, bool) or timeout <= 0:
            raise ConfigError(f"{path}: 'suggest.timeout' must be a positive number of seconds")
        config.timeout = float(timeout)
        options = suggest.get("options", {})
        if not isinstance(options, dict):
            raise ConfigError(f"{path}: 'suggest.options' must be a mapping")
        config.options = options
        patterns = redact.get("patterns", [])
        if not isinstance(patterns, list) or not all(isinstance(p, str) for p in patterns):
            raise ConfigError(f"{path}: 'redact.patterns' must be a list of regexes")
        config.redact_patterns = patterns
    if os.environ.get(COMMAND_ENV):
        config.command = shlex.split(os.environ[COMMAND_ENV])
    return config
