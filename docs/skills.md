---
title: Skills
description: Discovery, execution, ownership, and versioning of OpenAI4S Skills.
outline: deep
status: current
audience: [contributors, operators, users]
verified_commit: b8ae8e966
last_verified: 2026-12-29
owner: OpenAI4S maintainers
---

# Skills — capabilities as code, not schemas

> Verified against repository revision `b8ae8e966` on 2026-12-29. Inventory counts
> are generated from the bundled directories under `skills/`; they are not a
> compatibility promise.

A Skill is a directory under
[`skills/`](https://github.com/PKU-YuanGroup/OpenAI4S/tree/main/skills):

```
skills/example_stats/
    SKILL.md      recipe-centric doc (code examples, not a JSON schema)
    kernel.py     importable sidecar module (helper functions)
```

Skills are consumed by **writing code**. The loader surfaces each `SKILL.md` to the model via *progressive disclosure* (only a one-line summary up front; the full doc is fetched on demand with `host.search_skills(query)`), the kernel bootstrap finder binds each permitted Skill package to its exact discovered directory, and the agent runs e.g. `from example_stats.kernel import summary`. A Skill's capability lands as **callable Python inside the kernel** — the same principle as the core paradigm, not another tool schema.

Skills are on by default. **Settings → Skills** turns a bundled or personal
Skill on or off for every session, and a session keeps following that switch
after a change of branch or a revert to a checkpoint.

## Bundled Skills (618)

The catalog has two maintenance tiers: 57 curated OpenAI4S Skills and a pinned,
read-only import of all 561 MIT-licensed
[GPTomics/bioSkills](https://github.com/PKU-YuanGroup/OpenAI4S/tree/main/skills/bioskills)
recipes. Every imported recipe is individually searchable and loadable, but the
system prompt represents the collection with one aggregate line rather than 561
descriptions.

A **collection** is any directory under `skills/` that holds a
`COLLECTION.json` (an `id`, plus the `prompt_line` it wants in the system
prompt, where `{count}` is the number of members the caller can see) and keeps
its member Skills one level lower. The loader discovers collections from that
marker alone. `list_skills` returns the curated names plus one entry per
collection (pass `collection=<id>` and follow the returned `next_offset` to
enumerate one), and the Web catalog renders a collection as one collapsed row.
The collection's source commit, license, inventory, and per-file hashes live at
its own boundary; importing it installs no scientific packages and does not
imply that every optional tool is ready locally.

### Curated OpenAI4S Skills (57)

| category | Skills |
|---|---|
| **Empirical data preparation** | `panel-data-preprocessing` |
| **Information systems research** | `is-research-design` · `is-survey-measurement` · `is-qualitative-analysis` |
| **Empirical causal analysis** | `did-analysis` |
| **Structure prediction** (GPU) | `alphafold2` · `openfold3` · `boltz` · `chai1` · `esmfold2` |
| **Sequence / omics / docking** (GPU) | `fair-esm2` · `evo2` · `borzoi` · `scgpt` · `scvi-tools` · `diffdock` |
| **Single-cell analysis** (CPU) | `single-cell-rna-analysis` |
| **Protein design** (GPU) | `rfdiffusion` · `proteinmpnn` · `ligandmpnn` · `solublempnn` · `protein-design-mcp` |
| **Chemistry / materials** (GPU) | `catalyst_sar_screening` · `sem-particle-analysis` |
| **Molecular simulation** | `molecular-dynamics` |
| **Reaction chemistry** | `reaction-atom-mapping` · `reaction-condition-recommendation` · `reaction-forward-prediction` · `reaction-yield-estimation` · `single-step-retrosynthesis` |
| **Research workflow** | `literature-review` · `pdf-explore` · `paper-narrative` · `figure-composer` · `figure-style` · `indication-dossier` · `evidence-walkthrough` · `retrosynthesis_planning` · `mineral_spectra_analysis` · `xrd-phase-identification` · `trpl-decay-analysis` · `raman-phase-identification` · `admet_genetic` · `protein-mutation-enhancement` · `target_druggability_screening` |
| **ML methodology / benchmarks** | `plan-ml-experiment` · `audit-dataset` · `evaluate-model` · `bioprobench` · `text-features` |
| **Platform** | `remote-compute-modal` · `remote-compute-nvidia` · `remote-compute-ssh` · `skill-authoring` · `using-model-endpoint` · `volcengine-datapro` |

`example_stats` is the reference example Skill (pure-stdlib descriptive-statistics helpers).

`xrd-phase-identification` and `raman-phase-identification` name the crystalline
phase of a measured powder X-ray diffraction pattern or Raman spectrum from a
reference library that you supply; the Raman Skill also decides whether one,
two, or three phases are present. `trpl-decay-analysis` analyses time-resolved
photoluminescence (TCSPC) decays, and `sem-particle-analysis` counts and sizes
the particles in SEM images.

A session's Python kernel applies the `figure-style` defaults when
`matplotlib.pyplot` first loads, without the Skill being loaded. A setting from a
`matplotlibrc` or from your code takes precedence.

### Experimental judgment

**Prototype.** A default-off semantic judgment layer can send Skill text, paper
passages, or selected data rows to an external service (TypeSafe Jev,
`api.typesafe.ai`) once it is enabled in Settings and its disclosure is
acknowledged. When enabled, `search_skills` can append semantic
recommendations, `literature-review` gains passage screening and claim checks,
and the `text-features` Skill turns selected row text into feature columns.
When a capability is off, its helpers return `status: "disabled"` and send
nothing; `OPENAI4S_EXPERIMENTAL_JUDGMENT=0` turns the whole layer off.

## Writing a Skill

1. Create `skills/<name>/SKILL.md` with a short YAML frontmatter (`name`, `description`, optional `title`, `origin`, `category`, `requirements: [gpu]`) followed by a body of **runnable code examples**. `title` is the name Settings → Skills shows; without it the page derives one from the id, and the id stays the key.
2. Optionally add a `kernel.py` with importable helper functions. Skill directories are loaded as namespace packages, so an `__init__.py` is not executed; put sidecar initialization in `kernel.py`, whose exact bytes are hashed and captured.
3. For a bundled Skill, add the directory's bilingual `README.md` + `README_zh.md` pair (`scripts/check_directory_readmes.py` enforces it) and run `python scripts/render_skill_install_sections.py` to stamp its Install section; `tests/test_skills_installer_contract.py` fails until you do.
4. The loader discovers it on the next run and surfaces its one-line summary to the agent. Bundled skills (`origin: openai4s`) are read-only; skills you author or import are editable from the UI (**Settings → Skills**). A directory whose name starts with a dot is not a Skill: saves and deletes stage their copies under such names.

GPU/model Skills (`requirements: [gpu]`) describe how to request a compatible
remote provider through [`host.compute`](compute.md). Whether a recipe can run
is still conditional on the selected provider, its implementation status, and
the environment it exposes. Skills without that requirement normally run in
the selected persistent kernel environment.

### Commercial-use restrictions

A Skill whose model weights or data are licensed for non-commercial use only
declares it in frontmatter:

```yaml
commercial_use: restricted
commercial_use_note: The model weights are released for non-commercial research only.
```

`no` and `non-commercial` restrict in the same way. Loading such a Skill always
carries a `license_notice`. When Settings → Licensing records the intended use
as commercial, the Skill is not loaded, none of its files is read out, and a
kernel that starts while it is refused cannot import its sidecar, until someone
confirms there that they hold a licence allowing that use. A confirmation names
the Skill and the SHA-256 of its `SKILL.md`, so a changed document must be
confirmed again. No bundled Skill declares a restriction today. A background
kernel and a kernel started by the Jupyter bridge run no Skill bootstrap and
therefore have no licence gate, and a Cell can still read the Skill's files
from disk where its sandbox allows it; what is refused is the load and the
import.

### Network manifest

A Skill declares its network in frontmatter (`capabilities.network.mode`:
`none`, `host_only` with a `domains` list, or `raw_required`). The declaration
is a requirement, never an authorization: it never widens the egress allowlist.
A `host_only` list limits only the Host requests made by the Skill's own helper
code (its `kernel.py`); native tools, the agent's own Cell code, and its
`host.bash` keep the session's ordinary network policy. Loading a `host_only`
Skill still needs a kernel whose sandbox blocks raw network, so the helpers
cannot bypass the Host. `raw_required` Skills are refused in this version. A
Skill whose load is refused for its network manifest still appears in
`search_skills`, without its recipe and import line, and the hit says why. See
[Security architecture](security.md) for the network layers.

## Loading guidance, reading references, importing sidecars

These three operations look alike in a step card and are mechanically
unrelated:

| | What it does | How | Where it lands |
|---|---|---|---|
| **SKILL.md loaded** | Pulls the whole recipe into the model's context | `load_skill` (native) / `host.load_skill(...)` | Model context |
| **Reference read** | Returns the bytes of one file inside the Skill directory | `read_skill_file` (native) / `host.skills.read(name, path)` | Model context |
| **Sidecar imported** | Makes `kernel.py`'s functions callable | `import <name>.kernel` inside a Python cell | The kernel process, through the import gate |

`read_skill_file` uses the same Host method as `host.skills.read`, so the Skill
allowlist, capability state, and the loader's containment guard (which refuses
any path, symlinks included, that resolves outside the Skill directory) all
apply. A Skill the agent may not see is reported as absent: for a child agent
limited to some Skills, every Skill call that takes a name answers
`no such skill` for a Skill outside its list, the version tools below included.
Output is bounded at 50,000 characters with an explicit truncation marker, as
for `load_skill`. Only the sidecar import needs a running kernel, and only it is
invalidated by editing `kernel.py` mid-session.

## Writable Skill versions and rollback

Bundled `openai4s` Skills remain authoritative and read-only. Writable Skills
have two explicit distribution scopes:

- `personal` lives under `<data_dir>/user-skills` and is available to every
  project unless capability policy disables it;
- `project` lives in a project-identity-isolated overlay and is discovered only
  by a `SkillLoader` scoped to that project. A project Skill overrides a
  same-named personal Skill, but neither can shadow a bundled Skill.

`SkillVersionService` is the narrow stdlib API for installing, upgrading,
publishing, listing history, and rolling back these packages. Every operation
captures `SKILL.md`, the exact `kernel.py` bytes, and bounded resource files.
SQLite stores immutable SHA-256-addressed blobs, an immutable canonical
manifest, and append-only installation events. The active version is changed
with compare-and-swap semantics; the runtime directory is staged and verified
before replacement, and a failed pointer update restores the prior directory.
Newer versions are retained after rollback or deletion.

```python
from openai4s.skills_loader import SkillVersionService

versions = SkillVersionService()
installed = versions.install(
    "assay-qc",
    {
        "SKILL.md": "---\nname: assay-qc\norigin: personal\n---\nQC recipe\n",
        "kernel.py": "def accepted(x): return x >= 0.9\n",
    },
)
history = versions.history("assay-qc")
versions.rollback("assay-qc", installed["version_id"])
```

For project-local content, pass `scope="project", project_id="..."` to the
same methods and construct the runtime loader with the matching `project_id`.
Package ingestion rejects traversal paths, symlinks, oversized files/packages,
invalid UTF-8 documents, trusted-origin claims, and (for install/publish) a
`kernel.py` that fails the compile gate. Draft editors may retain a broken
sidecar as a versioned draft, but publishing still fails closed until it
compiles.

The same lifecycle is available through three named JSON control-tool classes:
`skill_status`, `skill_history`, and `rollback_skill_version`. Status/history
are read-only; rollback declares a runtime mutation, requires approval, is
audited by `HostDispatcher`, and can address only `personal` or the dispatcher's
current `project` scope. Python cells expose the matching
`host.skills.status(...)`, `host.skills.history(...)`, and
`host.skills.rollback(...)` methods.

Every model-authored `host.skills.edit(...)` asks for human approval by default,
including edits to `SKILL.md` (its instructions enter later prompts) and to
`kernel.py` (the compile gate proves only that the sidecar parses). In team mode
every Host-originated Skill mutation additionally requires an administrator;
project membership authorizes the authenticated human routes below, not a
member's model.

Settings → Skills uses narrow HTTP routes. Personal history/rollback lives at
`/api/v1/skills/<name>/versions` and `/api/v1/skills/<name>/rollback`;
project-local state uses `/api/v1/projects/<project_id>/skills/<name>/versions`
and `.../rollback`. Project IDs are path-scoped and checked against the Store;
bundled Skills never expose a rollback action.

## Importing Skills from GitHub

Settings → Skills → **Import from GitHub** takes `owner/repo[@ref][/path]`. The
daemon downloads the repository archive through the guarded download path
(network switch, egress allowlist, and an SSRF check on every redirect; at most
32 MiB) and reads it in memory before writing anything: an absolute path, a
`..` segment, a drive letter, or a NUL refuses the archive, a link member aborts
it, and the number of members and the file sizes are capped. Every directory
holding a `SKILL.md` is offered, and each picked Skill is installed as a
personal Skill through the version store with
`imported_from: github:owner/repo@<commit>/<dir>` in its frontmatter. A
`kernel.py` is compile-checked and never imported or run during import. A
bundled Skill's name or directory wins, so a colliding import is refused. The
routes are `POST /api/v1/skills/import/github/scan` and `.../install`, and in
team mode they are administrator-only.

## Installing the Skill library elsewhere (`npx`)

A Skill is a recipe, not an OpenAI4S API object, so the library is useful to
any agent that reads Markdown instructions. `tools/skills-installer/` is a
zero-dependency Node CLI published as `@pku-yuangroup/openai4s-skills` and
runnable directly from GitHub. The GitHub form follows the repository's default
branch; a published npm release can carry an older catalog.

```bash
npx github:PKU-YuanGroup/OpenAI4S list
npx github:PKU-YuanGroup/OpenAI4S install --all                  # the 57 curated Skills
npx github:PKU-YuanGroup/OpenAI4S install --collection bioskills # the 561 pinned recipes
npx github:PKU-YuanGroup/OpenAI4S install alphafold2 --target claude
npx github:PKU-YuanGroup/OpenAI4S uninstall --all
```

`--target claude` writes to `~/.claude/skills`, `--target claude-project` to
`./.claude/skills`, `--target openai4s` to `<data_dir>/user-skills` (honouring
`OPENAI4S_DATA_DIR`), and `--dir <path>` anywhere else. With no target the
command picks `claude` when `~/.claude` exists and `openai4s` otherwise, and it
prints the resolved absolute path before writing; `--dry-run` stops at that
plan. The installer records each file's SHA-256, refuses to overwrite a Skill
whose files no longer match, never removes a file it did not write, and rejects
archive members that would escape the target.

For an OpenAI4S user this is mostly redundant: a wheel built from the
repository ships all 618 Skills, and a bundled Skill takes precedence over a
same-named one in `<data_dir>/user-skills`.
