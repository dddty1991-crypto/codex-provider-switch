# codex-provider-switch

Switch the model provider [Codex](https://developers.openai.com/codex/) uses
— official OpenAI, a local LiteLLM proxy in front of Gemini, an API gateway,
whatever — with one command, instead of hand-editing `~/.codex/config.toml`
every time.

```bash
codex-switch add gemini --base-url http://127.0.0.1:4000/v1 \
    --model gemini-3.8-flash --env-key LITELLM_MASTER_KEY
codex-switch add gateway --base-url https://your-gateway.example/v1 \
    --model gpt-5 --env-key GATEWAY_API_KEY

codex-switch use gemini     # Codex now talks to the local proxy
codex-switch use gateway    # ...and back again
codex-switch list           # * marks the active provider
codex-switch doctor gemini  # is the env var set? (never prints the key)
```

## Why

Codex reads `model` / `model_provider` and a `[model_providers.<name>]`
table from `~/.codex/config.toml`. If you bounce between providers — say a
local proxy for one model family and a gateway for another — editing that
file by hand is error-prone, and one bad edit can take your MCP server
config with it.

`codex-switch` manages only its own marked block in the file:

- your existing settings (approval policy, MCP servers, ...) are preserved;
- every switch writes a timestamped `config.toml.bak-*` backup first;
- API keys are **never stored or printed** — a provider only records the
  *name* of the environment variable Codex should read (`env_key`).

## Install

Requires Python 3.11+. No third-party dependencies.

```bash
pipx install codex-provider-switch   # or: pip install codex-provider-switch
```

From source:

```bash
git clone <this repo>
cd codex-provider-switch
pip install .
```

## Usage

| Command | What it does |
| --- | --- |
| `codex-switch add <name> --base-url URL --model ID [--env-key VAR] [--wire-api responses\|chat] [--force]` | Register a provider |
| `codex-switch use <name>` | Point Codex at that provider (with backup) |
| `codex-switch list` | List providers, `*` = active |
| `codex-switch current` | Print the active provider |
| `codex-switch doctor <name>` | Check env var presence and settings |
| `codex-switch remove <name>` | Forget a provider |

Providers are stored in `~/.codex-switch/providers.json`
(override with `CODEX_SWITCH_HOME`). The Codex config path follows
`CODEX_HOME`, defaulting to `~/.codex/config.toml`.

## Safety notes

- Keep local proxies bound to `127.0.0.1`; a proxy listening on all
  interfaces exposes your API quota to the local network.
- `doctor` reports whether an env var is set, never its value.

## Development

```bash
python -m unittest discover -s tests -v
```

## License

MIT
