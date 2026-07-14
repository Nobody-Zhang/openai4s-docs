# OpenAI4S documentation

This repository owns the public architecture, contributor, and operations
documentation published at [openai4s.org/docs/](https://openai4s.org/docs/).
The runtime source remains in
[`PKU-YuanGroup/OpenAI4S`](https://github.com/PKU-YuanGroup/OpenAI4S).

[简体中文](README_zh.md)

## Documentation model

- English under `docs/` is canonical.
- Every published page has a complete Simplified Chinese mirror under
  `docs/zh/`.
- Architecture claims carry the OpenAI4S source commit and verification date
  against which they were checked.
- Internal roadmaps, machine-specific access details, credentials, and private
  operational data do not belong in this public repository.

The site distinguishes **Contract**, **Implemented**, **Best-effort**,
**Partial**, **Prototype**, **Planned**, and **Historical** behavior instead of
inferring product completeness from the presence of a class or route.

## Work locally

```bash
npm ci
npm run docs:check
npm run docs:dev
```

Build the production artifact with:

```bash
npm run docs:build
```

VitePress writes the static site to `docs/.vitepress/dist/`. The configured
base path is `/docs/`.

## Repository layout

| Path | Purpose |
|---|---|
| `docs/` | English canonical pages and public compatibility pages |
| `docs/zh/` | Complete Simplified Chinese mirror |
| `docs/.vitepress/` | Navigation, localization, Mermaid rendering, and theme |
| `scripts/check_docs.py` | Bilingual parity, metadata, inventory, and public-content checks |
| `.github/workflows/docs.yml` | Reproducible checks and production build on GitHub |

See the [documentation policy](docs/reference/documentation-policy.md) before
changing claims or adding a page.
