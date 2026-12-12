# Portable project data, separate from the code

Planned 2026-12-12 by `/partner-plan` (Claude + Codex) against RPS `7dc2aa4`, with OPS
`54ccfcc` as the reference (OPS ADR-0050 project data folder, ADR-0051 portable projects
and code provenance). Implemented on `feat/portable-data` (P1–P8); each stage records its
evidence below it. Decisions: [ADR-0001](adr/0001-portable-project-data.md).

**Goal.** The code travels through GitHub. Project data travels separately to other
Windows machines (SSH / rsync). A result can be traced to the code and locked
dependencies that produced it.

**Owner decisions, 2026-12-12**
- Frozen build default data root, when `RPS_DATA_DIR` is unset: `Documents\RPS`.
- A copied project folder appears as "Not registered"; the user clicks Register
  (or Register all). No automatic registration.
- Destination machines run Windows. Linux gets a headless check under WSL in hardening,
  no Linux CI job.
- SAS project launches keep settings and logs in the data root for now (no SAS change).

**Approved by the owner, 2026-12-12 (later the same day):** the provenance table (P6);
`.xls` files are refused, no `xlrd` (P5); import replay options deferred (P6); untracking
the workbooks (P2); copying the existing data to the new root and archiving `rps.db*` (P7;
the original `data/` stays until the owner confirms its removal).
**Still needing owner approval:** removing the original `data/` after P7; any push or
history rewrite (P8).

Each item is labelled **[parity]** (needed to match OPS), **[beyond]** (more than OPS
records) or **[defect]** (an existing bug found while planning).

## 1. Selected approach and rationale

**Storage layout**

| Location | Holds | Travels |
|---|---|---|
| Git checkout | code, models, Alembic history and dev template, `Pipfile.lock`, approved test fixtures | GitHub |
| `<data root>/projects/<slug>/<slug>.db` | one complete project: results, caches, comparisons, provenance | the folder, copied on its own |
| `<data root>/catalog.db` | local index of registered projects and catalog-only metadata | stays; rebuilt on the receiver by registration |
| `<data root>/.rps-editor.lock` | editor lease for that root | never (excluded from transfers) |
| per-user state folder (`%LOCALAPPDATA%\RPS`) | standalone settings and logs | never |
| `$RPS_LOCAL_DATA/test_input/...` | private, fingerprinted regression workbooks | separately, by the owner |

- **The project folder is the transfer unit [parity].** The catalog is not dropped: SAS
  identity reads the catalog row (`src/rps_sas_project.py:63-78`) and the catalog holds
  metadata the project DB lacks (`src/database/catalog_models.py:14-21`). A copied folder is
  registered on the receiving machine.
- **Data root [parity]:** `RPS_DATA_DIR`; else SAS/CLI bindings (unchanged, they win);
  else in the frozen build `Documents\RPS`; else, in a source checkout, standalone storage
  initialisation refuses and names the variable. Developers set it once in a gitignored
  `.env`, which `pipenv run` loads (verified with pipenv 2026.0.3; a `.env` value overrides
  the shell). The recommended developer root is `C:\SoftDev\RPS-projects`, a tree separate
  from `OPS-projects` because RPS deletes its project folders recursively
  (`src/services/project_service.py:308-324`).
- **State split [parity]:** standalone settings and logs move to the per-user state
  folder. The lease stays in the data root, which it guards. SAS project launches keep
  binding the data root as state (owner decision).
- **Read-only discovery, explicit registration [parity].** The launcher inspects
  `projects/*/` read-only and lists unregistered valid folders as "Not registered"
  entries with Register and Register all; invalid or conflicting folders appear with
  their reason and no actions.
- **Code provenance [parity + beyond].** An additive, append-only event table in each
  project DB records, at each committed import unit: RPS version, git commit, dirty flag
  [parity], lock fingerprint, Python version, environment check, scope, source file names
  and SHA-256, outcome [beyond]. Frozen builds carry identity baked at build time.
- **Private workbooks leave the checkout**, with CI keeping behaviour coverage through
  small fixtures.

## 2. Stages and dependencies

Test depth per stage follows the global rule; the stage label says which applies.

**P0 Decisions and ADR** (design). Record the decisions above and the approval gates in an
RPS ADR adapted from OPS ADR-0050/0051 (`docs/adr/0001-portable-project-data.md`; RPS has
no ADR folder yet). Implementation runs on a branch off `main`.

**P1 Pushover curve re-import fix [defect]** (regression tests). Independent; do first.
- Today the importer commits metadata before parsing (`pushover_curve_importer.py:118`),
  the transformer commits deletion and insertion separately
  (`pushover_transformer.py:63,70`), and the worker commits again
  (`gui/dialogs/import_/pushover_import_workers.py:43-64`). Deletion uses bulk
  `query(...).delete()`, which skips the ORM cascade to curve points
  (`models/pushover.py:33-35`), and SQLite foreign keys are not enforced (no
  `foreign_keys` pragma in `src`).
- Codex reproduced, with the real importer and in-memory SQLite: an empty import leaves a
  result set; re-importing a point keeps the old value beside the new one; a failed
  transformation leaves the original case deleted.
- Fix: the importer owns one transaction (ARCHITECTURE.md:113-115), intermediate commits
  become flushes, cases are deleted through the ORM cascade as
  `repositories/result_set.py:160-167` already does, the worker's commit goes.
  `tests/processing/test_pushover_curve_importer.py:71` asserts the early commit and changes.
- Owner note: existing projects may hold stale curve points; per the 2026-12-11 decision,
  re-import is the remedy.
- **Done 2026-12-12** (branch `fix/pushover-curve-reimport`): regression tests in
  `tests/processing/test_pushover_curve_importer.py` (`TestCurveImportTransaction`) failed
  on the old code for all three cases and pass now; full suite green.

**P2 Test isolation and private workbooks** (settled interfaces). Before P3, so
`RPS_DATA_DIR` never means the test-workbook folder.
1. Rename the test variable to `RPS_LOCAL_DATA` (`tests/conftest.py:326`); the default
   stays `C:\SoftDev\RPS_Data`, whose layout already matches.
2. Set disposable data and state roots in `tests/conftest.py` before any `src` import
   (today's fixture runs after `database.base` is imported, `tests/conftest.py:14-25,41-65`).
3. Copy the 13 tracked workbooks to `$RPS_LOCAL_DATA/test_input/...` with unchanged
   relative paths, verify hashes, extend the fingerprint map
   (`tests/conftest.py:327-331`) to all of them; absent → skip naming the variable,
   drifted → fail.
4. Split tests by purpose:

   | Runs on clean CI (fixtures in `tests/resources/`) | Local only (fingerprinted workbooks) |
   |---|---|
   | sheet enumeration, joint/floor displacement separation, foundation selection, pushover parse failures, result-set isolation | full-building counts, foundation populations, full-workbook numerical regressions |
   | export value checks on compact drift, brace and joint inputs | full-workbook export comparison (`tests/integration/test_export_e2e_golden.py:36-38,171-225`) |
   | synthetic folder-to-package round trip; vendored package contract checks | Typical DES regeneration and strict comparison (`test_result_package_round_trip.py:115-179`; its source is `711Vic_DES180_all.xlsx`, `tests/resources/result_package/typical-des-v0.source:1-3`) |

   Prefer synthetic fixtures; the existing synthetic pushover sample needs checking first
   (`docs/REFACTOR_PLAN.md:640-646`). Update `test_result_package_round_trip.py:169`
   (repository-relative path), `scripts/check_excel_sheets.py`,
   `tests/resources/build_joint_results_fixture.py`.
5. With owner approval: `git rm --cached` the 13 workbooks; `scripts/check_repo_hygiene.py`
   drops `test_input` and also checks tracked paths (runtime DBs, backups, settings,
   journals, workbooks outside `tests/resources`). The ignored `test_input/Piles Reactions.xlsx`
   moves with them. Update AGENTS.md, CONTRIBUTING.md, `tests/resources/README.md`.
- **Done 2026-12-12** (branch `feat/portable-data`): the 13 workbooks and the ignored Piles
  Reactions file copied to `C:\SoftDev\RPS_Data\test_input` (hashes verified), untracked
  and removed from the checkout; `data/settings.json` untracked; `.gitignore` ignores
  `/data/`, `/test_input/` and `.env`. Trimmed fixtures from
  `tests/resources/build_trimmed_fixtures.py`: `pushover/push_trimmed.xlsx`,
  `nltha/global_trimmed.xlsx`, `nltha/joint_displacements_trimmed.xlsx`,
  `nltha/braces_trimmed.xlsx`. The hygiene check also rejects tracked data files outside
  `tests/resources/`. Evidence: with `RPS_LOCAL_DATA` 1,799 passed, 0 skipped; without it
  the workbook tests give 115 passed and 12 skipped, each naming the variable.

**P3 Runtime roots** (settled storage contract). Depends on P2.
- `config/runtime_paths.py` becomes the single resolver with an explicit bind at each
  entry point (standalone `main`, CLI, SAS, Alembic, tests). Module-level consumers
  (`database/base.py:16-17`, `catalog_base.py:6-15` which builds the engine at import,
  `gui/settings_manager.py:22`, `utils/logging_utils.py:14`) construct paths and engines on
  first use. Lazy `paths()` alone is not enough: importing `database.session`,
  `utils.logging_utils` and `services.exchange_receipt` resolves the root at import
  (Codex's isolated probe).
- Refuse empty, relative or unusable configured roots without substituting another.
- `--verify-icons`, Alembic and CLI preview stay storage-free; `main.py:15` imports logging
  before the icon check and moves behind the bind.
- Startup takes the editor lease before `init_catalog_db` (today the reverse,
  `main.py:49-69`).
- Replace `cli_sas`'s module-global rebinding with a scoped storage facility that owns its
  catalog engine and project-engine cleanup (the TODO at `src/cli_sas.py:87` asks for
  this); `tests/test_cli_sas.py:235-254` stays green.
- Decouple `alembic/env.py:15-24` from runtime paths; the dev template moves to
  `alembic/migration_schema.db` (ignored).
- `.gitignore`: add `.env` (today only `.env/`, `.gitignore:11`) and `data/`; untrack
  `data/settings.json` (tracked and not ignored today).
- Diagnostics reads the resolved log path (`gui/dialogs/settings/diagnostics_dialog.py:21-34`).
- **Done 2026-12-12** (branch `feat/portable-data`):
  - Resolution. `runtime_paths.paths()` resolves on first use. A frozen build checks
    whether OneDrive syncs Documents using the `OneDrive*` environment variables.
  - Storage. The catalog engine and `projects_dir()` are built for the bound root.
    `database/storage.use_data_root` replaces the CLI and test monkeypatching.
  - Tests. `tests/conftest.py` binds a temporary data and state root in
    `pytest_configure`. The Alembic template is `alembic/migration_schema.db`; the old
    `data/migration_schema.db` is left in place for P7.
  - A corrected test. `test_get_log_file_path_matches_setup` had asserted the bug this
    stage removes, that Diagnostics showed the default path.
  - Evidence. `tests/config/test_runtime_paths.py` covers unset, empty, blank, relative
    and file roots, the Documents and OneDrive rule, the bind order, and two child
    processes: no root opens nothing, and a configured root writes only the catalog,
    `settings.json` and the log in their folders. The full suite gives 1,810 passed.
    Afterwards nothing new was in `data/` or `%LOCALAPPDATA%\RPS`. `alembic upgrade
    head` and `alembic check` show no new operations.

**P4 Discovery and registration** (new workflow). Depends on P3.
- Three separate operations: create (new folder only), open (existing, writable) and
  inspect (read-only, no DDL). Today `get_project_summary` runs `init_project_db`
  (`project_service.py:187`) and engine creation runs an `ALTER TABLE` on every open
  (`database/base.py:63-70`), even under SAS read-only binds; schema touch-ups move to
  writable open only.
- Inspection accepts only direct child folders with a canonical slug and matching
  `<slug>.db`, resolved inside `projects/` (no links or junctions redirecting it), no
  `-journal`/`-wal` companion, `PRAGMA quick_check` ok, exactly one `projects` row; extra
  historical tables and columns are fine (three of the eight live DBs have
  `time_history_data` and `elements.story_id`).
- Outcomes: valid with unused slug and name → Register offered; already registered with the
  same identity → nothing; slug or name collision → refused with the reason; two incoming
  candidates colliding → neither; registered but missing or corrupt → kept, shown with a
  catalog-only "Remove registration".
- Registration revalidates, inserts one catalog row (name, description and `created_at`
  from the project DB), and is idempotent. Never `init_project_db`,
  `_migrate_old_database_if_needed` or `ensure_project_context` during discovery.
- Create refuses a slug whose folder already exists on disk (the slug allocator checks only
  catalog rows, `project_service.py:100-106`).
- UI: candidate and error entries are a distinct card type without Open/Delete (today error
  cards keep both, wired by name, `gui/project_grid_widget.py:288-306`). DESIGN.md gets the
  entry states. Business logic stays in services; the GUI calls `ProjectController`.
- `_migrate_old_database_if_needed` stays on its writable open path (other installs may
  hold `project.db`).
- **Done 2026-12-12** (branch `feat/portable-data`):
  - Inspection. `database/inspection.py` reads with SQLite `mode=ro`. Summaries read
    counts this way, and a legacy `project.db` is read where it is.
    `services/project_discovery.py` implements discover, register (idempotent; it re-checks
    the folder and survives a race), register all and remove registration.
  - Engines and create. `_touch_up_schema` is skipped under read-only binds. Create skips
    any slug whose folder already exists.
  - Grid. The grid has project, unreadable and candidate cards, and Register all (N). The
    card height went from 220 to 244 px, because the offscreen render showed the Open and
    Register buttons clipped.
  - Case-variant file names. A `Tower.db` is refused by an exact-name check. Windows
    `Path.resolve()` keeps the requested case, so a resolve comparison misses it.
  - Evidence. `tests/services/test_project_discovery.py` covers a transfer A to B
    (register twice, list, open, edit, export, delete, with A byte-identical), and eight
    unsound folders (malformed slug, mismatched or case-variant file name, corrupt,
    truncated, journal, two records, junction): each is refused with its reason, with
    bytes unchanged. It also covers a registered name, including a case variant; two
    copies; the create guard; a missing or corrupt registration; the touch-up only on
    writable opens; and the race. The grid and window tests cover candidate cards having
    no Open or Delete, keyboard focus, and registering from the card. The full suite gives
    1,830 passed.

**P5 Code and dependency identity** (evolving internal interface; no DB writes). Depends on
P0; parallel to P4.
- `utils/provenance.py` returns `rps_version` (`pyproject.toml`), `code_commit` (only when
  the checkout owns the running source), `code_dirty` (staged, unstaged or untracked
  changes under `src/`, `pyproject.toml`, `Pipfile`, `Pipfile.lock`, build inputs),
  `lock_sha256` (of LF-normalised `Pipfile.lock`; Git stores LF, the checkout has CRLF),
  `python_version`, `environment_verified` (once per process: installed versions of the
  lock's `default` packages and the exact Python version against the lock).
- Frozen builds: `build.bat` and the documented manual route (`docs/DEPLOYMENT.md:64-76`)
  write a build-identity file bundled with the exe after verifying the environment;
  runtime `environment_verified` is NULL there. Unknown stays NULL, never "clean".
- `exchange_receipt._producer()` reuses it with its exact three-field payload unchanged
  (`src/services/exchange_receipt.py:113-132`); the SAS readiness fingerprint
  (`src/rps_sas_launch.py:25-34`) is untouched.
- **`.xls` gap [defect], owner decides:** RPS discovers `*.xls`
  (`processing/import_preparation.py:68`) and lets pandas pick the engine
  (`processing/excel_parser.py:120-123`), but pandas needs `xlrd` for `.xls` and `xlrd` is not
  in the lock. A clean install fails on `.xls`; a machine with a stray `xlrd` succeeds while
  reporting a verified environment. Owner decision 2026-12-12: refuse `.xls` (folder scans
  skip it; a direct `.xls` import fails with a message to re-export as `.xlsx`); no `xlrd`.
- **Done 2026-12-12** (branch `feat/portable-data`):
  - Identity. `utils/provenance.py` provides `code_identity()`, computed once per process.
    The environment check evaluates lock markers with `packaging`, a dev dependency, and
    reports None without it; an unversioned lock entry also gives None. `RPS.spec` writes
    `build-identity.json` beside `RPS.exe` with `build_environment_verified`, and refuses
    to finish otherwise; `build.bat` checks the file exists.
    `exchange_receipt._producer()` keeps its three fields and now gets the commit only from
    a checkout that owns the source, or from the build identity.
  - `.xls`. `utils/excel_files.py` replaces six scan sites. `require_xlsx` guards
    ExcelParser, the pushover result and curve parsers, and the time history parser and
    prescan. The pushover file dialog lists only `*.xlsx`.
  - Evidence. `tests/utils/test_provenance.py` uses Git fixtures (clean, staged, unstaged
    lock, untracked source, unrelated changes, no checkout, an unrelated parent repository,
    no Git), checks that LF and CRLF locks hash alike, covers drift and the Python version,
    checks that this checkout is verified, and that a frozen identity matches its build
    checkout or is unknown without it, with a drifted build refused.
    `tests/utils/test_excel_files.py` covers scans and the five open sites. The full suite
    gives 1,861 passed. The frozen build itself is exercised in P8.

**P6 Provenance persistence** (settled persistence boundary; needs owner approval of the
table). Depends on P1, P4, P5.
- Table `result_materializations` (one row per committed import unit, append-only): see §3.
- Model in `database/models/`, registered in `models/__init__.py`, Alembic revision for the
  dev template; runtime DBs get the empty table from `create_all` on writable open.
  Existing result sets show "Not recorded"; nothing is backfilled.
- Write events inside the transaction that commits the data:

  | Write path | Event |
  |---|---|
  | NLTHA folder and direct import | per committed workbook/task, with cases and result families (`processing/data_importer.py:104-123`, `processing/folder_importer.py:425-454`) |
  | Time history | per committed workbook (`processing/time_history_importer.py:53-111`) |
  | Pushover curves | in the single transaction from P1 |
  | Pushover results | per transaction owner (global, element, joint), with partial outcome when per-file errors are caught (`pushover/pushover_global_importer.py:121-139,163-225,436-451`) |
  | Result package import (GUI and CLI) | per created set, before `session.commit()`; caches marked restored, package producer and digest kept (`services/import_service.py:69-132`, `services/import_database_json.py:308-380`) |

- A failed event write rolls back its data. Rename keeps events; result-set deletion
  deletes them in the repository's deletion transaction
  (`database/repositories/result_set.py:97-183`).
- Read-only display: a service in `DataAccessService` and a result-set details view showing
  mixed and unknown history explicitly. Result package v0, receipt keys and SAS summaries
  unchanged.
- SAS existing-only sessions keep no DDL on open; provenance-producing edits on older
  databases under SAS wait for an agreed writable-initialisation rule.
- **Deferred [beyond], separate approval:** `import_options` (the import choices needed to
  replay an import automatically, e.g. foundation joint selection,
  `processing/folder_importer.py:65-84`). Without them a result is traceable, and replay
  needs the user to repeat the choices.
- **Done 2026-12-12.** Model `database/models/provenance.py`, Alembic revision
  `a7d4e9c1b250` (upgrade, downgrade and re-upgrade rehearsed on the dev template;
  `alembic check` clean), recorder `database/repositories/materialization.py`, source hashing
  `utils.provenance.file_source`. Events are written before the commit of every unit in the
  table above; the pushover folder's own commit only creates the set and writes none.
  `ProvenanceUnavailable` refuses an import into a database without the table (only an
  existing-only SAS session meets one). Read-only view: `DataAccessService.get_result_set_history`
  and Manage Results → History (`gui/dialogs/result_set_history_dialog.py`; offscreen renders
  checked with events, mixed code, an orphan, and none). Tests: the folder transaction suite
  now compares events in every failure case, plus a failed event write, a replacement as a
  second event with its exact scope, and an older database ("Not recorded", nothing
  backfilled, new imports recorded); the package suite counts events in both failures and
  checks one `package_restore` per set with the package's producer and digest;
  `tests/services/test_result_set_history.py` covers rename, deletion, id reuse, orphaned
  and unverifiable events, mixed code, the missing table and invalid values;
  `tests/processing/test_pushover_provenance.py` covers the global `partial` outcome, an
  element event and a failed element import; the time-history and joint tests check their
  events; `tests/gui/test_result_set_history_dialog.py` covers the sentences, unknown values
  and the History button. Full suite: 715 + 1,178 passed.

**P7 Migration rehearsal and cutover** (operational acceptance; owner-approved). Storage
part after P4; full acceptance after P6.
1. Stop editors, imports and reviews. Baseline: catalog, 8 project folders, hashes, tables;
   16 result sets, 4 comparison sets, 144 time-series cache rows, 68 pushover cases.
2. Copy `data/catalog.db` and `data/projects/` to a staging folder, verify hashes and
   `quick_check` before opening, install into `C:\SoftDev\RPS-projects` without overwrite;
   keep the catalog (its metadata). Rehearse single-folder registration into a second
   disposable root.
3. Copy `settings.json` to the state folder. Archive `rps.db`, `rps.db.backup` and old logs
   outside both trees; nothing deleted.
4. Set `RPS_DATA_DIR` in `.env`; launch; compare stored data and representative numerical
   views with the baseline. The original `data/` stays until the owner confirms removal.
5. CLI-imported roots are not moved (their marker records the absolute root,
   `src/cli_sas.py:53-66`, `src/rps_sas_launch.py:309-325`); their native projects move by
   registration, or the CLI import is rerun for a new witnessed root.
- **Done 2026-12-12.** No RPS process was running. Baseline (read-only, `mode=ro`): catalog
  and 8 project databases pass `quick_check`, no `-journal`/`-wal`; 16 result sets,
  4 comparison sets, 144 time-series cache rows, 68 pushover cases. The copy was staged in
  `C:\SoftDev\RPS-projects.staging`, found identical to the baseline (file hashes,
  `quick_check`, every table's row count), and renamed to `C:\SoftDev\RPS-projects`, which did
  not exist. Single-folder rehearsal: `711-victoria-hamilton` copied alone into an empty
  root was discovered as registrable and registered; its database hash was unchanged by
  discovery and registration, and its 3 result sets show "Not recorded".
  `settings.json` was copied to `%LOCALAPPDATA%\RPS`; `rps.db`, `rps.db.backup` and
  `logs/rps.log` were copied (hashes checked) to
  `C:\SoftDev\RPS_Data\archive\rps-data-legacy-2026-12-12\` with a README. `.env` (new,
  ignored) sets `RPS_DATA_DIR=C:\SoftDev\RPS-projects`. Every project was then opened
  through `build_project_runtime` in the new root and in a scratch copy of the original:
  each table's contents and all 16 result set Summaries (271 governing values) are
  identical; the only difference is the empty `result_materializations` table each writable
  open adds. `main()` started offscreen resolves the new root, lists the 8 projects and logs
  to `%LOCALAPPDATA%\RPS\logs`. The original `data/` was re-hashed afterwards and is
  unchanged; it stays, with `data/migration_schema.db`, until the owner confirms removal.
  No CLI-imported root exists under `C:\SoftDev` (no `.rps-cli-import.json`), so step 5
  had nothing to move.

**P8 Documentation, hardening, publication review** (release acceptance).
- ARCHITECTURE.md (storage and portability, provenance), DEPLOYMENT.md (data location,
  build identity, moving a project), PRODUCT.md (requirement), DESIGN.md (entry states),
  README, TESTING_GUIDE.md (`:152` expects a missing DB to be recreated: no longer true),
  AGENTS.md (`RPS_DATA_DIR`, `RPS_LOCAL_DATA`, `.env`), docs index.
- Copy-and-reproduce recipe: check the result's events (clean, verified); check out that
  commit; Python 3.11.3, `pipenv sync --dev`, `pipenv verify`; close writers; rsync the
  project folder into a staging folder on the receiver, excluding `.rps-editor.lock`, no
  `--delete`, no overwrite; verify, install, Register; to reproduce, import the original
  inputs into a disposable project with the same choices and compare.
- Full CI gate, `build.bat` with the frozen smoke test, transfer to a second Windows root,
  headless check under WSL.
- Before any push: review outgoing Git objects (`git rev-list --objects origin/main..HEAD`
  includes changed Typical DES fixtures) and the build archive for private data. History
  rewrite is a separate owner decision.
- **Done 2026-12-12** (no push). Docs: ADR-0001 (`docs/adr/0001-portable-project-data.md`,
  the P0 record, written here), DEPLOYMENT.md "Moving a project to another machine" and
  "Reproducing a result", TESTING_GUIDE.md (a missing database is reported, not
  recreated), ARCHITECTURE.md link, docs index; README, AGENTS.md, PRODUCT.md and DESIGN.md
  were updated in P2–P6. Gate: the full suite after P6 (715 + 1,178 passed), flake8, black,
  layering, hygiene, `alembic check`; P7 and P8 changed docs only. Frozen build
  (`pipenv sync --dev`, `pyinstaller --clean RPS.spec`): `build-identity.json` names
  `b7bac7f`, clean, environment verified; `--verify-icons` exit 0, 0 failures, no data
  folder created. Offscreen launches of `RPS.exe`: with `RPS_DATA_DIR` on a disposable root
  holding one copied project, the app ran, created its catalog there, registered nothing,
  and left the project database byte-identical; without it, the app created
  `Documents\RPS` (catalog and lease only, removed afterwards). Transfer: P7's
  single-folder rehearsal on Windows, and under WSL (Python 3.11.13, the lock's non-Qt
  packages installed with `--require-hashes` into a disposable venv) the same copied folder
  was discovered as registrable, registered and opened with Qt blocked; its 3 result set
  Summaries (46 governing values) equal the Windows ones. Numerical references: OPS pilot
  maximum drift `0.008059114624121216` asserted exactly
  (`tests/integration/test_result_package_ops_pilot.py`); Typical DES round trip compares
  the masked document with the committed fixture, whose maximum |drift| is `0.0161`;
  export golden values at `rel=1e-9`. Publication review: the 156 unpushed commits add no
  real-project workbook or database; their data files are the trimmed fixtures
  (`tests/resources/nltha/*_trimmed.xlsx`, `pushover/push_trimmed.xlsx`, approved in P2),
  the changed Typical DES result-package fixtures (real 711 Victoria results, as before)
  and contract fixtures. `origin/main` already publishes the 13 workbooks,
  `data/rps.db.backup` and `data/settings.json`; untracking stops new versions, and
  removing them from the published history needs the owner's history-rewrite decision.
  `dist\RPS` holds code, libraries and icons only.

```
P0 ─┬─ P1 ──────────────────────────────┐
    ├─ P2 ── P3 ── P4 ──┬── P7 (storage) │
    └─ P5 ──────────────┴── P6 ──────────┴── P7 (full) ── P8
```

## 3. Interfaces and data contracts

- **Environment variables.** `RPS_DATA_DIR`: the application data root (absolute
  directory). `RPS_LOCAL_DATA`: private test and tooling inputs. Both are documented in
  AGENTS.md and DEPLOYMENT.md.
- **Resolution order** (`config/runtime_paths.py`): SAS/CLI bind → `RPS_DATA_DIR` →
  frozen `Documents\RPS` → refuse (source checkout). State: SAS binds unchanged; standalone
  `%LOCALAPPDATA%\RPS`.
- **Catalog.** No schema change. New rows from registration take name, description and
  `created_at` from the project DB. `db_path` stays a record (7dc2aa4).
- **Project folder contract.** `projects/<slug>/<slug>.db`, one `projects` row; nothing else
  is required; a copied folder must not carry `-journal`/`-wal` files.
- **`result_materializations` (proposed; owner approval required).**

  | Field | Type | Meaning |
  |---|---|---|
  | `id` | integer PK | event order |
  | `result_set_id` | integer, FK `result_sets.id` | owning set |
  | `result_set_created_at` | datetime, nullable | parent's `created_at` when written; an event whose parent id and `created_at` do not both match is reported orphaned; NULL → "unverifiable" |
  | `result_set_name` | text | name when written (history only; rename keeps events) |
  | `recorded_at` | datetime (UTC) | when the event was committed |
  | `operation` | text | `nltha_import`, `time_history_import`, `pushover_curve_import`, `pushover_global_import`, `pushover_element_import`, `pushover_joint_import`, `package_restore` |
  | `scope` | JSON text | result families, load cases and directions committed |
  | `sources` | JSON text | `[{"name": file name, "sha256": hex}]`, no paths |
  | `outcome` | text | `complete` or `partial` |
  | `rps_version` | text | `pyproject.toml` version |
  | `code_commit` | text, nullable | 40/64-hex commit |
  | `code_dirty` | boolean, nullable | NULL = not recorded |
  | `lock_sha256` | text, nullable | LF-normalised `Pipfile.lock` |
  | `python_version` | text | e.g. `3.11.3` |
  | `environment_verified` | boolean, nullable | NULL in frozen builds and when unchecked |

  Rollback: older RPS versions may open these databases read-only, or a copy; editing with
  an older version after the table exists is unsupported (it would write results without
  events and could reuse a deleted set's id). The table stays in place; dropping it needs
  approval. No `AUTOINCREMENT` or foreign-key pragma is needed: neither controls older
  writers.
- **Unchanged external contracts:** result package v0, `rps.import-receipt.v1` keys,
  `rps.cli-storage.v1` marker, SAS locator, read-only `summary`, editor lease semantics.

## 4. Acceptance criteria

| Stage | Evidence |
|---|---|
| P1 | Regression tests for the three reproduced curve failures and an injected event-style failure; pushover import tests green. |
| P2 | Clean checkout without `RPS_LOCAL_DATA`: suite passes with skips that name the variable, and CI still covers each behaviour in the §2 table; with it set, every local test runs and passes; a changed workbook fails its fingerprint; the hygiene check rejects re-added private data. |
| P3 | Subprocess tests for configured, unset, empty, relative and unusable roots; standalone settings and logs land in the state folder; the suite, CLI preview, SAS summary and icon verification write nothing to the owner's roots or `<repo>/data`; Alembic upgrade + check against the moved template; SAS and CLI tests unchanged and green. |
| P4 | A project created in root A, copied into root B, registered twice (idempotent), listed, opened, edited, exported and deleted in B, with A untouched; collision, case-variant, malformed slug, redirected folder, mismatched file name, corrupt DB, journal companion, interrupted copy, failed delete and concurrent refresh cases; candidate cards expose no Open/Delete (keyboard included); discovery leaves every inspected DB byte-identical; `tests/services/test_project_delete.py` green. |
| P5 | Git fixtures for clean, staged, unstaged, untracked source, unrelated changes, no Git and an unrelated parent repo; LF and CRLF locks give one hash; installed-version drift detected; frozen identity matches its build checkout. |
| P6 | Existing DBs without the table (no backfill, "Not recorded"), new DBs, mixed producers, partial replacement, failed import, failed cache build, failed event write, package refusal, rename, deletion, same-name id reuse, NULL `created_at`; extends `tests/integration/test_folder_import_transaction.py:109-198` and `test_package_import_transaction.py:42-83`; no writes during discovery or summary. |
| P7 | Baseline counts and stored data equal after migration; the app lists all 8 projects from `C:\SoftDev\RPS-projects`; rollback rehearsed on copies. |
| P8 | Full CI gate; frozen build smoke with and without `RPS_DATA_DIR`; transfer to a second Windows root and a WSL headless summary; numerical references kept: Typical DES max absolute drift 0.0161 (ratio), OPS pilot 0.008059114624121216 (ratio) with 13 stories (`docs/RESULT_PACKAGE.md:235-275`), existing export tolerances (`test_export_e2e_golden.py:211-225`). |

A successful transfer shows the data was preserved. A numerical comparison shows
reproduction within the tested scope. Neither is physical validation.

## 5. Remaining uncertainties

- **U1 OneDrive-backed Documents.** `Documents\RPS` is local on this machine
  (`C:\Users\OEM\Documents`), but Known Folder Move can make it a synced folder on others,
  which is unsafe for live SQLite. Experiment (P3): read the Documents location and refuse
  or warn when it is under a OneDrive root; decision rule: if any target machine has
  redirected Documents, the owner picks `RPS_DATA_DIR` there.
- **U2 `.env` precedence.** pipenv loads `.env` with override, so it beats a shell
  variable; direct `python` and frozen launches do not read `.env`. Documented, tested in P3.
- **U3 Provenance granularity for cache rebuilds.** No cache-only rebuild entry point was
  found (grep 2026-12-12); if one appears, it records its own event.
- **U4 Public history.** The public `origin/main` already holds the 13 workbooks and
  `rps.db.backup`; the outgoing range holds changed Typical DES fixtures. Untracking does not
  remove them. Out of scope; owner decision before any push.
- **U5 Fixture eligibility.** All 13 workbooks contain a `Program Control` sheet, which the
  fixture builder treats as licence information (`tests/resources/build_joint_results_fixture.py:3-6`);
  any retained extract needs the owner's clearance.
- **U6 Old curve data.** Checked 2026-12-12, read-only: none of the 8 projects in
  `data/projects` has curve points without a case or a step stored twice, so no re-import
  is needed. Other installs are unchecked; re-import is the remedy there (2026-12-11
  decision), no cleanup script.

## 6. Rejected alternatives worth revisiting

- **Whole data root as the transfer unit.** Works today, but moves unrelated projects and
  machine state together and forces catalog merges; revisit only for full-machine backup.
- **Result package as backup.** Covers ten tables only (`docs/RESULT_PACKAGE.md:235-246`);
  stays the exchange format with other tools.
- **Drop the catalog.** Breaks SAS identity; revisit with the SAS coordinator.
- **Automatic registration.** Rejected by the owner; a failed delete would come back.
- **Shared OPS/RPS building folders.** Needs a different ownership model for recursive
  delete; revisit if both tools adopt one project manifest.
- **Provenance columns on `result_sets`.** Column changes do not reach existing DBs under
  `create_all` (ARCHITECTURE.md §3), and a single stamp loses history.
- **Runtime-null provenance in frozen builds (OPS behaviour).** The frozen exe is RPS's main
  distribution; baked identity keeps provenance meaningful there.

## 7. Sources

- OPS `docs/adr/0050-project-data-folder.md`, `docs/adr/0051-portable-projects-and-code-provenance.md`,
  `docs/USER_GUIDE.md` (moving a project), at OPS `54ccfcc`.
- RPS code and docs at `7dc2aa4`, cited inline.
- Measurements 2026-12-12: SHA-256 of a 178.6 MB workbook in 0.42 s; `pipenv run` loads a
  dotenv file (pipenv 2026.0.3).
- Codex experiments (read-only checkout, in-memory SQLite): import-time root resolution,
  curve re-import failures, result-set id reuse, installed versions vs lock, `.xls` reader.

## Partner record

- Codex thread `01a268b2-b00b-71e2-af5e-8f011e2c4541`, model `gpt-6.3-astra`, effort `max`.
- Run directory: `C:\Users\OEM\AppData\Local\Temp\claude\s\609968026419\scratchpad\partner-plan\rps-portable-data\`
  (brief, both proposals, both critiques, reconciliation round 1, register).
- One proposal and one critique each, one reconciliation round (D15, D16b, D17); no second
  round was needed.

| ID | Decision | Resolution | Basis |
|---|---|---|---|
| D1 | Transfer unit | project folder; catalog local and reconstructible | brief; SAS identity reads the catalog row (`rps_sas_project.py:63-78`) |
| D2 | Registration | read-only discovery, explicit Register / Register all | owner 2026-12-12; delete commits the row before `rmtree` (`project_service.py:286-324`) |
| D3 | Unset root in a checkout | standalone init refuses, `.env` for developers | fail-fast rule; `<repo>/data` filled up under the silent default; pipenv dotenv probe |
| D4 | Frozen default | `Documents\RPS` | owner 2026-12-12; `build.bat:19-21` deletes `dist` |
| D5 | Binding mechanism | explicit bind + deferred construction | module-level consumers; Codex import probe |
| D6 | State split | standalone per-user; lease in root; SAS unchanged | owner 2026-12-12; `rps_sas_project.py:180` |
| D7 | Alembic template | `alembic/migration_schema.db`, decoupled | `alembic/env.py:15-24` |
| D8 | `project.db` rename | kept on writable open, excluded from discovery | other installs may hold old names |
| D9 | Create vs unregistered folder | create refuses an existing folder | `project_service.py:100-106` |
| D10 | Missing projects | inspect never creates storage | `project_service.py:187`; `database/base.py:52-55` |
| D11 | ALTER on open | writable open only | `database/base.py:63-70` |
| D12 | Card actions | distinct candidate/error cards, no Open/Delete; catalog-only removal | `gui/project_grid_widget.py:288-306` |
| D13 | Transfer consistency | quiescence, staging, `quick_check`, no companions, no overwrite | CLI/job processes take no lease (ARCHITECTURE.md:84-88) |
| D14 | CLI roots | not relocatable; projects move by registration | exact marker compare (`cli_sas.py:53-66`, `rps_sas_launch.py:309-325`) |
| D15 | Provenance fields | §3 table; `import_options` deferred | brief asks for traceability; hash cost 0.42 s/178.6 MB; `.xls`/`xlrd` gap shows version checks alone can mislead |
| D16 | Event boundaries | per committed unit, operations by result family/format | `folder_importer.py:425-454`, `time_history_importer.py:73-111`, `pushover_folder.py:235-280`, `cli_sas.py:168-177` |
| D16b | Curve transaction | consolidate (P1) | three production files and one test touched; three failures reproduced; bulk delete skips cascade (`models/pushover.py:33-35`) |
| D17 | Rollback, orphans | older versions read-only; parent matched by id + `created_at`; events deleted with the set | rename keeps id and `created_at` (`repositories/result_set.py:61-95`); no FK pragma; id reuse reproduced |
| D18 | Alembic revision for the table | required | AGENTS.md |
| D19 | Reconstructed catalog metadata | from project DB incl. `created_at`; whole-catalog migration preserves the catalog | timestamps differ in all 8 projects; export reads the catalog timestamp (`export/import_data.py:42-47`) |
| D20 | Test data split | §2 P2 table | unconditional workbook users; Typical DES source `711Vic_DES180_all.xlsx` |
| D21 | Result package as backup | rejected for table coverage | `RESULT_PACKAGE.md:235-246`; package import restores caches (`import_database_json.py:308-380`) |
| D22 | Publication | untrack `settings.json` in P3; push and history are owner decisions | `git ls-files data/` |
| D23 | Lease vs catalog init | lease first | `main.py:49-69` |
| D24 | `cli_sas` rebinding | scoped storage facility | TODO at `cli_sas.py:87` |
| D25 | Scope labels | [parity] / [beyond] / [defect] | brief objective is OPS parity |
| D26 | Destination OS | Windows; WSL headless check, no Linux CI | owner 2026-12-12; PRODUCT.md:192 |
| D27 | `.env` precedence | documented (U2) | pipenv `load_dot_env` with override |
