"""Core logic: provider registry + safe rewriting of ~/.codex/config.toml.

Design goals:
- Never store or print API keys. Providers reference an environment
  variable name (``env_key``); the secret stays in the user's shell.
- Never destroy the user's existing Codex config. We only manage a
  clearly marked block plus the two top-level keys Codex reads
  (``model`` / ``model_provider``), and we keep a timestamped backup
  of the previous file on every switch.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import time
from dataclasses import asdict, dataclass
from pathlib import Path

BEGIN = "# >>> codex-provider-switch (managed, do not edit) >>>"
END = "# <<< codex-provider-switch <<<"
BEGIN_TABLE = "# >>> codex-provider-switch provider table >>>"
END_TABLE = "# <<< codex-provider-switch provider table <<<"

_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")


@dataclass
class Provider:
    name: str
    base_url: str
    model: str
    env_key: str = ""
    wire_api: str = "responses"

    def validate(self) -> None:
        if not _NAME_RE.match(self.name):
            raise ValueError(
                f"invalid provider name {self.name!r}: use letters, digits, '-' or '_'"
            )
        if not self.base_url.startswith(("http://", "https://")):
            raise ValueError(f"base_url must start with http:// or https://: {self.base_url!r}")
        if not self.model.strip():
            raise ValueError("model must not be empty")
        if self.env_key and not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", self.env_key):
            raise ValueError(f"env_key must be an environment variable name: {self.env_key!r}")


def default_home() -> Path:
    return Path(os.environ.get("CODEX_SWITCH_HOME", Path.home() / ".codex-switch"))


def default_codex_config() -> Path:
    return Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")) / "config.toml"


class Registry:
    """JSON-backed list of providers, stored outside the Codex config."""

    def __init__(self, home: Path | None = None):
        self.home = home or default_home()
        self.path = self.home / "providers.json"

    def load(self) -> dict[str, Provider]:
        if not self.path.exists():
            return {}
        data = json.loads(self.path.read_text(encoding="utf-8"))
        return {name: Provider(**raw) for name, raw in data.items()}

    def save(self, providers: dict[str, Provider]) -> None:
        self.home.mkdir(parents=True, exist_ok=True)
        payload = {name: asdict(p) for name, p in sorted(providers.items())}
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        tmp.replace(self.path)

    def add(self, provider: Provider, overwrite: bool = False) -> None:
        provider.validate()
        providers = self.load()
        if provider.name in providers and not overwrite:
            raise ValueError(f"provider {provider.name!r} already exists (use --force to replace)")
        providers[provider.name] = provider
        self.save(providers)

    def remove(self, name: str) -> None:
        providers = self.load()
        if name not in providers:
            raise ValueError(f"no such provider: {name!r}")
        del providers[name]
        self.save(providers)

    def get(self, name: str) -> Provider:
        providers = self.load()
        if name not in providers:
            known = ", ".join(sorted(providers)) or "(none yet)"
            raise ValueError(f"no such provider: {name!r}. Known providers: {known}")
        return providers[name]


def _toml_str(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def render_header(provider: Provider) -> str:
    return "\n".join([
        BEGIN,
        f"model = {_toml_str(provider.model)}",
        f"model_provider = {_toml_str(provider.name)}",
        END,
    ]) + "\n"


def render_table(provider: Provider) -> str:
    lines = [
        BEGIN_TABLE,
        f"[model_providers.{provider.name}]",
        f"name = {_toml_str(provider.name)}",
        f"base_url = {_toml_str(provider.base_url)}",
        f"wire_api = {_toml_str(provider.wire_api)}",
    ]
    if provider.env_key:
        lines.append(f"env_key = {_toml_str(provider.env_key)}")
    lines.append(END_TABLE)
    return "\n".join(lines) + "\n"


def _strip_one(text: str, begin: str, end: str) -> str:
    if begin not in text:
        return text
    before, _, rest = text.partition(begin)
    _, _, after = rest.partition(end)
    return before.rstrip("\n") + "\n" + after.lstrip("\n")


def strip_managed(text: str) -> str:
    """Remove previously managed blocks, keeping everything else."""
    text = _strip_one(text, BEGIN, END)
    text = _strip_one(text, BEGIN_TABLE, END_TABLE)
    return text.strip("\n") + ("\n" if text.strip() else "")


def current_provider(config_path: Path) -> str | None:
    if not config_path.exists():
        return None
    text = config_path.read_text(encoding="utf-8")
    if BEGIN not in text:
        return None
    block = text.partition(BEGIN)[2].partition(END)[0]
    match = re.search(r'^model_provider\s*=\s*"([^"]+)"', block, re.MULTILINE)
    return match.group(1) if match else None


def apply_provider(provider: Provider, config_path: Path) -> Path | None:
    """Write provider into the Codex config. Returns backup path, if any."""
    provider.validate()
    config_path.parent.mkdir(parents=True, exist_ok=True)
    backup = None
    existing = ""
    if config_path.exists():
        existing = config_path.read_text(encoding="utf-8")
        if existing.strip():
            stamp = time.strftime("%Y%m%d-%H%M%S")
            backup = config_path.with_name(f"config.toml.bak-{stamp}")
            shutil.copy2(config_path, backup)
    kept = strip_managed(existing)
    # Header keys must precede any [table] in TOML; the provider table
    # goes last so the user's own top-level keys stay top-level.
    new_text = render_header(provider)
    if kept.strip():
        new_text += "\n" + kept
    new_text += "\n" + render_table(provider)
    tmp = config_path.with_suffix(".toml.tmp")
    tmp.write_text(new_text, encoding="utf-8")
    tmp.replace(config_path)
    return backup


def doctor(provider: Provider) -> list[str]:
    """Human-readable checks. Never prints secret values."""
    checks = []
    if provider.env_key:
        present = bool(os.environ.get(provider.env_key))
        checks.append(
            f"env {provider.env_key}: {'set' if present else 'MISSING (export it in your shell)'}"
        )
    else:
        checks.append("env key: none configured (provider may not need one)")
    checks.append(f"base_url: {provider.base_url}")
    checks.append(f"model: {provider.model} (wire_api={provider.wire_api})")
    return checks
