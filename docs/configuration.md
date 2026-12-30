---
title: Configuration
description: Model, kernel, network, data-directory, and CLI configuration.
outline: deep
status: current
audience: [operators, contributors, users]
verified_commit: b8ae8e966
last_verified: 2026-12-29
owner: OpenAI4S maintainers
---

# Configuration

> Verified against repository revision `b8ae8e966` on 2026-12-29. Provider
> defaults are convenience defaults, not an availability guarantee.

Configuration is read from environment variables or a git-ignored `.env` at
the repository root; `OPENAI4S_SKIP_DOTENV=1` skips the `.env` loader entirely.
Non-secret settings generally have usable defaults; model API keys
intentionally do not. The daemon can start without a key, but a live provider
call fails until the selected provider is configured. **You rarely need to
touch files** — set your model from the UI (**Settings → Models**, or the
First-run setup wizard). To configure by environment instead, copy
`.env.example` to `.env`.

## Model providers

One `OPENAI4S_LLM_PROVIDER` (default `ark`) selects a provider; each ships a default `base_url` and `model`, so usually you only set the key. Four wire formats live behind one normalized `host.llm`: OpenAI-compatible `/chat/completions`, OpenAI `/responses`, Anthropic `/v1/messages`, and Gemini `generateContent`.

| provider | name in the UI | wire | default model | vision |
|---|---|---|---|:---:|
| `ark` | Ark-compatible | openai | `doubao-seed-2.1-pro` (+11 more Agent Plan presets) | ✅ |
| `stepfun` | StepFun (Step Plan) | openai | `step-5-preview` | ✅ (not `step-3.5-flash*`) |
| `chatgpt` | OpenAI-compatible | openai | `gpt-5` | ✅ |
| `openai_responses` | OpenAI Responses | responses | `gpt-5` | — |
| `claude` | Anthropic-compatible | anthropic | `claude-sonnet-4-5` | ✅ |
| `gemini` | Gemini-compatible | gemini | `gemini-2.5-flash` | ✅ |
| `ollama` | Ollama | openai | `gemma4:31b` (Ollama cloud) | ✅ |

The provider id is what `OPENAI4S_LLM_PROVIDER` and `openai4s init --provider`
take. `chatgpt` is the id of the OpenAI-compatible `/chat/completions`
protocol, so it is also the one for other OpenAI-compatible endpoints; set the
base URL.

`ark` defaults to Volcengine's Agent Plan gateway (`plan/v3`): one endpoint and
key serving the plan's text models. The model catalog lists twelve of them:
`doubao-seed-2.1-pro`, `doubao-seed-evolving`, `doubao-seed-2.1-lite`,
`doubao-seed-2.0-mini`, `glm-5.3`, `glm-5.3-flash`, `kimi-k3.1-pro`,
`kimi-k2.8-preview`, `deepseek-v4-{pro,flash}`, `deepseek-v4.1-flash`, and
`deepseek-v4.1-flash-economy`. The gateway answers other ids with HTTP 404
`UnsupportedModel`; the 1.0.0 `doubao-seed-2.0-{pro,code,lite}` and `minimax-*`
presets are no longer listed. These are catalog presets, not saved profiles:
no profile is pre-registered, so save one for each model you want to switch
to. Without a key the daemon still starts; the UI shows a *"configure your API
key"* banner until you set one.

`stepfun` defaults to StepFun's Step Plan subscription channel
(`https://api.stepfun.ai/step_plan/v1`) and reads `STEP_API_KEY` or
`STEPFUN_API_KEY` as its native key variables. `ollama` defaults to Ollama's
cloud endpoint (`https://ollama.com/v1`) with `OLLAMA_API_KEY`; for a local
Ollama server, set the base URL to `http://127.0.0.1:11434/v1` and the model
to an installed name. For `ark` and `stepfun` the Engine offers its own
`run_cell` call beside the tools from the first call, because these models
tend to call a tool instead of writing a fenced cell; other providers are
offered it only after they announce a cell twice without sending one.

`base_url` and `model` resolve **per-provider OpenAI4S var → generic OpenAI4S
var → provider built-in default**. `api_key` resolves the per-provider
OpenAI4S var and the generic `OPENAI4S_LLM_API_KEY`, then tries the provider's
conventional native variable (for example `ANTHROPIC_API_KEY`); it has no
credential default. **A saved setting wins over all of these:** the provider,
model, base URL, and key stored by Settings → Models or `openai4s init` are
read before any environment variable, so editing `.env` does not change a
model that was saved once. `openai4s doctor` says where the reported model came
from and names an environment variable that a saved value overrides. The base
URL of a saved profile is either empty, in which case it resolves as above, or
an absolute `http://` or `https://` URL; anything else is refused. The
`openai_responses` provider uses the stateless Responses API wire and preserves
function-call/reasoning output items across turns; its current adapter is
text/tool-only.

A deployment can register another provider over one of the four shipped wires
without editing the chat router; see the
[Backend extension guide](backend-extension-guide.md#add-an-llm-provider-or-model).

## Kernel environments (conda)

The core engine stays standard-library-only. **Starting the daemon never
modifies a Python environment:** `serve` only reports which baseline
scientific packages are missing (on stderr and through
`GET /api/v1/kernel/packages`, phase `needs_provision`). Installing is an
explicit act: `openai4s setup`, or Settings → Compute in the UI. Operators
should prebuild and validate the environments.

Heavier toolchains live in Conda specs under
[`envs/`](https://github.com/PKU-YuanGroup/OpenAI4S/tree/main/envs). By default
`openai4s setup` builds managed generations under `<data_dir>/environments`,
the same transaction as `openai4s env apply`: each generation is verified
before it becomes current, the previous one is kept for
`openai4s env rollback`, nothing is written into your own conda installation,
and a managed environment wins over a conda env of the same name. `--profile
standard` builds the everyday Python + R pair; no profile (or `--profile
full`) builds all four default environments. `--update` builds a fresh
generation even when the spec is unchanged; `--in-place` instead creates
ordinary conda envs in your conda tool's own envs directory. Use `--dry-run` to
preview and `--only <name>` for one environment.

- **`python`** *(default)* — NumPy / pandas / SciPy / matplotlib / seaborn / Pillow / PDFium, plus scanpy / anndata / Leiden / UMAP / scikit-learn / RDKit / fair-esm.
- **`struct`** — torch + fair-esm + biotite.
- **`phylo`** — MAFFT / IQ-TREE / FastTree / trimAl / BioPython / ete3.
- **`r`** — R 4.5 / tidyverse / data.table / ggplot2 / survival / survminer / lme4 / broom / R Markdown / knitr / jsonlite / Pandoc.

An opt-in `deep-learning` environment (CPU PyTorch and related packages) is
built only when named, with `openai4s setup --profile deep-learning`; neither
the default build nor `--profile full` includes it.

When the standard environment is incomplete, remediation stays an explicit,
managed transaction. `plan` is read-only; `apply` builds fresh generations and
verifies them before it moves the `current` pointer, so a failed build leaves
the previous generation selected:

```bash
openai4s env plan python r --repair
openai4s env apply python r --repair
```

## Ports & data

`OPENAI4S_HOST` (`127.0.0.1`) · `OPENAI4S_PORT` (`8760`) · `OPENAI4S_DATA_DIR` (`~/.openai4s`, holds the SQLite db, artifacts, logs, pidfile, and the access token). Every CLI command also takes `--data-dir PATH`, which wins over `OPENAI4S_DATA_DIR`; give each instance its own data directory and port. See [Security](security.md) for remote / SSH-tunnel access.

The daemon requires its access token on every bind, loopback included. The
token is stored in `<data_dir>/access-token` and survives restarts;
`openai4s url` prints a sign-in link. `OPENAI4S_TOKEN` supplies the token to CLI
subcommands when the calling user cannot read that file. `OPENAI4S_REQUIRE_TOKEN`
was **removed in 0.3.0** and is ignored: it can no longer turn the gate off.

`OPENAI4S_SEED_DEMO` (`0`) — set to `1` to run the bundled example analysis at
startup. Unset, a fresh boot runs no cells and calls no external API; the
workbench offers the example behind a button instead.

`OPENAI4S_NOTEBOOK_REPL` (unset) — set to `1` to force the web UI's manual
Notebook cells (arbitrary kernel code from the right panel) on. Without it they
follow the Settings switch for manual Notebook cells, which is off by default;
while they are off the Notebook is a read-only execution trace (see
[Security](security.md)).

`OPENAI4S_TEAM_MODE` (unset) — set to `1` to require account sign-in for the
opt-in multi-user mode. Accounts are managed with `openai4s user`. Team mode
does not make the daemon safe to expose; keep it behind a TLS reverse proxy or
an SSH tunnel.

`OPENAI4S_EGRESS` (unset: `ask`) — the network egress mode for the agent's web
tools and for Cell HTTP(S) through the kernel egress proxy. `ask`, the
default, raises the domain approval card before reaching a host outside the
allowlist categories switched on in Settings → Network, and refuses an
unattended run; `allowlist` applies the domain allowlist strictly; `off` checks
nothing. Without the variable the mode follows the Network settings page; with
it set, that switch is locked.

`TINYFISH_API_KEY`, `SPECSTREAM_API_KEY`, `OPENAI4S_TAVILY_API_KEY`, and
`YDC_API_KEY` (You.com) — keys for backup web search engines. Settings →
Network can save them as well, switches each engine on or off, and sets their
order. With an Agent Plan key configured, Doubao Search answers before them.
Ollama web search, where it is configured, takes precedence over all of these.
TinyFish, SpecStream, and the keyless Parallel start off; TinyFish, SpecStream,
and Tavily work only with a key.

`OPENAI4S_KERNEL_SANDBOX` (`auto`) — `enforce` fails closed when Seatbelt or
bubblewrap cannot prove the boundary; `auto` warns and continues unsandboxed;
`off` disables the OS boundary. Any other value keeps every kernel from
starting. In team mode a Cell is refused when the boundary cannot be
established, even under `auto`. Diagnostics says so when no Cell can run with
the current settings.

## Optional Jupyter adapter

The daemon and KernelSpec tooling remain zero-dependency. Install the optional
wire stack only when an external Jupyter client should launch a standalone
OpenAI4S Python/R worker:

```bash
python -m pip install 'ipykernel>=7,<8'
openai4s jupyter describe
openai4s jupyter install
```

`openai4s jupyter export <directory>` writes specs without installing them;
`install --prefix <prefix>` targets `<prefix>/share/jupyter/kernels`. See
[Optional Jupyter compatibility](jupyter.md) for the independent-namespace and
Host-RPC limitations.

## CLI

`openai4s <command> --help` has the details for each subcommand.

```bash
openai4s init      # guided first-run model configuration
openai4s doctor    # model, runtime, sandbox, disk, connectors; no daemon needed
openai4s serve     # daemon + web UI (foreground; --detached to background)
openai4s url       # print a sign-in link (single use, 3 minutes)
openai4s open      # open the running daemon in a browser, signed in
openai4s status    # is it up? (never prints the access token)
openai4s stop      # stop the daemon
openai4s service install|uninstall|status|print   # start at login, restart after a crash
openai4s run "…"   # one task in this terminal, no daemon
openai4s setup     # build the kernel environments (managed generations)
openai4s env plan|apply|list|rollback|recover     # environments as a transaction
openai4s jupyter describe|export|install          # optional KernelSpec bridge
openai4s logs      # the daemon's event log
openai4s diagnostics -o bundle.zip                # redacted support bundle
openai4s verify-package|inspect-package <file>    # exported session packages
openai4s benchmark # workflow benchmark against the real subsystems
openai4s update    # check for, or install, a new release
openai4s share …   # read-only session shares through a relay
openai4s relay …   # run the public share relay
openai4s cluster … # batch jobs through the daemon
openai4s user …    # team-mode accounts
openai4s lab …     # the simulated OpenMHS lab
```
