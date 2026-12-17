# Evergreen Theme

Start with [product principles](docs/PRODUCT.md), [architecture](docs/architecture.md), and [local setup and checks](README.md). Use **Evergreen Theme** in product copy and follow the [contributor and release guide](CONTRIBUTING.md).

- The project manager owns milestones, scope and integration. The standing engineering lead maintains the architecture and reviews implementation. The standing product manager maintains the roadmap and reviews user flow, documentation and generated palette quality. Use bounded research and independent review for changes that need them.
- Track open work and concise reproduction evidence in GitHub Issues. Keep durable product principles in `docs/PRODUCT.md` and implemented technical decisions in `docs/architecture.md`. Update guides under `docs/site` for user-visible changes. Keep private deployment configuration, screenshots, and logs outside the repository and issues.
- Keep the app small. Reuse Flask, Jinja, Pillow and ColorAide. Keep artwork and exporter templates trusted and registered in code. Audit new asset rights in `ASSET_CREDITS.md`.
- Keep photo sampling and generation deterministic. Test isolated photos, multi-photo evaluation, light and dark variants, color edits, and target-specific contrast when changing the algorithm or export templates.
- Photos remain private unless explicitly shared as wallpapers with credits. Preserve author hostname isolation, stable slugs, and the backup contract. Use a temporary working data directory for tests.
- Run pytest, the strict MkDocs build, and `git diff --check` before committing. Smoke-test affected web flows and record what actually ran. Use focused Conventional Commits.
- Review [Nord baseline and future audit](docs/nord-reference.md) when refreshing inspiration or export targets. Record source provenance. Coordinate any public repo, Pages release, or scope change with the project owner.
- Changes that write settings on a user’s device require explicit scope, a preview of affected settings, opt-in apply, and a restore path.
