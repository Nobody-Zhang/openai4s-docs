#!/usr/bin/env python3
"""Validate the source-level contracts for the public bilingual docs site."""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"

# This is intentionally the same maintained surface as the VitePress sidebar.
PUBLISHED_PAGES = (
    "index.md",
    "architecture.md",
    "architecture/system-context.md",
    "architecture/action-routing.md",
    "architecture/kernels-and-host-rpc.md",
    "architecture/web-runtime.md",
    "architecture/projections-and-persistence.md",
    "architecture/artifacts-and-provenance.md",
    "architecture/checkpoints-and-recovery.md",
    "architecture/failure-boundaries.md",
    "contributing/codebase-map.md",
    "backend-extension-guide.md",
    "contributing/testing.md",
    "release-validation.md",
    "operations/index.md",
    "operations/deployment.md",
    "configuration.md",
    "operations/data-management.md",
    "security.md",
    "operations/security-hardening.md",
    "compute.md",
    "reference/terminology.md",
    "reference/implementation-status.md",
    "reference/documentation-policy.md",
    "webapp.md",
    "webapp-api.md",
    "skills.md",
    "jupyter.md",
)

SOURCE_ONLY_HISTORICAL_RECORDS = (
    "backend-refactor-architecture.md",
    "package-architecture.md",
)

EXCLUDED_INTERNAL_ROADMAPS = (
    "plan-corecoder-refactor.md",
    "refactor-plan.md",
)

# The curated Skills: every directory directly under the source tree's
# `skills/` that holds a `SKILL.md` (collections such as `bioskills/` hold
# their members one level lower and are counted separately below).
BUNDLED_SKILLS = (
    "admet_genetic",
    "alphafold2",
    "audit-dataset",
    "bioprobench",
    "boltz",
    "borzoi",
    "catalyst_sar_screening",
    "chai1",
    "did-analysis",
    "diffdock",
    "esmfold2",
    "evaluate-model",
    "evidence-walkthrough",
    "evo2",
    "example_stats",
    "fair-esm2",
    "figure-composer",
    "figure-style",
    "indication-dossier",
    "is-qualitative-analysis",
    "is-research-design",
    "is-survey-measurement",
    "ligandmpnn",
    "literature-review",
    "mineral_spectra_analysis",
    "molecular-dynamics",
    "openfold3",
    "panel-data-preprocessing",
    "paper-narrative",
    "pdf-explore",
    "plan-ml-experiment",
    "protein-design-mcp",
    "protein-mutation-enhancement",
    "proteinmpnn",
    "raman-phase-identification",
    "reaction-atom-mapping",
    "reaction-condition-recommendation",
    "reaction-forward-prediction",
    "reaction-yield-estimation",
    "remote-compute-modal",
    "remote-compute-nvidia",
    "remote-compute-ssh",
    "retrosynthesis_planning",
    "rfdiffusion",
    "scgpt",
    "scvi-tools",
    "sem-particle-analysis",
    "single-cell-rna-analysis",
    "single-step-retrosynthesis",
    "skill-authoring",
    "solublempnn",
    "target_druggability_screening",
    "text-features",
    "trpl-decay-analysis",
    "using-model-endpoint",
    "volcengine-datapro",
    "xrd-phase-identification",
)

# Members of the pinned GPTomics/bioSkills collection
# (`skills/bioskills/*/SKILL.md` in the source tree).
BIOSKILLS_COLLECTION_COUNT = 561
BUNDLED_SKILL_TOTAL = len(BUNDLED_SKILLS) + BIOSKILLS_COLLECTION_COUNT

# Bundled-Skill totals that earlier source trees had and the current one
# makes false. A page or README that states one of them is stale.
STALE_BUNDLED_SKILL_TOTALS = frozenset({24, 28, 32, 603, 604, 611, 612, 614})

OUTSIDE_DOC_SOURCE_LINK = re.compile(
    r"\]\((?:\.\./)+(?:openai4s(?:_[^/)]+)?|skills|envs|scripts|tests)(?:[/)])"
)


STALE_SKILL_COUNT_PATTERNS = (
    (r"\b(\d+)\s+bundled\s+Skills?\b", re.IGNORECASE),
    (r"Bundled Skills \((\d+)\)", 0),
    (r"(\d+)\s*个内置\s*Skill", 0),
    (r"内置 Skills（(\d+)）", 0),
)


def _skill_inventory_errors(
    relative: str, total_heading: str, curated_heading: str
) -> list[str]:
    """Check one locale's Skill page against the curated tuple and the total."""
    path = DOCS / relative
    if not path.is_file():
        return [f"missing Skill inventory page: docs/{relative}"]
    text = path.read_text(encoding="utf-8")
    errors: list[str] = []

    total = re.search(total_heading, text, re.MULTILINE)
    if total is None or int(total.group(1)) != BUNDLED_SKILL_TOTAL:
        stated = total.group(1) if total else "missing"
        errors.append(
            f"Skill inventory total in docs/{relative} is {stated}; expected "
            f"{BUNDLED_SKILL_TOTAL} ({len(BUNDLED_SKILLS)} curated + "
            f"{BIOSKILLS_COLLECTION_COUNT} bioSkills)"
        )
    if not re.search(rf"\b{BIOSKILLS_COLLECTION_COUNT}\b", text):
        errors.append(
            f"docs/{relative} does not state the {BIOSKILLS_COLLECTION_COUNT}-member "
            "bioSkills collection"
        )

    curated = re.search(curated_heading, text, re.MULTILINE)
    if curated is None or int(curated.group(1)) != len(BUNDLED_SKILLS):
        stated = curated.group(1) if curated else "missing"
        errors.append(
            f"curated Skill count in docs/{relative} is {stated}; expected "
            f"{len(BUNDLED_SKILLS)}"
        )
    else:
        # The curated section runs to the next heading. Its table must name
        # exactly the curated Skills (the reference `example_stats` is named in
        # prose below the table), so a renamed or removed Skill cannot linger.
        rest = text[curated.end() :]
        following = re.search(r"^#{1,3} ", rest, re.MULTILINE)
        section = rest[: following.start()] if following else rest
        rows = [line for line in section.splitlines() if line.startswith("|")][2:]
        listed = [name for row in rows for name in re.findall(r"`([^`]+)`", row)]
        expected = set(BUNDLED_SKILLS) - {"example_stats"}
        for name in sorted(set(listed) - expected):
            errors.append(f"docs/{relative} lists an unknown curated Skill: {name}")
        for name in sorted(expected - set(listed)):
            errors.append(f"curated Skill missing from docs/{relative} table: {name}")
        if len(listed) != len(set(listed)):
            errors.append(f"docs/{relative} lists a curated Skill twice")
        if "`example_stats`" not in section:
            errors.append(f"docs/{relative} does not name `example_stats`")

    for name in BUNDLED_SKILLS:
        if f"`{name}`" not in text:
            errors.append(f"bundled Skill missing from docs/{relative}: {name}")
    return errors


def _frontmatter(text: str) -> bool:
    return text.startswith("---\n") and "\n---\n" in text[4:]


def _structure(text: str) -> tuple[list[str], list[str], int]:
    headings = re.findall(r"^(#{1,6})\s+", text, flags=re.MULTILINE)
    fences = re.findall(r"^```([^\n]*)$", text, flags=re.MULTILINE)
    table_rows = sum(
        1 for line in text.splitlines() if line.startswith("|") and line.endswith("|")
    )
    return headings, fences, table_rows


def main() -> int:
    errors: list[str] = []

    for relative in PUBLISHED_PAGES:
        english = DOCS / relative
        chinese = DOCS / "zh" / relative
        language_texts: dict[str, str] = {}
        for label, path in (("English", english), ("Chinese", chinese)):
            if not path.is_file():
                errors.append(f"missing {label} page: {path.relative_to(ROOT)}")
                continue
            text = path.read_text(encoding="utf-8")
            language_texts[label] = text
            if not _frontmatter(text):
                errors.append(f"missing frontmatter: {path.relative_to(ROOT)}")
            else:
                metadata = text.split("\n---\n", 1)[0]
                for key in (
                    "status:",
                    "audience:",
                    "verified_commit:",
                    "last_verified:",
                    "owner:",
                ):
                    if not re.search(rf"^{re.escape(key)}", metadata, re.MULTILINE):
                        errors.append(
                            f"missing {key[:-1]} metadata: {path.relative_to(ROOT)}"
                        )
            if OUTSIDE_DOC_SOURCE_LINK.search(text):
                errors.append(
                    "deployed page uses a relative link outside docs/: "
                    f"{path.relative_to(ROOT)}"
                )
        if len(language_texts) == 2:
            en_structure = _structure(language_texts["English"])
            zh_structure = _structure(language_texts["Chinese"])
            if en_structure != zh_structure:
                errors.append(
                    "English/Chinese structural parity mismatch: "
                    f"{relative} (headings/fences/table rows "
                    f"{tuple(map(len, en_structure[:2])) + (en_structure[2],)} vs "
                    f"{tuple(map(len, zh_structure[:2])) + (zh_structure[2],)})"
                )

    for relative in SOURCE_ONLY_HISTORICAL_RECORDS:
        if (DOCS / relative).exists():
            errors.append(
                f"source-only historical record must not be a canonical page: {relative}"
            )

    for relative in EXCLUDED_INTERNAL_ROADMAPS:
        if (DOCS / relative).exists():
            errors.append(f"internal roadmap must not exist in public repo: {relative}")

    public_sources = [ROOT / "README.md", ROOT / "README_zh.md"]
    public_sources.extend(DOCS.rglob("*.md"))
    public_text = "\n".join(path.read_text(encoding="utf-8") for path in public_sources)
    # Deployment aliases and developer-machine paths must never enter public docs.
    for secret_shape in ("ssh bandwagon", "/Users/gongbozhang/"):
        if secret_shape.casefold() in public_text.casefold():
            errors.append(f"private deployment identifier found: {secret_shape!r}")

    for relative, total_heading, curated_heading in (
        (
            "skills.md",
            r"^## Bundled Skills \((\d+)\)$",
            r"^### Curated OpenAI4S Skills \((\d+)\)$",
        ),
        (
            "zh/skills.md",
            r"^## 内置 Skills（(\d+)）$",
            r"^### 精选 OpenAI4S Skills（(\d+)）$",
        ),
    ):
        errors.extend(_skill_inventory_errors(relative, total_heading, curated_heading))

    stale_sources = [ROOT / "README.md", ROOT / "README_zh.md"]
    for relative in PUBLISHED_PAGES:
        stale_sources.extend((DOCS / relative, DOCS / "zh" / relative))
    for source in stale_sources:
        if not source.is_file():
            continue
        text = source.read_text(encoding="utf-8")
        for pattern, flags in STALE_SKILL_COUNT_PATTERNS:
            for found in re.finditer(pattern, text, flags):
                if int(found.group(1)) in STALE_BUNDLED_SKILL_TOTALS:
                    errors.append(
                        f"stale bundled Skill count {found.group(1)} in "
                        f"{source.relative_to(ROOT)}; the current tree has "
                        f"{BUNDLED_SKILL_TOTAL}"
                    )

    if errors:
        for error in errors:
            print(f"docs check: {error}", file=sys.stderr)
        return 1

    print(
        f"docs check: {len(PUBLISHED_PAGES)} English pages, complete Chinese mirror, "
        f"{BUNDLED_SKILL_TOTAL} bundled Skills ({len(BUNDLED_SKILLS)} curated + "
        f"{BIOSKILLS_COLLECTION_COUNT} bioSkills)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
