---
title: Release validation
description: Source, archive, wheel, desktop-package, and publication validation gates.
outline: deep
status: current
audience: [contributors, operators]
verified_commit: b8ae8e966
last_verified: 2026-12-29
owner: OpenAI4S maintainers
---

# Release validation

> Verified against repository revision `b8ae8e966` on 2026-12-29.

OpenAI4S treats the installable artifacts as a separate contract from the
source checkout. A passing source-tree test run is not sufficient: the wheel
must contain the Web workbench, R worker, compute templates, bundled Skills,
and conda environment specifications, and it must remain importable without
installing optional science packages.

## Local gate

Run the source scan before building. It considers Git-tracked and non-ignored
files, suppresses matched values from its output, and has a deterministic
filesystem fallback for unpacked source archives. Before tagging, check the
tag you are about to create: its version must match `pyproject.toml` and
`openai4s.__version__` exactly.

```bash
python scripts/source_secret_scan.py
python scripts/verify_release_tag.py vX.Y.Z   # the tag you are about to create
uv build --no-sources --out-dir dist --clear
python scripts/verify_release_artifacts.py dist
```

Then install the wheel in a new environment without resolving or downloading
runtime dependencies. Run the smoke script from outside the checkout so an
editable/source import cannot produce a false pass.

```bash
python -m venv /tmp/openai4s-release-venv
/tmp/openai4s-release-venv/bin/python -m pip install \
  --no-index --no-deps dist/openai4s-*.whl
(cd /tmp && env -u PYTHONPATH \
  /tmp/openai4s-release-venv/bin/python \
  "$OLDPWD/scripts/release_import_smoke.py")
```

The build backend itself is declared by `pyproject.toml` and may need to be
bootstrapped by `uv` on a cold machine. Artifact verification, wheel
installation, and import/CLI smoke use no package index and no application
credentials.

A database whose schema is newer than the program supports is refused before
application initialization writes anything. The CLI performs a read-only SQLite
preflight, and foreground and detached startup report `future_schema` with the
actual and supported versions (1.0.5 supports schema 54). The guard exists from
0.3.0 on: it does not protect a downgrade to a release that predates it, and it
never downgrades a database or rewrites its version. A successful upgrade keeps
one copy of the previous database, `openai4s.db.pre-upgrade.bak`, which the next
successful upgrade replaces. That copy is not a verified snapshot and does not
cover workspace files, external credentials, or remote job state, so back up the
whole data directory before upgrading (see
[Data, backup & restore](operations/data-management.md)).

## Desktop packages and container image

The desktop packages are separate contracts that the wheel checks cannot see.
They do not install the wheel: each embeds a relocatable standalone CPython
with the science stack from `scripts/bundled_packages.txt` pre-installed and
ships the source tree. The builders install that manifest and the verifiers
assert that each import resolves from inside the bundle, so the installed set
and the checked set cannot drift.

### macOS image

```bash
bash scripts/build_macos_dmg.sh                                  # Apple Silicon
python3 scripts/verify_macos_bundle.py dist/OpenAI4S-*.dmg
```

The verifier attaches the image read-only and fails closed on a runtime that
does not relocate, a half-installed science stack, a missing Web UI or R
worker, an invalidated signature, or a `.env` file swept into the bundle. The
image cannot be cross-built, and Intel Macs install from PyPI. The image
bundles Python only. The R kernel needs a conda environment, which the shipped
`openai4s setup` command builds; until then the R channel reports that its
interpreter is unavailable instead of falling back to Python.

Signing is recorded as one state per image, computed from evidence rather than
from configuration:

| State | Meaning | Publishable |
|---|---|---|
| `verified` | Developer ID signature and completed notarization | yes |
| `not_notarized` | Developer ID signature, notarization not established | no |
| `preview` | ad-hoc signature | no |
| `not_configured` | no signature evidence, or none that could be read | no |

`build_macos_dmg.sh` uses a Developer ID identity when one is configured and
available, and otherwise signs ad hoc. It never submits the image to Apple;
`scripts/notarize_macos_dmg.sh` is the separate notarization and stapling
step. The DMGs published so far are ad-hoc signed and were attached to the
release outside the publishing workflow, so macOS asks for *Open Anyway* on
first launch and the release evidence archive does not cover them.

### Linux bundle

```bash
bash scripts/build_linux_bundle.sh                               # native
python3 scripts/verify_linux_bundle.py \
  --source-sha "$(git rev-parse HEAD)" \
  --smoke-report /tmp/runtime-smoke.json \
  dist/OpenAI4S-*-linux-x86_64.tar.gz
```

The Linux bundle can be cross-built because nothing in it is compiled, but a
foreign host cannot execute it, so the verifier reports whether it reached a
static inspection or an executed import probe. On a matching host it also runs
the shipped `install.sh` and `uninstall.sh`.

The release then runs
[`scripts/installed_runtime_smoke.py`](https://github.com/PKU-YuanGroup/OpenAI4S/blob/main/scripts/installed_runtime_smoke.py)
against the exact tarball it is about to publish. The smoke unpacks it into a
directory whose name contains a space and starts the bundle's own daemon on an
isolated data directory and a random loopback port, with model keys and
`OPENAI4S_LLM_*` settings removed from the environment. Its checks are `serve`,
`auth` (2xx with the access token, 401 without it), `kernel_origin`,
`state_shared`, `artifact_capture`, `figure`, `exact_version`,
`restart_readback`, `browser_open`, and `clean_exit`. A release build receipt
must record every one of them as `passed`; a skip, `not_run`, or timeout is a
refusal. The installed wheel runs the same scenario, with `figure` marked not
applicable because the wheel has no science extras. A nightly CI job runs the
bundle smoke so a packaging regression shows up before release day.

An upgrade scenario follows the fresh install. It starts from a fixed earlier
release, the baseline, whose Linux bundle `release.yml` pins by name, version,
and SHA-256; the current pin is 1.0.2, which writes schema 45. The baseline
bundle writes a project, a session, Cells, and two versions of a CSV; the
candidate takes over the same data directory, migrates it, and must read every
record back byte for byte, including after a restart. Finally a copy taken
before the migration is restored and the baseline bundle must read it. Receipts
for Linux bundles after 1.0.1 must carry this upgrade readback with all fourteen
checks passed. The baseline need not be the release just before the candidate,
and nothing in the workflow reads back data written by that previous release.
The scenario covers the Linux x86_64 bundle only; the wheel, container image,
Windows package, and macOS image keep their own evidence.

### Windows package

```bash
bash scripts/build_windows_zip.sh
python3 scripts/verify_windows_zip.py dist/OpenAI4S-*-windows-x86_64.zip
```

This is not a native Windows build: the kernel spawn path refuses `win32`. The
ZIP is a Windows launcher around the same Linux tarball, which it installs into
WSL2 on first run; the release job reuses the receipted Linux artifact instead
of rebuilding it. The launcher prefers Ubuntu 24.04, refuses WSL1, requires
bubblewrap 0.8.0 or newer, starts the daemon with
`OPENAI4S_KERNEL_SANDBOX=enforce`, and opens the URL from `openai4s url`. The
verifier fails on any shipped `.exe`, `.dll`, or `.pyd` and on a launcher that
starts Python on the Windows side. A `windows-latest` CI job parses the packaged
PowerShell launcher and, on a runner without WSL, asserts that it refuses with
the `wsl --install` instructions.

### Container image

The image is built from the repository `Dockerfile` on Python 3.14, and
`scripts/container_smoke.sh` checks that it builds and serves. The CI job that
builds it does not replace the offline test matrix, which runs Python 3.11,
3.12, 3.13, and 3.14.

## Enforced contracts

The release jobs in `.github/workflows/ci.yml` run on pull requests, pushes to
`main`/`next`, the nightly schedule, and manual dispatch. They enforce:

- no credential-shaped token or private-key material in release sources;
- exactly one wheel and one sdist with safe archive paths;
- no `.env`, VCS metadata, cache directories, or bytecode in either archive;
- `Requires-Python >=3.11`, a `py3-none-any` wheel, and the `openai4s` console
  entry point;
- no non-extra `Requires-Dist` metadata (the core remains zero-dependency);
- presence of Web UI, R, compute, Skills, environment, provider SDK, and worker
  runtime resources;
- install with `pip --no-index --no-deps`, representative architecture imports,
  installed-resource checks, and an isolated `python -m openai4s --help`, on
  the default CI interpreter and again on the floor interpreter, CPython 3.11;
- real Linux bubblewrap Python and R kernels under team read isolation, with
  private PID namespaces, interrupt delivery, and execution in the same kernel
  generation after the interrupt.

The Linux interrupt job deliberately allows raw worker networking, so it attests
only the private-PID interrupt and persistence contract. The complete Linux
filesystem-and-egress boundary runs as its own CI job, which also runs
sandbox-provider jobs through the remote-compute helper inside a real bubblewrap
boundary. The normal CI browser smoke and the nightly macOS Seatbelt smoke also
remain separate, because they exercise runtime, browser, and operating-system
boundaries rather than archive integrity.

## Trusted publication

Publishing is isolated in `.github/workflows/release.yml`, which runs only on a
maintainer's manual dispatch; no release event triggers it. A maintainer
creates an annotated tag and a non-prerelease **draft** release for it, then
dispatches the workflow from `main` with that tag. A `publish=true` run builds
from the immutable commit the tag points to, re-runs the offline gates into a
quality receipt, builds and verifies every asset, stages the assets on the
draft, publishes the wheel and sdist to PyPI, and only then makes the GitHub
Release public. A `publish=false` run is a rehearsal that changes neither the
draft nor either channel. PyPI publication uses OIDC trusted publishing from a
protected environment; the PyPI job is the only job that receives
`id-token: write`, and no long-lived PyPI token is accepted. Never publish the
GitHub Release by hand: a release that is already public cannot be staged.

Before approving the PyPI deployment, a maintainer installs the Windows ZIP of
the same run on a throwaway WSL2 distribution, works through a fixed checklist
(digest, start, browser sign-in, an offline Python sample, read-back after
restart and relaunch, R reported unavailable, sandbox enforced, status and
stop), and verifies the resulting host record with
`python scripts/release_receipts.py verify-windows-host`. R is not exercised by
that check, and it covers one x86_64 host, not Windows on ARM or the Windows
10/11 matrix.

Every run, including one that stopped, seals
`openai4s-<version>-evidence.zip` beside the distributions:

```bash
uv run openai4s verify-package dist/openai4s-X.Y.Z-evidence.zip
```

The verifier establishes internal consistency: every listed file matches its
recorded hash, and anything present but unlisted is a problem. It does not
establish who produced the bundle, and the provenance statement inside it is
unsigned and says so. The public GitHub layout is the Linux and Windows
packages, the evidence archive, and `SHA256SUMS` (plus a DMG only when it is
notarized); wheels and sdists are distributed by PyPI and containers by GHCR.
The workflow's `macos_asset` input defaults to `omit`, and the release mode
refuses any DMG that is not both Developer-ID-signed and notarized.

## Deliberate remaining external gates

Pull-request CI does not publish packages, sign or notarize native executables,
or perform live-provider, GPU, SSH, and laboratory validation. Publication needs
a non-prerelease draft release, a maintainer's `publish=true` dispatch, and the
separately protected OIDC environment described above. The other operations
require an explicit identity, network service, credential, or hardware and must
stay out of secret-free pull-request execution.

Before a release, a maintainer runs the real-model evaluation by hand:

```bash
uv run pytest harness/live_eval -m live_llm -s
```

It drives sixteen scored tasks through an isolated daemon with a real model and
needs a real API key, so neither the default suite nor CI runs it. A person
compares its scores with the previous release's run; the scores gate nothing on
their own.
