"""Command line interface for codex-provider-switch."""

from __future__ import annotations

import argparse
import sys

from . import __version__
from .core import Provider, Registry, apply_provider, current_provider, default_codex_config, doctor


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="codex-switch",
        description="Switch the model provider Codex uses, without hand-editing config.toml.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    add = sub.add_parser("add", help="register a provider (API key stays in an env var)")
    add.add_argument("name", help="short name, e.g. gemini or jarvis")
    add.add_argument("--base-url", required=True, help="API base URL, e.g. http://127.0.0.1:4000/v1")
    add.add_argument("--model", required=True, help="model id the provider serves")
    add.add_argument("--env-key", default="", help="name of the env var holding the API key")
    add.add_argument("--wire-api", default="responses", choices=["responses", "chat"])
    add.add_argument("--force", action="store_true", help="replace an existing provider")

    sub.add_parser("list", help="list registered providers")
    sub.add_parser("current", help="show which provider Codex is configured to use")

    use = sub.add_parser("use", help="point Codex at a provider (backs up config.toml first)")
    use.add_argument("name")

    remove = sub.add_parser("remove", help="forget a provider")
    remove.add_argument("name")

    check = sub.add_parser("doctor", help="check a provider's env var and settings")
    check.add_argument("name")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    registry = Registry()
    config = default_codex_config()
    try:
        if args.command == "add":
            provider = Provider(
                name=args.name,
                base_url=args.base_url,
                model=args.model,
                env_key=args.env_key,
                wire_api=args.wire_api,
            )
            registry.add(provider, overwrite=args.force)
            print(f"added provider {provider.name!r} -> {provider.base_url} ({provider.model})")
            if provider.env_key:
                print(f"remember to export {provider.env_key} in your shell; the key is never stored here.")
        elif args.command == "list":
            providers = registry.load()
            active = current_provider(config)
            if not providers:
                print("no providers yet. Add one with: codex-switch add <name> --base-url ... --model ...")
            for name in sorted(providers):
                p = providers[name]
                mark = "*" if name == active else " "
                print(f"{mark} {name:<16} {p.model:<28} {p.base_url}")
        elif args.command == "current":
            active = current_provider(config)
            print(active if active else "(not managed by codex-switch)")
        elif args.command == "use":
            provider = registry.get(args.name)
            backup = apply_provider(provider, config)
            print(f"Codex now uses {provider.name!r} ({provider.model} via {provider.base_url})")
            if backup:
                print(f"previous config backed up to {backup}")
        elif args.command == "remove":
            registry.remove(args.name)
            print(f"removed provider {args.name!r}")
        elif args.command == "doctor":
            provider = registry.get(args.name)
            for line in doctor(provider):
                print(line)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
