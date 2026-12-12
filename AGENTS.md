# Repository Guidelines

RPS (Results Processing System) is a PyQt6 desktop application that imports ETABS/SAP2000
Excel result exports into per-project SQLite databases and shows, compares, reports and
exports them. The version is `version` in `pyproject.toml`.

## Project documents
- [PRODUCT.md](PRODUCT.md) — what RPS is, who it serves, scope, requirements and known limitations.
- [ARCHITECTURE.md](ARCHITECTURE.md) — components, data model, data flow, code map and extension recipes (§11).
- [DESIGN.md](DESIGN.md) — visual and interaction design.

Other docs are indexed in [docs/README.md](docs/README.md) (deployment, testing guide, result package contract, plans).

## Project Structure & Module Organization
- Entry point: `src/main.py`.
- `src/gui/` contains UI code: dialogs under `gui/dialogs/`, tree browser under `gui/tree_browser/`, and project detail composition under `gui/project_detail/`.
- `src/services/` contains service-layer logic (including `services/result_service/`, with the display-time transformers, and `services/export/`).
- `src/processing/` contains import and parsing.
- `src/database/` contains SQLAlchemy models (`database/models/`), repositories, and session utilities.
- `src/config/` holds runtime settings and result type configuration; `src/utils/` holds shared helpers.
- `alembic/` and `alembic.ini` track schema history against the dev template `alembic/migration_schema.db`; runtime DBs are created from the models via `create_all`, so migrations are only needed when changing models.
- `tests/` mirrors core modules with pytest suites and shared fixtures in `tests/conftest.py`.
- Project data (catalog.db and `projects/<slug>/<slug>.db`) lives outside the checkout in the data root `RPS_DATA_DIR`, set in `.env` for a source checkout; settings and logs live in `%LOCALAPPDATA%\RPS` ([ARCHITECTURE.md, Data and state roots](ARCHITECTURE.md#data-and-state-roots)). `resources/` stores bundled assets. Private real-project workbooks for tests live outside the checkout under `RPS_LOCAL_DATA/test_input` (default root `C:\SoftDev\RPS-reference`); committed trimmed fixtures live in `tests/resources/` ([tests/resources/README.md](tests/resources/README.md)).
- The checkout holds only what git holds. Historical records (finished plans, review evidence, old notes) go to `..\RPS-evidence`, reused inputs to `..\RPS-reference`, and this machine's scratch (smoke builds, tool output) to `..\RPS-work`, never into the repo ([ARCHITECTURE.md, Code, data and machine layout](ARCHITECTURE.md#code-data-and-machine-layout)).
- File-level map: [ARCHITECTURE.md, Code Map](ARCHITECTURE.md#code-map).

## Build, Test, and Development Commands
- `pipenv sync --dev` — install application and development dependencies exactly as locked in `Pipfile.lock` (CI and `build.bat` do the same); use `pipenv install <package>` only to add or change a dependency, which re-locks.
- `pipenv run alembic upgrade head` — sync the dev migration template (`alembic/migration_schema.db`) after model changes (then `pipenv run alembic check`).
- `pipenv run python src/main.py` — launch the desktop client.
- `pipenv run pytest` — execute all automated tests (CI sets `QT_QPA_PLATFORM=offscreen`).
- `pipenv run black src tests` and `pipenv run flake8` — format and lint before pushing.
- `pipenv run python scripts/layering_audit.py --strict --disallow gui:database` and `pipenv run python scripts/check_repo_hygiene.py` — the other CI gates (`.github/workflows/ci.yml`).
- `build.bat` — folder build in `dist\RPS` plus a zip, with a frozen smoke test; see `docs/DEPLOYMENT.md`.

## Coding Style & Naming Conventions
- Target Python 3.11+, four-space indentation, Black formatting, and Flake8 cleanliness; keep imports grouped (stdlib / third-party / local).
- Use `snake_case` for modules/functions, `PascalCase` for classes, and suffix Qt components with `_widget.py` or `_window.py` (e.g., `results_table_widget.py`).
- Add type hints for new APIs; prefer dataclasses or TypedDicts when moving structured data across layers.
- Keep the layering: GUI → services → repositories → database; no module under `src/gui` imports `database` (ARCHITECTURE.md §1).
- Centralize reusable UI styling in `gui/styles.py` and `gui/design_tokens.py` rather than scattering constants.
- When updating UI, align with `DESIGN.md` and reuse helpers in `gui/ui_helpers.py`.

## Testing Guidelines
- Name test modules `test_<feature>.py` and keep them aligned with the feature under test (see `tests/processing/test_cache_builder_config.py` mirroring `processing/cache_builder_config.py`).
- Reuse fixtures from `tests/conftest.py` for temporary SQLite databases; place new shared fixtures there.
- For parsers or plotting logic, add small trimmed or synthetic regression samples under `tests/resources/` (never full project workbooks) and assert dataframe shape and key metrics.
- Aim for coverage parity with touched modules and include at least one failure-mode test for new ETABS data transforms.

## Doc-First Checklist
- For architecture or data model changes, update `ARCHITECTURE.md` alongside code.
- For UI/UX changes, ensure `DESIGN.md` stays aligned with `gui/styles.py` and `gui/design_tokens.py`.
- For new features, add or update requirements in `PRODUCT.md` (scope, goals, success metrics).

## Commit & Pull Request Guidelines
- Keep commits short and imperative, mirroring history such as “Data model and style updated”; add scoped prefixes (`gui:`, `db:`) when it clarifies impact.
- Squash WIP commits before PRs; in the PR body note motivation, major changes, migrations, and test evidence.
- Link related PRODUCT.md requirements or issues, and attach before/after screenshots or GIFs for UI work.
- Call out data migration risks explicitly and capture follow-up tasks with TODOs or tracking issues.
