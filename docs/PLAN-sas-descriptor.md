# RPS SAS descriptor — lane S6

## Phase 0: scope and contract

RPS owns the root `sas.app.json` application descriptor (`sas.app.v1`). SAS
Structural Assembler binds the RPS code and environment, probes capabilities,
and dispatches declared operations from this file. SAS remains authoritative
for the schema: vendor its schema and provenance unchanged in
`tests/fixtures/sas/`, from SAS `assembler/integration` commit `604e419`
(merge of `assembler/s1-core` `6802283`). The supplied provenance records
schema SHA-256 `a90b11b14b4162ccc80ed60ae5a230d525366dd3863982e4feebe355edb18150`.

Only the assigned descriptor, fixture files, this plan, one architecture
paragraph, and the new CLI module and tests may change. No dependencies,
migrations, network access, commits, or changes to the principal checkout.

## Phase 1: inspect and implement

Read the supplied SAS model/schema and existing RPS import, receipt, package,
project, and database APIs. Add a headless module under `src/` with exactly
`capabilities`, read-only `preview`, and `import`. Reuse existing services;
require explicit data root, project name, result-set name, source, and receipt
store for import. Preserve service partial-import reporting. Declare supported
formats and operations from implementation evidence, and keep argv as lists.
Document native project identification and any deliberately unavailable launch
or agent integration honestly.

## Phase 2: verify and review

Add a standard-library schema checker in the descriptor test, including
negative cases, placeholder validation, and execution of the capabilities argv.
Test CLI service integration, read-only preview, explicit destination validation,
receipt staging, and partial imports using disposable data. Run relevant
existing service tests, then Black and Flake8 on all new Python files. Review
all owned changes and keep the architecture paragraph consistent.

The coordinator verifies loading through SAS's own model in WSL and performs
git checks if Windows ownership prevents them. Completion is ready for review,
not acceptance.

## Implementation decisions (coordinator approved)

The existing database modules hard-code the checkout's `data/` root and create
directories at import time (`database/base.py`, `database/catalog_base.py`).
There is no supported data-root configuration entry point. The import options
accept a project display-name override, not a project slug or result-set name;
metadata import creates every result set named by the workbook. The service
returns only the project context, while the staged receipt carries row counts
and partial/complete outcome.

The coordinator authorized the same CLI-local storage rebinding used by
`tests/conftest.py` and the supplied Scenario H adapter `sg_rps.py`. The adapter
sets `database.base.PROJECTS_DIR`, `database.catalog_base._catalog_engine`, and
`CatalogSessionLocal` before database use, restores them afterward, and disposes
its engines. This is a dedicated-process, single-writer CLI, not a concurrent GUI
API. A marked shortcut in the code must be replaced by an explicit data-root API
after the owner's database work lands. No existing service modules are edited.
(Done 2026-12-12: the CLI and tests use `database.storage.use_data_root`; see
docs/PLAN-portable-data.md P3.)

The root must be empty/new or contain the `.rps-cli-import.json` marker for that
resolved path. The repository's default `data/` is always refused. Import-time
creation of empty `data/` and `data/projects/` directories remains in existing
modules: those directories are not explicitly ignored, but Git does not track
empty directories, and `.gitignore` covers their database files. Preview and
capability discovery avoid database imports entirely.

The import operation keeps `effect: native-write` and uses `gate: none`, as
requested in coordinator review. The CLI has no default data root and refuses
both the repository's default `data/` and any non-empty root without its own
valid marker. These rules protect the owner's existing RPS data; an owner gate
would only block disposable compositions. The CLI regression tests retain both
default-root refusal and refusal of unmarked non-empty roots.

`--project` is the service's project name; the receipt reports its derived slug.
`--result-set` must match the workbook's sole result set, without renaming or
filtering. The input is an XLSX workbook containing `IMPORT_DATA` (legacy or
`rps.result-package.v0`); bare package JSON is not accepted. The adapter freezes
workbook bytes in a temporary file so selection checks and the service see the
same source. The existing preview, package validation, import, and receipt
services remain responsible for their behavior. Preview is the existing
metadata/validation summary; it does not predict skipped rows.

Run `python -m cli_sas` with this checkout's `src` on `PYTHONPATH`. Exactly three
commands are available: `capabilities`, `preview SOURCE`, and `import SOURCE
--data-root DIR --project NAME --result-set NAME --store DIR`. Import never
falls back to `SIP_PROJECT_STORE`. It reads the canonical matching staged receipt
and prints its outcome and payload; complete exits 0, partial exits 3, and
refused/errors exit 1 (argument errors exit 2). Validation refusals use the
service's receipt path; CLI selection/storage errors have no receipt and report
an error on stderr. Service failures can leave committed native rows and are
never reported as success. Missing or ambiguous receipts fail explicitly;
identical refusal retries can reuse the existing staged receipt.

The descriptor's `project` is null because native identity is in RPS's SQLite
catalog, not a JSON file/field supported by SAS's probe. `launch` is null because
RPS has no declared desktop readiness/stop commands. Skills, roles, and MCP are
null because this checkout has no RPS-specific integration to declare. The
loaded-build package is `cli_sas`, imported from this bound checkout. Pipenv's
environment root is supplied by SAS binding, with `Scripts/python.exe` relative
to it; its directory name does not determine the Python version (3.11.3 here).

`git status --short` failed because Git reports dubious worktree ownership.
No trust configuration was changed and no alternate Git invocation was tried;
the coordinator must perform Git checks and SAS-model loading in WSL. Local
verification covers schema rejection, actual capability execution and package
origin, real workbook import and receipt outcomes, storage isolation, CLI
failures, and the existing package/receipt service and integration suites.
