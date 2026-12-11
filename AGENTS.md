# Repository Guidelines

## Project Structure & Module Organization
- Entry point: `src/main.py`.
- `src/gui/` contains UI code: dialogs under `gui/dialogs/`, tree browser under `gui/tree_browser/`, and project detail composition under `gui/project_detail/`.
- `src/services/` contains service-layer logic (including `services/result_service/` and `services/export/`).
- `src/processing/` contains import/parsing and result transformers.
- `src/database/` contains SQLAlchemy models (`database/models/`), repositories, and session utilities.
- `src/config/` holds runtime settings and result type configuration; `src/utils/` holds shared helpers.
- `alembic/` and `alembic.ini` track schema history against the dev template `data/migration_schema.db`; runtime DBs are created from the models via `create_all`, so migrations are only needed when changing models.
- `tests/` mirrors core modules with pytest suites and shared fixtures in `tests/conftest.py`.
- `data/` holds local databases (catalog.db, per-project DBs under `data/projects/`, the migration template) and logs; `resources/` stores bundled assets, and `test_input/` contains reference Excel folders for tests.
- Product docs live at the repo root: `ARCHITECTURE.md`, `DESIGN.md`, and `PRD.md`.

## Build, Test, and Development Commands
- `pipenv sync --dev` — install application and development dependencies exactly as locked in `Pipfile.lock` (CI and `build.bat` do the same); use `pipenv install <package>` only to add or change a dependency, which re-locks.
- `pipenv run alembic upgrade head` — sync the dev migration template (`data/migration_schema.db`) after model changes.
- `pipenv run python src/main.py` — launch the desktop client.
- `pipenv run pytest` — execute all automated tests.
- `pipenv run black src tests` and `pipenv run flake8` — format and lint before pushing.

## Coding Style & Naming Conventions
- Target Python 3.11+, four-space indentation, Black formatting, and Flake8 cleanliness; keep imports grouped (stdlib / third-party / local).
- Use `snake_case` for modules/functions, `PascalCase` for classes, and suffix Qt components with `_widget.py` or `_window.py` (e.g., `results_table_widget.py`).
- Add type hints for new APIs; prefer dataclasses or TypedDicts when moving structured data across layers.
- Centralize reusable UI styling in `gui/styles.py` and `gui/design_tokens.py` rather than scattering constants.
- When updating UI, align with `DESIGN.md` and reuse helpers in `gui/ui_helpers.py`.

## Testing Guidelines
- Name test modules `test_<feature>.py` and keep them aligned with the feature under test (see `tests/processing/test_cache_builder_config.py` mirroring `processing/cache_builder_config.py`).
- Reuse fixtures from `tests/conftest.py` for temporary SQLite databases; place new shared fixtures there.
- For parsers or plotting logic, add regression samples under `test_input/` or `resources/` and assert dataframe shape and key metrics.
- Aim for coverage parity with touched modules and include at least one failure-mode test for new ETABS data transforms.

## Doc-First Checklist
- For architecture or data model changes, update `ARCHITECTURE.md` alongside code.
- For UI/UX changes, ensure `DESIGN.md` stays aligned with `gui/styles.py` and `gui/design_tokens.py`.
- For new features, add or update requirements in `PRD.md` (scope, goals, success metrics).

## Commit & Pull Request Guidelines
- Keep commits short and imperative, mirroring history such as “Data model and style updated”; add scoped prefixes (`gui:`, `db:`) when it clarifies impact.
- Squash WIP commits before PRs; in the PR body note motivation, major changes, migrations, and test evidence.
- Link related PRD tasks or issues, and attach before/after screenshots or GIFs for UI work.
- Call out data migration risks explicitly and capture follow-up tasks with TODOs or tracking issues.
