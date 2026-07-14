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

BUNDLED_SKILLS = (
    "admet_genetic",
    "alphafold2",
    "audit-dataset",
    "boltz",
    "borzoi",
    "catalyst_sar_screening",
    "chai1",
    "diffdock",
    "esmfold2",
    "evaluate-model",
    "evo2",
    "example_stats",
    "fair-esm2",
    "figure-composer",
    "figure-style",
    "indication-dossier",
    "ligandmpnn",
    "literature-review",
    "mineral_spectra_analysis",
    "openfold3",
    "paper-narrative",
    "pdf-explore",
    "plan-ml-experiment",
    "protein-mutation-enhancement",
    "proteinmpnn",
    "remote-compute-nvidia",
    "remote-compute-ssh",
    "retrosynthesis_planning",
    "scgpt",
    "scvi-tools",
    "solublempnn",
    "using-model-endpoint",
)

OUTSIDE_DOC_SOURCE_LINK = re.compile(
    r"\]\((?:\.\./)+(?:openai4s(?:_[^/)]+)?|skills|envs|scripts|tests)(?:[/)])"
)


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

    skill_doc = (DOCS / "skills.md").read_text(encoding="utf-8")
    match = re.search(r"## Bundled Skills \((\d+)\)", skill_doc)
    if match is None or int(match.group(1)) != len(BUNDLED_SKILLS):
        stated = match.group(1) if match else "missing"
        errors.append(
            f"Skill inventory count is {stated}; expected {len(BUNDLED_SKILLS)}"
        )
    for name in BUNDLED_SKILLS:
        if f"`{name}`" not in skill_doc:
            errors.append(f"bundled Skill missing from docs/skills.md: {name}")

    for readme in (ROOT / "README.md", ROOT / "README_zh.md"):
        text = readme.read_text(encoding="utf-8")
        if re.search(r"\b(?:24|28) bundled Skills\b", text, re.IGNORECASE):
            errors.append(f"stale bundled Skill count in {readme.name}")
        if re.search(r"(?:24|28) 个内置 Skill", text):
            errors.append(f"stale bundled Skill count in {readme.name}")

    if errors:
        for error in errors:
            print(f"docs check: {error}", file=sys.stderr)
        return 1

    print(
        f"docs check: {len(PUBLISHED_PAGES)} English pages, complete Chinese mirror, "
        f"{len(BUNDLED_SKILLS)} bundled Skills"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
