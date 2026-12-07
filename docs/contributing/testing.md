---
title: Testing and validation
description: Test layers and runtime checks required for OpenAI4S changes.
status: current
audience:
  - contributors
  - operators
verified_commit: d12ab264e
last_verified: 2026-12-07
owner: OpenAI4S maintainers
---

# Testing and validation

The default test suite is an offline gate: LLM calls are mocked, user data is
redirected to temporary directories, and the opt-in markers for external
resources, live network, live LLM providers, GPU, SSH, Docker, lab hardware,
and real browsers are deselected. A test that needs one of those resources must
carry the matching marker; `--strict-markers` rejects an unregistered one.

## Local gates

```bash
uv run python scripts/check_changes.py --dry-run   # print the gates this change needs
uv run python scripts/check_changes.py             # run them
uv run pytest tests/test_kernel.py -k name         # scope it while iterating
```

`scripts/check_changes.py` chooses the offline CI gates from the files a change
touches and runs every selected gate even after one fails. Pre-commit (format,
lint, strict mypy, and the bilingual README pair each directory keeps) and the
parallel pytest suite always run. Server changes add the route response-contract
and response-schema captures; agent, Host, orchestration, and RL changes add the
offline `pr` harness tier; `frontend/` changes add the frontend tests and build;
packaging inputs add the wheel build and artifact verification. The whole suite
runs for more than ten minutes on four workers.

CI runs more than this script: the offline suite on Python 3.11, 3.12, 3.13,
and 3.14, the source credential scan, real-browser jobs, and the Linux and
macOS sandbox smokes. A test that replaces a backend service with a stub
carries `@pytest.mark.stubbed_backend`, so the response-shape capture does not
publish the stub's shape as the route's contract. Changes to this documentation
site are checked in its own repository with `npm run docs:check` and
`npm run docs:build`.

Run focused tests while developing, then run the selected gates before handoff.

| Change | Minimum focused gate |
|---|---|
| Agent routing or completion | `tests/test_agent_engine.py`, `tests/test_actions.py`, `tests/test_structured_finalize.py` |
| Kernel/Host protocol | `tests/test_kernel.py`, relevant R/supervisor/sandbox tests |
| Permissions/security | permission, Host contract, egress, sandbox, and security suites |
| Store/repository | the owning repository tests plus Store compatibility tests |
| Gateway/session behavior | Gateway, session service, coordinator, and Web static-contract tests, plus the route response captures |
| Web workbench | `npm test --prefix frontend` and `npm run build --prefix frontend` |
| Artifacts/recovery | artifact manager/repository, checkpoint, recovery, and branch tests |
| Skills | discovery, versions, product surface, and the specific Skill test |
| Packaging | `tests/test_release_gates.py`, `tests/test_release_pipeline.py`, and artifact verification |
| Documentation | VitePress build, internal-link check, locale parity, Mermaid and search smoke |

## Runtime validation beyond unit tests

Tests are the floor for kernel, WebSocket, artifact, and browser behavior. When
those surfaces change:

1. start the real workbench with `./start.sh` or `openai4s serve`, with
   `OPENAI4S_DATA_DIR` pointing at a scratch directory and
   `OPENAI4S_SKIP_DOTENV=1`, never against your real data directory;
2. run a model-free or mocked scenario where possible;
3. execute a Python cell and, when relevant, an R cell;
4. verify Notebook events, Artifact capture, cancellation, and reconnect state;
5. use the browser smoke test for user-visible changes.

A route or service that exists is not a finished feature: check its UI call
site as well. The Jupyter adapter, remote compute, live LLM providers, SSH
hosts, GPUs, and real browsers are opt-in environments. Never add them to the
default offline gate.

## Protocol-sensitive review checklist

- Does one component still own the kernel frame reader?
- Does every native tool declaration receive one canonical result?
- Can cancellation target only the exact execution owner and kernel lease?
- Does a failure preserve a truthful Action Ledger and execution attempt?
- Are filesystem, SQLite, kernel, and WebSocket commit points described
  separately rather than presented as one transaction?
- Are secrets absent from worker environments, logs, fixtures, and generated
  documentation?
- Does the change preserve zero hard dependencies in the Python core?

See [Release validation](../release-validation.md) for wheel, source archive,
and desktop-package checks.
