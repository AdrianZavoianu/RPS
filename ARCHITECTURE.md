# RPS Architecture

**Version**: 2.25 | **Date**: 2026-12-11

> Full implementation details in code comments and docstrings. This doc covers key patterns only.

---

## 1. System Overview

**RPS** = Results Processing System for structural engineering (ETABS/SAP2000)

**Stack**: PyQt6 (UI) + PyQtGraph (plots) + SQLite (data) + SQLAlchemy (ORM) + Pandas (processing)

**Architecture**: Layered (UI → Service → Repository → Database)

RPS owns the root `sas.app.json` (`sas.app.v1`), which SAS Structural Assembler
reads to bind the environment, probe capabilities, dispatch headless `cli_sas`
preview/import operations, and open native review windows. The app, launch-context
and readiness schemas are vendored byte-for-byte from SAS
`e55799368a9bd6b8a8e6174ba827f960627a844b`, with provenance in
`tests/fixtures/sas/`. The repository-bound launcher uses those pinned schemas
with calendar-aware date-time validation; no schema dependency or network fetch
is required. Imports still require an explicit CLI-owned data root, project name,
sole workbook result-set name and receipt store.

RPS also owns the root `sas.project.json` (`sas.project-app.v1`) for SAS's project
level. Its schemas, the project launch context, native identity, summary and suite
channel contracts and the shared MAC vector are vendored from SAS
`9aa58651b8a7d58a28543de47df39f830863619d`, with provenance in `tests/fixtures/sas/`.

### SAS native launch

`python -m rps_sas_launch open <context.json>` validates the immutable job
context and binds `config.runtime_paths` before storage or GUI singleton imports.
`artifact` targets open a read-only workbook snapshot verified by raw SHA-256.
`rps.import-receipt.v1` targets require a complete canonical receipt, its verified
workbook, the selector's `target_path`, CLI root marker, existing catalog and
project database, and matching native project/result-set identities. Open never
imports. Existing-only SQLite URI connections cover UI and worker sessions and
skip `create_all` and legacy database renames. Native-project probing remains
undeclared; SAS resolves the reviewed workbook or completed import receipt.

Each supervised process owns one job. Data is the completed import's job root;
settings, logs and atomic readiness state are under
`<workspace>/.rps/launches/<instance_id>/`. Preview creates no database. There is
no listening port or bearer token. State includes the immutable context hash and
recent window observations. `readiness` prints one `sas.readiness.v1` JSON
document and reports the observed target only after UI loading and selection
checks. Foreign/stale evidence is unknown; a different selected set withdraws
the receipt association. Build identity includes the RPS version and source hash.
Receipt identity is an import observation, not a numerical immutability claim.

Windows SAS Down owns the process witness and posts WM_CLOSE. The direct `stop`
command refuses on stderr and directs callers to `sas down rps`. The launch
observer protects the project and its dialogs against external close while a
dialog, unsaved session change or worker needs attention; explicit dialog
Save/Cancel remains available. Clean windows close normally. See
[the launch plan](docs/PLAN-sas-launch.md) for U50 differences, offline evidence
and coordinator-owned desktop qualification.

### SAS project launch

`python -m rps_sas_project identify|open|readiness|stop|summary` serves SAS's
project level; the job path above is unchanged. The locator is the absolute path of
an existing project folder, `<data root>\projects\<slug>`; the data root is the
catalogue. `observe` is the one identity rule for identify, readiness and summary:
the `catalog.db` row for the slug and its canonical in-root `<slug>.db` holding that
project name, read through SQLite `mode=ro` without storage or Qt imports. The
target is `{kind: "rps.project", id_or_digest: <slug>}` and the catalogue the
canonical data root. A missing folder, row or database (missing or moved) is
`needs-input` with its own reason.

`open` validates the strict `sas.project-launch-context.v1` (no ports, a non-null
catalogue equal to the locator's data root, the probed target), then takes the
editor lease, binds the data root as both data and state (its settings and logs, as
a standalone start of it) and opens the standalone `ProjectDetailWindow`, editable.
Every RPS edit commits at once, so readiness stays Running across edits; it reports
`needs-input` once the loaded slug no longer observes as the target. Readiness state
lives beside SAS's context in `rps-ui/<instance_id>/`; on that
`\\wsl.localhost` share a read refused during the window's rename is retried. Stop is SAS Down with the
same close guards as a job window. The window is destroyed before the QApplication.

Editor lease (`utils/editor_lease.py`): `<data root>\.rps-editor.lock`, an OS file
lock (`LockFileEx` on Windows, `flock` elsewhere) that dies with its process. A
standalone start holds it shared and refuses to start while a SAS project session
holds it exclusively; a project session that cannot take it exclusively reports
`needs-input` "Busy - owner unknown". The job path and headless CLI never take it.

The suite header (`gui/project_detail/suite_header.py`, after the project title in
`ProjectHeader`) exists only in a project launch. `rps_sas_hub.HubClient` reads the
sidecar named by the context's `hub`, signs `GET /hub/v1/members` and
`POST /hub/v1/activate`, verifies every reply MAC and validates the reply schema;
a 401 rereads the sidecar once and is never trusted. Calls run on the Qt global
thread pool every 4 s and on application activation; failures disable the entries
with "SAS unavailable" while editing continues.

`summary` accepts only a native source. It binds the data root read-only
(`mode=ro`), builds the ordinary project runtime and emits facts, the result-set,
load-case and story tables, and one table per result set, story result type and
direction from `ResultDataService.get_standard_dataset`, so values and units are
exactly RPS's display (for example drift ratios as %). Story elevations are omitted
because RPS records no unit for them. Tables honour `limits.rows` and state omitted
rows; no series are produced.

### Layering Rules
- UI/widgets do not talk directly to repositories; services own data access. No module under
  `src/gui` imports `database` or reaches `runtime.repos` (repositories bound to the window's
  session); the tree, dialogs and controllers go through `DataAccessService` and its DTOs
  (`tests/gui/test_gui_data_boundary.py`)
- Sessions via `database.session.project_session_factory` / `get_catalog_session`
- Controller dependencies typed in `gui.controllers.types`
- A GUI worker calls one processing entry point (`EnhancedFolderImporter.import_all`,
  `scan_pushover_folder()`, `import_pushover_results()`, ...). It does not sequence importers or
  own transactions; the processing side commits
- Export pipeline lives in `services/export/`
- Result-package imports optionally stage `rps.import-receipt.v1` and workbook artifacts through `services/exchange_receipt.py`; CGK publishes them ([contract](docs/RESULT_PACKAGE.md#import-receipt-in-a-sip-project-store)).

### Session Management
- **GUI queries**: Route through `DataAccessService` with short-lived sessions via `_session_scope()`
- **Worker threads**: Create `DataAccessService(session_factory)` in worker, not main thread
- **Import dialogs**: Pass `session_factory` (callable), not session instance; close a session
  before opening a modal dialog
- **Long-lived sessions**: `ProjectDetailWindow` uses one for UI responsiveness; call `session.expire_all()` after imports
- **Worker outcomes**: an import or export worker that carries on past a failed item reports it in an `errors` list (`FolderImportResult.errors` for the folder import, `stats["errors"]` for the pushover imports, the export worker's fourth `finished` argument). A non-empty list gives a warning (`utils.error_handling.format_failures`, or the folder import's outcome message, see §6), and the dialog stays open.

### Code Map

Paths under `src/`.

- **Configuration**: `config/result_config.py` (result types), `config/visual_config.py`
  (plot colours and paddings), `config/runtime_paths.py` (data and state roots)
- **Code identity**: `utils/provenance.py` (version, commit, dirty, lock hash, Python and
  environment check; a frozen build reads `build-identity.json`, written by `RPS.spec`
  after verifying the environment); receipts reuse it for their producer
- **Input files**: `utils/excel_files.py` (`.xlsx` only: `find_excel_files` for folder
  scans, `require_xlsx` where a workbook is opened)
- **Import provenance**: `database/repositories/materialization.py` (record, read, delete
  events), `gui/dialogs/result_set_history_dialog.py` (read-only history view); see §2
- **Data access**: `database/models/` (ORM models), `database/catalog_models.py`,
  `database/repositories/` (`base.py` holds `BaseRepository`), `services/data_access.py`
  (`DataAccessService` for the GUI), `database/storage.py` (scoped data roots),
  `database/inspection.py` (read-only project reads)
- **Projects**: `services/project_service.py` (create, open, list, delete),
  `services/project_discovery.py` (copied folders, registration),
  `gui/controllers/project_controller.py`, `gui/project_grid_widget.py` (cards)
- **Result service**: `services/result_service/` - `service.py` (`ResultDataService`),
  `providers.py`, `dataset_builder.py`, `transformers.py`, `comparison_builder.py`,
  `summary_builder.py`
- **Import**: `processing/import_preparation.py` (prescan), `processing/folder_importer.py`,
  `processing/import_tasks.py`, `processing/excel_parser.py`, `processing/result_processor.py`,
  `processing/import_stats.py` (folder import outcome), `processing/pushover/`,
  `processing/time_history_parser.py` / `time_history_importer.py`, `utils/pushover_utils.py`
  (pushover shorthand mapping, direction detection); dialogs in `gui/dialogs/import_/`
- **Project window**: `gui/project_detail/` (`window.py`, `window_view.py`, `content.py`,
  `view_loaders.py`, `event_handlers.py`); per-family loaders in `gui/project_detail/loaders/`
  (`foundation.py`, `rotations.py`, `comparisons.py`, `summary.py`, ...)
- **Results tree**: `gui/tree_browser/` - `browser.py`, `tree_filter.py`, `nltha_builders.py`,
  `pushover_builders.py`, `comparison_builders.py`; `element_builders.py` holds the subtrees
  NLTHA and pushover share
- **Views and components**: `gui/result_views/` (`standard_view.py`, `comparison_view.py`,
  `comparison_load_case_grid.py`, ...), `gui/components/` (`plot_factory.py`, `plot_builder.py`,
  `plot_image_export.py`, `point_inspector.py`, `results_table_header.py`,
  `table_clipboard.py`, `scatter_parts.py`)
- **Comparisons**: `gui/dialogs/comparison/comparison_set_dialog.py`,
  `gui/tree_browser/comparison_builders.py`, `services/result_service/comparison_builder.py`
- **Export and reports**: `gui/export/` (`comprehensive_dialog.py`, `project_excel_dialog.py`),
  `services/export/`, `gui/reporting/` (`report_window.py`, `pdf_generator.py`)
- **Styling**: `gui/design_tokens.py`, `gui/styles.py`, `gui/ui_helpers.py`,
  `gui/window_chrome.py`, `gui/icons/`; colour gradients in `utils/color_utils.py`

### Data and state roots

Why the data lives outside the checkout and travels by project folder:
[ADR-0001](docs/adr/0001-portable-project-data.md).
`config/runtime_paths.py` resolves two folders on first use, never at import:

- **Data root** (`catalog.db`, `projects/<slug>/<slug>.db`, the editor lease): a SAS or CLI
  binding, else `RPS_DATA_DIR` (an absolute directory), else, in the frozen build only,
  `Documents\RPS` (refused when OneDrive syncs Documents). A source checkout with no
  `RPS_DATA_DIR` refuses to start; `pipenv run` loads it from `.env`. An empty, relative or
  non-directory value is refused, never replaced. The data root lives outside the checkout
  and is what moves between machines (docs/PLAN-portable-data.md).
- **State root** (settings and logs, machine-local): `%LOCALAPPDATA%\RPS` for the standalone
  app; SAS launches bind their own (above).

Engines are built on first use for the bound root. `database/storage.py`
`use_data_root` binds another writable root for one operation and closes its engines on
exit (the headless CLI import, tests). The test suite binds a temporary root in
`tests/conftest.py` and never reads the owner's. `main.py` resolves the roots, then takes
the editor lease, then initialises the catalog.

### Code, data and machine layout

[ADR-0002](docs/adr/0002-checkout-holds-what-git-holds.md). The checkout holds exactly what
git holds: code, tests and their committed fixtures, contracts and the documents that
describe current behaviour. What matters only to one machine, one project or the project's
history sits in sibling folders beside it that git never sees, as in OPS and GEO.

| Folder | Moves by | Holds | Variable |
|---|---|---|---|
| `RPS` (this checkout) | GitHub | what git holds; beside it only ignored build output (`build\`, `dist\`) and tool caches | — |
| `RPS-projects` | copy or share | the data root: `catalog.db`, `projects/<slug>/` (ADR-0001) | `RPS_DATA_DIR` |
| `RPS-reference` | copy | inputs read again: `test_input/` (private fingerprinted regression workbooks), `input/` (icon system handovers), `Book1.xlsx` (a full ETABS results export) | `RPS_LOCAL_DATA` (default `C:\SoftDev\RPS-reference`; unset or missing: tests that need a workbook skip and name it) |
| `RPS-evidence` | copy | historical records: finished plans (`docs/`), old fix and implementation notes (`docs/archive/`), icon review evidence (`input/icon-review/`), refactor before/after captures and logs (`refactor-general/`), the pre-rewrite git bundle, commit map and legacy data (`archive/`) | — |
| `RPS-work` | neither (each machine rebuilds it) | this machine's scratch: smoke and probe builds, tool and review outputs | — |

Each sibling's `MOVED-2026-12-13.txt` lists what moved there with its SHA-256. A path in an
older note resolves as follows: `RPS_Data/test_input/...`, `RPS_Data/input/RPS_Desktop_*`
and `RPS_Data/Book1.xlsx` to the same path under `RPS-reference`;
`RPS_Data/input/icon-review/`, `RPS_Data/archive/` and `RPS_Data/refactor-general/*.json|log`
to `RPS-evidence`; `RPS_Data/refactor-general/{smoke,smoke-icons,probe-outside}` to
`RPS-work/refactor-general/`; `docs/REFACTOR_PLAN.md`, `docs/RESULT_PACKAGE_PLAN.md`,
`docs/STRUCTURE_GRAPH_PLAN.md` and `docs/archive/` to `RPS-evidence/docs/`. A plan moves to
`RPS-evidence/docs/` once it is finished and nothing normative or in code cites it.
`scripts/check_repo_hygiene.py` fails on an unexpected top-level folder, a tracked data file
outside `tests/resources/`, or a `docs/archive/` folder in the checkout.

---

## 2. Data Model (33 per-project tables + 1 catalog table)

### Catalog Database (`<data root>/catalog.db`)
- `projects` (`CatalogProject`, `database/catalog_models.py`) - Project metadata + DB paths
- The stored `db_path` is a record only. Opening and deleting a project derive its folder from
  the slug under the active data root (`get_project_db_path`, `get_project_folder` in
  `database/base.py`), so a catalog copied from another data root cannot reach that root's
  files; delete refuses a slug that is not a folder directly inside `projects/`.
- Create, open and inspect are separate. Create allocates a slug whose folder does not
  exist yet. Open (writable) builds the engine, which adds missing columns
  (`_touch_up_schema`, skipped under read-only binds), and renames a legacy `project.db`.
  Listing and inspecting read through `database/inspection.py` (SQLite `mode=ro`): no
  engine, no DDL, no `create_all`.
- Copied folders (`services/project_discovery.py`): a folder in `projects/` without a
  catalog row is a candidate. It is registrable when its name is a canonical slug, it is
  not redirected, `<slug>.db` exists with that exact name and no `-journal`/`-wal`, it
  passes `PRAGMA quick_check`, it holds exactly one `projects` row, and that name
  (case-insensitive) is neither registered nor shared by another candidate. Registration
  re-checks, inserts one catalog row (name, description and `created_at` from the project
  database) and is idempotent. Remove registration deletes the catalog row only.

### Per-Project Database (`<data root>/projects/{slug}/{slug}.db`)

| Category | Tables |
|----------|--------|
| **Core** | projects, stories, load_cases |
| **Result Sets** | result_sets, comparison_sets, result_categories |
| **Elements** | elements |
| **Global Results** | story_drifts, story_accelerations, story_forces, story_displacements |
| **Element Results** | wall_shears, wall_shear_hinges, brace_axial_hinges, quad_rotations, column_shears, column_axials, brace_axials, column_rotations, beam_rotations |
| **Joint Results** | soil_pressures, vertical_displacements, joint_drifts, joint_accelerations, joint_displacements |
| **Pushover** | pushover_cases, pushover_curve_points |
| **Cache** | global_results_cache, element_results_cache, joint_results_cache, absolute_maxmin_drifts, time_series_global_cache |
| **Provenance** | result_materializations |

**Import provenance** (`result_materializations`, `database/models/provenance.py`). Every
committed import unit appends one event, in the transaction that commits its data, through
`MaterializationRepository.record` (`database/repositories/materialization.py`): a failed
event write rolls the data back and a rolled-back import leaves no event. An event holds the
result set (id, its `created_at` and its name when written), the operation, the scope (JSON:
families, load cases, directions), the source files (JSON name and SHA-256, never paths),
the outcome (`partial` when the pushover global importer skipped a failed workbook) and the
code identity from `utils/provenance.py`. The units are: one NLTHA workbook (folder or
direct), one time-history file, one pushover curve file, one pushover global run, one
pushover element or joint file, and one result set restored from a package (`package_restore`,
keeping the package's producer and digest; caches restored, not rebuilt). Renaming keeps
events; `ResultSetRepository.delete` deletes them with the set. An event whose
`result_set_created_at` differs from its set's is a deleted set's (SQLite reuses the highest
deleted id) and is reported as orphaned; a NULL one as unverifiable. Results imported before
the table existed are "Not recorded": the table arrives empty through `create_all` on a
writable open, nothing is backfilled. A database without the table refuses to record
(`ProvenanceUnavailable`), which only an existing-only (SAS) session can meet.
`DataAccessService.get_result_set_history` reads it for the Manage Results "History" view.
Import choices needed to replay an import automatically (`import_options`) are not recorded.

Joint reactions (foundation FZ envelopes) have no dedicated table - they are cached in `joint_results_cache` with `result_type='JointReactions_Max'` / `'JointReactions_Min'`.

**Element caches keep the envelope.** Several records can share one element, story and load
case (the quads of a pier, the hinges and Max/Min step rows of a beam). The element cache
keeps the largest of them (every cached profile quantity is a Max or absolute envelope), the
axial caches the min of Min and the max of Max (`processing/cache_builder.py`), and the
element Max/Min dataset the max of Max and the min of Min. Caches built before 2026-12-11 kept
whichever record came last; re-importing the result set corrects them.

**Wall Shear Hinges** are stored in `wall_shear_hinges`, independently of
`beam_rotations`. They retain the wall, source frame unique name, hinge metadata,
story, load case, and signed Max/Min `U2 Plastic` displacement in millimetres.
Beam hinges continue to use `R3 Plastic` rotations in radians.

**Beam Pushover Hinges** retain `frame_unique_name`, step type, hinge, generated
hinge, and relative distance on each `beam_rotations` record. The source frame
identifier belongs to the result because beam labels can repeat across hosts
and stories. Max/Min rows remain separate and signed; repeated samples within
one hinge/step/case use the signed absolute maximum. The over-height cache uses
absolute maxima across hinges and step types per beam label/story/case.
Imports are scoped to an Elements/Pushover result category. Reimporting selected
cases replaces their records within that category.
Once a result set has scoped beam records, its tables, scatter views, and exports
exclude older unscoped beam rows to avoid displaying both imports together.

The same rule covers every pushover family: story drifts, displacements and forces
carry the set's ("Pushover", "Global") category, element rows (walls, quads,
columns, column shears, braces, beams) its ("Pushover", "Elements") category, and
caches are built from those rows only, so two pushover sets that share case names
stay apart. Rows imported before this (no category) remain visible until their set
is re-imported (`result_set_scope` in `database/repositories/element_results.py`; views,
exports, the element Max/Min datasets (`fetch_records`) and the report's element sections
all apply it).

New databases include the nullable source identifier through model creation;
existing project databases receive this additive column when first opened.
Alembic revision `f3a9b6c2d801` tracks the same change for the development template.
Previously discarded identifiers cannot be reconstructed: older rows show blank
Unique Name values until the source workbook is imported into a fresh result set.

**Brace Axial Hinges** are stored in `brace_axial_hinges`, independently of
brace axial-force rows and the wall/beam hinge models. Brace (`D...`) rows retain
the same hinge identity fields plus signed Max/Min `U1 Plastic` axial
displacement in millimetres; the element cache stores the governing absolute
envelope as `BraceAxialHinges_Displacement`.

### Key Model Notes

**ComparisonSet**: Stores comparison configuration
- `result_set_ids` - JSON array of result set IDs
- `result_types` - JSON array of types to include

**Foundation Results**: No story relationship
- `SoilPressure`: unique_name, shell_object, min_pressure (no story - see Known Limitations)
- `VerticalDisplacement`: unique_name, label, story, min_displacement
- Cache with `result_type='SoilPressures_Min'` or `'VerticalDisplacements_Min'`

**Story-Scoped Joint Results**: one story at a time in the UI
- `JointDrift`: story, label, unique_name, max_drift_x/_y (+ disp_x/_y), stored as ratios, cached as %
- `JointAcceleration`: story, label, unique_name, max_accel_x/_y in **g** (mm/sec2 / 9810, same
  conversion as the global diaphragm accelerations)
- `JointDisplacement`: story, label, unique_name, max_disp_x/_y in **mm** - every joint on the
  'Joint Displacements' sheet, unlike `VerticalDisplacement` (foundation joints only, Uz only)
  or the story-level "Floors Displacements" task that reads the same sheet
- All three keep the larger magnitude across the Max/Min step rows per direction and load case
- Cached as `JointDrifts_X`/`_Y`, `JointAccelerations_X`/`_Y` and `JointDisplacements_X`/`_Y` with
  `shell_object = "<story> - <label>"`; `JointDatasetProvider` splits that back into
  `Story` / `Label` columns so the views can filter per level
  (`JOINT_STORY_SCOPED_PREFIXES` in `services/result_service/providers.py`)

**Pushover Results**:
- `PushoverCase`: Curve metadata (result_set_id, name, direction, base_story)
- `PushoverCurvePoint`: Individual points (step_number, displacement, base_shear)
- Global results reuse story tables, distinguished by `result_set.analysis_type='Pushover'`

**Result Categories**:
- `ResultCategory`: Persistent classification for imported results (used in export discovery and reporting)

**Time-Series** (`TimeSeriesGlobalCache`):
- JSON columns: `time_steps`, `values` (arrays)
- Story ordering: ETABS exports top-to-bottom, query with `.desc()` on `story_sort_order`

---

## 3. Database Connection Management

### Engine Registry Pattern (`database/base.py`)

```python
_project_engines: Dict[str, Engine] = {}

def _get_or_create_engine(db_path: Path) -> Engine:
    engine = create_engine(f"sqlite:///{db_path}", poolclass=NullPool)
    _project_engines[db_path_str] = engine
    return engine

def dispose_project_engine(db_path: Path) -> None:
    """Called on window close and before project deletion."""
```

**Key**: `NullPool` = connections close immediately (critical for SQLite on Windows)

### Schema Creation vs Migrations
- Runtime DBs (catalog + per-project) are created from the models via `Base.metadata.create_all` when opened - the models are the source of truth. A project database runs it once per engine (`init_project_db`), not on every session; disposing the engine resets that, and a failed run is retried on the next session.
- Alembic maintains only the dev template `alembic/migration_schema.db` (gitignored, independent of any data root) as schema history; run `alembic upgrade head` + `alembic check` after model changes.
- Existing per-project DBs pick up new *tables* automatically via `create_all`, but column changes do not propagate. The one exception is `beam_rotations.frame_unique_name`, which `_get_or_create_engine` (`database/base.py`) adds when a database without it is opened.

---

## 4. Configuration System

### Result Type Configuration (`config/result_config.py`)

```python
RESULT_CONFIGS = {
    'Drifts_X': ResultTypeConfig(
        name='Drifts', direction='X', unit='%',
        color_scheme='blue_orange', decimal_places=3
    )
}
```

**Adding new type**: add its config to `RESULT_CONFIGS`. Every config gets a
`GenericResultTransformer` (see Transformer Pattern); write a subclass only when the type's
cache columns need a different filter.

**Color Schemes** (`utils/color_utils.py`):
- `blue_orange` - Default (low=blue, high=orange)
- `orange_blue` - Foundation results (low=orange=critical)

---

## 5. Key Patterns

### Repository Pattern (`database/repositories/base.py`)

```python
class BaseRepository(Generic[ModelT]):
    def get_by_id(self, id: int) -> Optional[ModelT]
    def create(self, **kwargs) -> ModelT
    def delete(self, obj: ModelT) -> None
    def list_all(self) -> List[ModelT]
```

**Specialized**: `ElementResultQueryRepository` for complex aggregation queries

### Service Layer (`services/result_service/`)

**ResultDataService** - Main facade:
- `get_standard_dataset()` - Global results
- `get_element_dataset()` - Element results
- `get_joint_dataset()` - Foundation/joint results
- `get_maxmin_dataset()` - Max/Min envelopes
- `get_comparison_dataset()` - Comparison results, load cases averaged into one series per result set
- `get_load_case_comparison()` - Same comparison split per load case (one panel each)
- `get_result_set_summary()` - Governing value of every cached result type of a result set
  (pure functions in `summary_builder.py` over the datasets above; see §8 Summary view)

**Providers** with per-dataset caching:
- `StandardDatasetProvider` (global/story-based)
- `ElementDatasetProvider` (element-specific)
- `JointDatasetProvider` (foundation/joint; splits story/label for story-scoped types)

### Transformer Pattern (`services/result_service/transformers.py`)

Transformers shape cached wide frames for display; import does not use them.
`ResultTransformer.transform(df, skip_summary)` keeps the type's columns (`filter_columns`),
turns cache keys back into load case names (only the trailing `_{direction}` is removed) and
adds Avg/Max/Min unless `skip_summary` (pushover). `TRANSFORMERS` holds a
`GenericResultTransformer` per `RESULT_CONFIGS` key plus the quad rotation, beam rotation and
soil pressure subclasses, which keep every column; `get_transformer()` raises on an unknown
type. The only consumer is `dataset_builder.py`.

---

## 6. Import Flow

### Standard Import
1. User selects folder → `FolderImportDialog`
2. Scan files → `ImportPreparationService` (parallel with ThreadPoolExecutor)
3. User ticks load cases (Import stays disabled until at least one is ticked) → resolve conflicts
4. Import → `EnhancedFolderImporter` → `ExcelParser` → importers
5. Build cache → `DataImporter._generate_cache()`

Each workbook is one transaction: the deletes of the results it replaces ("replace" in the
existing-data dialog), its inserts and the rebuilt caches of its result set commit together.
A failed workbook, cache step included, rolls back alone, keeps the previous results and is
reported in the import result; the remaining workbooks continue. Import helpers flush and never commit;
`DataImporter.import_all(session)` runs in the caller's transaction. A folder-wide transaction
and a 2 MiB page cache both blocked reads from an open project window once a transaction
spilled (`database is locked`); the workbook connection therefore raises its page cache
ceiling (`WORKBOOK_CACHE_KIB`), measured in plan R8 / experiment E1.

`EnhancedFolderImporter.import_all()` returns a `FolderImportResult`
(`processing/import_stats.py`): the project and result-set ids, taken once (a workbook naming
another raises), record counts summed over workbooks, project load-case and story totals read
from the database, each skipped workbook with its `SkipReason`, the sheets of imported
workbooks that no importer reads, and every prescan or import error as an `ImportIssue`
(workbook, sheet when known, message). Its `outcome` is completed, completed with errors, or
nothing imported. The folder import dialog shows prescan errors before the import starts and
the outcome after it; the main and project windows show the same outcome
(`show_import_outcome` in `gui/dialogs/import_/folder_import_dialog.py`).

**Sheets are read by header.** Every `ExcelParser` sheet reader uses `read_fields()`: each
named field is located in the header row (ignoring case and spaces), so an extra column such
as `Step Number` cannot shift values. A missing or ambiguous column raises naming the
workbook, sheet and field. Numeric fields go through one conversion: a blank cell stays
missing; text or an Excel error cell raises with the workbook, sheet, column and Excel row.
The processors in `result_processor.py` raise on a missing column instead of returning an
empty result. The pushover parsers read sheets by header name through pandas
(`BasePushoverParser._read_sheet`), and the time-history parser (`time_history_parser.py`)
still maps columns by position.

### Time-History Import

Time series attach to an existing NLTHA result set: "Load NLTHA Data" first, then "Load Time
Series" in the NLTHA tab (project header). The import worker (`gui/dialogs/import_/time_history_import_workers.py`) takes the dialog's
scan (the load case of each file) instead of scanning every workbook again, and fails for a
selected file the scan does not cover. Files whose scan failed stay in the dialog's list with
the reason and are not imported. Series of stories that the Story Drifts sheet does not list
are dropped and returned in `TimeHistoryImportResult.dropped_stories`; the completion message
names them per load case. `TimeHistoryImporter.import_file()` commits per workbook, so a later
failure keeps the files imported before it.

The ETABS `Joint Displacements` sheet intentionally drives two independent tasks:
`Floors Displacements` creates global story results, while `Joint Displacements`
creates per-joint UX/UY results. Their handler names must remain distinct. Likewise,
`Hinge States` drives beam `R3 Plastic` rotations, wall-only `U2 Plastic` shear
hinges, and brace-only `U1 Plastic` axial hinges; parser prefix filters (`B...`,
`W...`, and `D...`) keep the three models separate.

### Result package v0

Full-project workbook import uses `ImportService`, separately from ETABS folder
import. The authoritative document shape, storage units, canonical digest rule,
refusal messages and producer guidance live in
[Result package v0](docs/RESULT_PACKAGE.md). The contract is the existing
`IMPORT_DATA` document with seven additive metadata/integrity keys, published as
[JSON Schema 2020-12](docs/contracts/result_package_v0.schema.json).

`import_preview.py` reassembles the chunked document and reports package version,
producer and digest state. Contract refusals disable import in the dialog. A
versioned package needs only its `IMPORT_DATA` sheet; a legacy workbook also needs
`README`, `Result Sets`, `Load Cases` and `Stories`
([workbook rules](docs/RESULT_PACKAGE.md#workbook-rules)).
`ImportService.import_project_excel` validates the file again before project or
catalog creation and before metadata/results writes. A document without
`schema_version` uses the legacy path with a warning; no v0 rule refuses it.
Unsupported versions, missing required fields, wrong storage units and invalid
digests raise the contract's exact `ValueError` message. Import performs no unit
conversion and retains existing unknown-name skips.

Metadata restores identities by name. Category mapping also includes category
type, so Global and Joints categories with the same name remain distinct. Drift
rows recover their omitted category association only from unambiguous existing
max/min records; unresolved rows retain legacy behavior with a warning. This
requires no model, migration or dependency change.

### Foundation Import
- NLTHA and pushover vertical displacements use a populated case-insensitive
  `Fou` sheet first (plain list or ETABS layout). Otherwise, shared detection
  selects `Base` when present or candidate stories with restrained joints.
  Across all exported cases/steps, max(abs(Ux)) and max(abs(Uy)) must be
  <= 0.001 mm and max(abs(Uz)) > 0; invalid/missing values cannot establish
  restraint. Joint names retain first-appearance order.
- Prescan collects explicit or detected foundation joints across files.
  A folder import hands the shared list to each workbook's import, where a
  populated local Fou list still takes precedence. The normal task loop imports
  vertical displacements once, before cache generation, requiring only
  `Joint Displacements`.
- Joint results stored in `JointResultsCache`
- NLTHA `Joint Reactions` imports every joint present on the sheet and writes FZ
  Max/Min envelopes directly to `JointReactions_Max` / `JointReactions_Min` caches;
  a `Fou` sheet is not required.
- `DEFAULT_IMPORT_TASKS` (`processing/import_tasks.py`) is the one list of NLTHA import
  tasks: each names its sheets, its importer (global, element or foundation) and method,
  the result table a replaced load case is deleted from, and its display-cache result
  types. The prescan's sheet map (`TARGET_SHEETS`), the existing-data check
  (`TASK_CACHE_RESULT_TYPES`) and `LoadCaseDataDeleter` derive from it. One
  `DataImporter` runs the tasks; a folder import limits each task to the load cases it
  assigns the workbook (`allowed_load_cases_by_task`), and a task it does not name
  imports nothing.
  Tasks listing alternative sheet names set `require_all_sheets=False`
  (e.g. "Joint Accelerations - Absolute" / "Joint Accelerations")

### Pushover Import (workflow enforced)
1. **Curves First**: Creates result set with name
2. **Global Results Second**: Select existing result set from combo
3. **Joints**: Auto-imported with global results (no separate dialog)

**Critical**: `session.flush()` before cache building

**Direction** comes from the Output Case name: a case is X or Y when that letter appears in it
(case-insensitive) and XY when both do (`utils/pushover_utils.detect_direction`; the parsers
filter with `BasePushoverParser._filter_by_direction` or, for the joint and foundation
parsers, `_filter_by_direction_regex`, pattern `{X|Y}[+-]?`).

A pushover parser gives `None` for a result only when the workbook lacks its sheet
(`BasePushoverParser._extract_if_present`); a sheet that is present but unreadable raises
a `ValueError` naming the file and sheet. The global importer parses each workbook before
adding its rows, so a workbook that fails lands in `stats["errors"]` with none of its rows
kept; the element importers fail as a whole and roll back.

`processing/pushover/pushover_folder.py` holds the two entry points the dialog's workers call.
`scan_pushover_folder()` opens each workbook once and lets every kind's parser read it.
`import_pushover_results()` runs the global importer, then the importers of `IMPORT_STEPS` in
order, each its own transaction (a folder-wide one would lock out readers, see R8 in
`RPS-evidence/docs/REFACTOR_PLAN.md`): one family's failure is added to `errors` and the others still
import. When the outcome has errors, the dialog shows a warning and stays open.

---

## 7. Export Flow

### Context-Aware Export
- NLTHA tab → filters `analysis_type != 'Pushover'`
- Pushover tab → filters `analysis_type == 'Pushover'`, shows Curves option

### Export Process
1. Generate single timestamp
2. Iterate result sets and types
3. Ask `ExportService.get_export_frame(result_set_id, result_type, is_pushover)` for the
   table (it classifies the type with `services.export.utils.classify_result_scope()`), or
   `get_curve_frames(result_set_id)` for one table per pushover curve case
4. Write files: `{result_set}_{type}_{timestamp}.xlsx`

The frame provider is shared by combined Excel, per-result-set Excel, CSV, and
single-result exports; the comprehensive export worker only names and writes the tables
(`export_display_name()` drops `_Min` from joint types except joint reactions). This keeps
every configured/cache-backed family on the same route, including wall shear hinges, brace
axial hinges, joint reactions, joint drifts, joint accelerations, and joint displacements.
Pushover curves write one CSV per case. In every mode a type without data, and a result set
without curves, is listed as skipped; a type that fails is an error.
Every path asks for pushover data in the Pushover tab (`ExportOptions.is_pushover`), so a
pushover file has the same columns in Excel and CSV: no Avg/Max/Min, except the Max of
global drifts, forces and displacements.

Full-project workbooks write global, element, and joint cache result sheets for
every selected result set. Multiple-set sheets are prefixed with the result-set
name, and all workbook exports use collision-safe 31-character worksheet names.
`IMPORT_DATA.cache_data` serializes all three cache scopes so joint results survive
an export/re-import round trip.

### Result package workbook and sidecar

`ImportDataBuilder` attaches v0 fields and computes the local SHA-256 digest after
assembling the existing metadata, normalized rows, cache rows and result-sheet
mapping. It writes compact JSON in 30,000-character `import_metadata` cells on the
hidden `IMPORT_DATA` sheet. `ProjectExcelExporter` writes that same document to
`<stem>.result-package.json`; desktop import still accepts the workbook.

The README worksheet remains first and adds `Package:` (schema version) and
`Digest:` (first twelve digest characters). Result-sheet contents and existing
document keys retain their representation. The sidecar is written first, then a
completed temporary workbook replaces the destination. Handled failures roll
back the sidecar, preserving an existing pair, and success names both files.

The [Typical DES fixture and round-trip test](docs/RESULT_PACKAGE.md#typical-des-fixture-and-round-trip-r4)
exercise the actual folder importer, project runtime, export and workbook import
using disposable databases. They verify the ten represented tables and compare
document bytes with only producer/timestamps masked. The committed workbook/JSON
pair is available for OPS to vendor. The vendored
[OPS pilot pair](docs/RESULT_PACKAGE.md#ops-pilot-fixture-r5) imports unchanged and
its RPS re-export validates against the schema.

**Type Expansion**:
- Global: `Drifts` → `Drifts_X`, `Drifts_Y`
- Element: Query cache for `_V2`, `_V3`, `_R2`, `_R3` variants
- Joint: Query for `_Min`, `_Max`, `_Ux`, `_Uy`, `_Uz` variants (incl. `JointReactions_Max`/`_Min`)

---

## 8. UI Architecture

### Main Structure
- `MainWindow` → Project grid → `ProjectDetailWindow`
- **3-panel layout**: Browser (25%) | Content (75%)
- `ProjectDetailWindow` delegates to `window_view`, `event_handlers`, `view_loaders`, `dataset_loaders`, `import_actions`, `export_actions`, `project_data`

### Window Chrome (`gui/window_chrome.py`)

`MainWindow` and `ProjectDetailWindow` have no native caption; their header row is
the caption and ends with minimize / maximize-restore / close (`WindowControls`).
`install_window_chrome(window, header)` must run before the first show. Dialogs get
a title row automatically (see below).

- On the native Windows platform the window is `FramelessWindowHint`, then the caption
  and thick-frame styles are restored and one pixel of DWM frame is extended, so
  resizing, Aero Snap, animations, Alt+Space and the shadow stay native.
- One application-wide `QAbstractNativeEventFilter` answers `WM_NCCALCSIZE` (whole
  window is client; a maximized window is clipped to the monitor work area) and
  `WM_NCHITTEST` (resize edges, then the header as `HTCAPTION` except over buttons
  and other interactive children).
- The buttons post `WM_SYSCOMMAND` like native caption buttons. Qt 6.11's
  `showNormal()` cannot restore a frameless window that was maximized at its first
  show, which both windows are.
- Elsewhere (WSL/X11, the offscreen test platform) the native frame is kept and the
  controls stay hidden.
- Dialogs: `install_dialog_chrome_filter(app)` (called in `main.py`) installs an
  application event filter that runs `install_dialog_chrome` on every `QDialog`
  window (not `QFileDialog`) at its first `Polish` while still hidden. Qt creates a
  dialog's native window before polishing it, so setting the frameless flag there
  recreates the hidden window. The `DialogTitleBar` is an overlay, not a layout
  item: the dialog layout's top margin moves below it, which also covers
  `QMessageBox`. The `rpsDialogChrome` property marks a handled dialog; a dialog with
  its own title row (`ReportWindow`) sets it and calls `install_window_chrome`
  with `minimize=False`. A dialog not yet sized at `Polish` (one that measured its
  content while being built) decides maximize at its first show.

### Semantic Icons (`gui/icons/`)

- `registry.py` loads canonical IDs, reviewed paths, optical sizes, revisions and
  provenance from `resources/icons/manifest.json`. `svg.py` validates the small
  monochrome XML contract and tints only paint tokens, preserving `none`.
- `qt_adapter.py` creates a `QIconEngine` after QApplication exists, on its GUI
  thread. The guard queries the application's existing thread with
  `isCurrentThread()`, avoiding adoption of foreign Python worker threads. It
  renders logical sizes at the requested DPR, with explicit mode/state
  foregrounds. A bounded 256-entry raster cache includes asset content/revision,
  size, DPR and color; palette/DPR events clear it. `IconColors.tabs()` matches
  the existing tab foregrounds. Explicit color sets should be rebuilt if their
  owning surface changes palette.
- Source and PyInstaller paths resolve the same `resources/` layout using
  `_MEIPASS` in a frozen build. Missing/invalid artwork raises in development;
  frozen builds log the failure and show a visible diagnostic glyph. QtSvg is an
  explicit packaging import. Frozen-path tests do not replace an executable test.
- `result_bindings.py` is Qt-independent and maps all 47 current configured keys
  exactly. Its IDs express meanings, not approval or asset availability. Unknown
  keys return None. The map never selects units, transforms values or infers signs.
- `tree_binding.py` decorates existing structured tree data after construction.
  It preserves UserRole, sentinels, flags and signals, including Pushover's exact
  human-readable dispatch keys. It never interprets user names. Quantity glyphs,
  disclosure and report checkboxes occupy independent slots.
- `qss.py` writes validated, tinted SVGs to a private process directory for native
  Qt marks; Qt rasterizes them at the current display scale. Both QIcon and QSS
  paths log a visible diagnostic glyph for missing assets in frozen builds.
  `widget.py` paints non-interactive warning/brand slots at their current DPR.
- The regex loader and redundant painter icons are removed. Playback changes only
  labels/icons; its timing and position logic is preserved. `icon_utils.py` handles
  the existing brand separately, including the multi-size `RPS.ico`. No database,
  processing, result configuration or export computation is changed by this work.
- The audit matches HEAD `487bf457`; the pre-existing local 2.24 working tree adds
  joint quantities and wall/brace hinge displacements absent from the 2.23 audit.
  These are mapped separately. The revised pilot family was approved on 2026-10-15;
  extension provenance and rejected concepts are retained in `../RPS-evidence/input/icon-review/`.

Verification: `tests/gui/test_semantic_icons.py` exercises paint tokens, all Qt
modes and checked states, fractional DPRs, missing/invalid assets, bounded caching,
GUI-thread enforcement, frozen paths, quantity distinctions, callbacks and native
checkbox separation. `test_icon_integration.py` covers actual report inclusion,
playback, exact names and context-menu routing. The 291-node before/after fixture
retains all dictionaries/flags and all 160 signal tuples exactly.

`pipenv run python src/main.py --verify-icons <directory>` renders every asset
at 16/18/20/24 logical pixels, four DPRs and eight mode/state combinations without
opening databases. The same `RPS.exe --verify-icons <directory>` command verifies
frozen resources. `scripts/preview_icons.py --out <directory>` adds isolated
project-card and result-tab fixtures. See `resources/icons/README.md` for packaging
and verification commands. Physical monitor transfers remain a manual gate.
Prompts, scans, rendering sheets, test logs and baseline snapshots in
`../RPS-evidence/input/icon-review/` are review evidence, not runtime assets or engineering validation.

Verified migration checkpoint (2026-10-15): 107 SVG policy checks; 7,040 renders
of 55 IDs in source and in the actual PyInstaller Windows executable copied to a
temporary directory outside the checkout. All 109 packaged manifest/art/brand
files match source hashes. Normal packaged startup also ran with an isolated empty
catalog. The full regression run passed 976 tests; the subsequent final GUI run
passed 267 including the added header regression. New modules pass Black/Flake8;
the 27-file baseline comparison introduces no lint diagnostics. Repository-wide
formatting/lint still have pre-existing findings. Detailed evidence is in
`package-verification.json`, `package-startup.json`, `full-tests-final.log`,
`gui-tests-final.log`, `svg-policy-final.json` and `lint-delta.json` under the review
directory. The hygiene check requires its documented `RPS_HYGIENE_ALLOW=input`
setting for the user-supplied handover directory. No physical-monitor or human
engineering-project acceptance is claimed.

### Key Widgets
- `StandardResultView` - Table + Plot (directional results)
- `ComparisonResultView` - Multi-series comparison, two modes (see below)
- `ComparisonLoadCaseGrid` - Small-multiples page, one panel per load case
- `MaxMinDriftsWidget` - Max/Min tables + plots
- `AllRotationsWidget` - Scatter of every rotation or wall shear-hinge displacement
  data point, binned by story
- `SoilPressurePlotWidget` - Joint scatter/histogram (soil pressures, vertical
  displacements, joint reactions, joint drifts, joint accelerations, joint displacements)
- `PushoverCurveView` - Capacity curve visualization
- `TimeSeriesAnimatedView` - 4 building profiles, a base acceleration plot with a time marker,
  playback controls

### Point Inspection (`gui/components/point_inspector.py`)

`PointInspector` adds an "Inspect" toggle to the individual-data-point scatters
(all-rotations, joint scatter, and their comparison variants). Hovering highlights
the nearest point and shows its value plus the host identification.

```python
self._crosshair = HoverCrosshair(self.plot_widget)   # first: the inspector chains onto its hover hook
self._inspector = PointInspector(self.plot_widget)
...
self.plot_widget.clear()
self._inspector.begin_plot()                          # re-attach overlays, forget old points
self._inspector.add_points(scatter_item, payloads)    # one dict per plotted point
```

Payloads are built by `build_row_payloads()` from `ROTATION_IDENTITY_FIELDS` /
`JOINT_IDENTITY_FIELDS`; only columns present in the dataset are shown, and a value
repeated under two names is shown once. Overlay items carry `HIGHLIGHT_ITEM_NAME` /
`READOUT_ITEM_NAME` so they can be told apart from data layers.

The scatters share `gui/components/scatter_parts.py`: `HoverCrosshair` (re-attach it with
`reattach()` after `plot.clear()`), `ResultSetLegend` (also used by the averaged comparison plot),
the scatter result-set palette and `joint_value_label()`. Import dialogs share
`gui/components/load_case_checklist.py` and `CloseGuard` (`gui/dialogs/import_/close_guard.py`),
which keeps a dialog open while its worker runs.

### Plot Images and Table Copy

- `create_plot_widget()` (`gui/components/plot_factory.py`) installs `PlotImageMenu`
  (`gui/components/plot_image_export.py`) on every plot: a context menu (right-click, Menu key,
  Shift+F10) with "Copy image" and "Save image as..." (PNG). The image renders the plot's
  export root: the nearest ancestor with the `plotExportRoot` property set (the standard,
  comparison and Max/Min views set it on the container holding the plot and its external
  legend), otherwise the plot itself, at max(2x, device pixel ratio) with a matching DPI. A
  failed write or an empty plot is reported in a message box.
- `ClickableTableWidget` (`gui/components/results_table_header.py`) owns a `TableClipboard`
  (`gui/components/table_clipboard.py`): "Copy table" / "Copy column" in the context menu and
  Ctrl+C once the table has focus (click focus). The text is tab-separated with the header
  row and CRLF row ends, in the displayed (sorted) order, without hidden rows or columns; an
  absent value ("-" or an em dash) is copied as an empty cell.

### Results Tree Keyboard and Filter

- A click, a programmatic selection and a keyboard move each load a view exactly once. Enter
  loads the current item; an arrow-key move loads the item reached after
  `KEYBOARD_LOAD_DELAY_MS` (200 ms) without another move (`gui/tree_browser/browser.py`).
- The filter box under the Results title (Ctrl+F, window-scoped; Esc clears and returns to
  the tree; Enter or Down moves to the tree) is a `TreeFilter`
  (`gui/tree_browser/tree_filter.py`): case-insensitive substring match on the item text,
  keeping matches with their ancestors and subtrees. It changes expansion with the tree's
  signals blocked, restores the earlier expansion when cleared, and is reapplied after a
  tree rebuild. No match replaces the tree with a "No matches" label.
- The project grid (`gui/project_grid_widget.py`) filters by a substring of the name or
  description and sorts newest first or by name, over the list it already holds. Ctrl+F in
  the main window opens the Projects page and focuses its filter box; Esc clears it, Enter or
  Down moves to the first card.

### Summary View

Each result set (NLTHA and pushover) has a Summary leaf first in its tree. The loader
(`gui/project_detail/loaders/summary.py`) asks `ResultDataService.get_result_set_summary()`;
`services/result_service/summary_builder.py` computes, for every result type and direction
the set caches, the signed value of largest magnitude across locations and load cases, its
location and load case, the mean over load cases at that location (NLTHA only) and the number
of contributing load cases, from the same datasets the views use. Labels, units and decimals
come from `RESULT_CONFIGS`. A type whose data cannot be read fails the view with a
`SummaryError` naming it; a cached type without a summary definition is an error, not a
missing row. No engineering limits are involved.

### Story-Scoped Joint Views

Joint drifts, joint accelerations and joint displacements are plotted and tabulated
one story at a time.
The story combo lives in the content header (`ContentArea.set_story_options()`), is
hidden by `hide_all()`, and is shared by the plot and the table - so the level picked
on one carries to the other, and across result types. State is `window.current_joint_story`
and `window.story_joint_view`; `STORY_JOINT_VIEWS` in `gui/project_detail/loaders/foundation.py`
maps each result type to its title, axis label and status noun.

### Comparison Sets

- **Shared result types only**: a type stored on the set but missing from one of its
  result sets is dropped rather than drawn as an empty section
  (`comparison_builders.shared_result_types()`, fed by the browser's
  `available_result_types`). The creation dialog greys the same types out live as the
  result-set selection changes.
- Story-scoped joint results are compared on one cache type per result set: the X
  direction for NLTHA sets, `Ux` for pushover joint displacements
  (`loaders/comparisons.py`); an unknown type is an error.
- The ratio column is last / first result set with data (e.g. MCE/DES)
  (`services/result_service/comparison_builder.py`).
- **Two modes** in one window: *Average* (table + one line per result set) and
  *By load case* (a scrollable grid of panels, one per load case). Panels share one
  x-range so they read against each other, keep the averaged plot's proportions, and
  reflow between 1 and 4 columns to fit the width.
- Wall shear hinges provide both an all-displacements comparison and a per-wall
  displacement-over-height comparison. Joint reactions provide separate
  compression (`JointReactions_Max`) and tension (`JointReactions_Min`) scatters.

### Browser Hierarchy
```
Results
  └─ DES (result set)
      ├─ Summary (governing value of every stored result type)
      ├─ Envelopes
      │   ├─ Global Results (Drifts, Forces, etc.)
      │   ├─ Elements
      │   │   ├─ Walls → Wall Shear Hinges → All Displacements
      │   │   │                            └─ Wall → Displacement | Max/Min
      │   │   ├─ Braces → Axial Hinges → All Displacements
      │   │   │                         └─ Brace → Displacement | Max/Min
      │   │   └─ Walls, Columns, Braces, Beams (other element results)
      │   └─ Joints
      │       ├─ Soil Pressures / Vertical Displacements / Joint Reactions
      │       ├─ Joint Drifts        → X/Y Direction → Plot | Table (story-scoped)
      │       ├─ Joint Accelerations → X/Y Direction → Plot | Table (story-scoped)
      │       └─ Joint Displacements → X/Y Direction → Plot | Table (story-scoped)
      └─ Time-Series
          └─ TH02 (load case)
              └─ Global → X/Y Direction
  └─ COM1 (comparison set)
      └─ Global/Elements/Joints → ComparisonResultView
```

The tree shows only sections with data: a branch whose result type is not in the set's
`available_result_types` (built from the caches) is not drawn, and a header left without
children is removed. A set with no availability entry has no data. Pushover sets keep the
"No X curves imported yet" placeholders, which point to the required import order.

### PDF Reports (`gui/reporting/`)
- `ReportWindow` - Modal dialog with checkbox tree + A4 preview
- `PDFGenerator` - High-quality PDF at 300 DPI
- `pdf_section_drawers.py` - Print renderers for beam and column rotations and soil pressures;
  other element and joint sections are drawn by the preview's `ReportPageBuilder`, recorded
  into a `QPicture` and replayed scaled, so the PDF matches the preview
- One section per page, debounced rendering
- Sections offered (`report_checkbox_tree.py`, data from `report_section_loader.py`): global
  results per direction; element results, including wall shear hinges and brace axial hinges
  (keyed by generated hinge and relative distance, so an element's hinges stay apart); joint
  results: soil pressures, vertical displacements, joint reactions (compression and tension,
  signed) and joint drifts, accelerations and displacements per direction
  (`REPORTABLE_JOINT_TYPES`). Joint tables carry Avg/Max/Min in the sign of the load cases,
  except soil pressures, which the report keeps in magnitudes (marked `TODO` in the loader);
  pushover result sets also get a Pushover Curves section (base shear against displacement)
- Pushover sections use the app's load-case shorthands (Px1, Py1, ...) with a key under the
  section title; the loader renames copies of the data once for the preview and the PDF, and
  a case without a shorthand is an error
- Tables print the result type's `decimal_places`. Past 20 stories, 11 table load cases or 12
  plotted lines the page says what it shows ("20 of 34 stories shown (largest values)");
  the stories kept are those with the largest absolute values, in building order
- Selected sections without data are named in the preview and confirmed before export or
  print; a print painter that fails to start is reported as a failure

---

## 9. Story Ordering

| Context | Field | Notes |
|---------|-------|-------|
| Global | `Story.sort_order` | From "Story Drifts" sheet (0=bottom) |
| Per-Result | `<result>.story_sort_order` | Excel row order (0=first row) |
| Time-Series | Query `.desc()` | ETABS exports top-to-bottom |
| Quad Rotations | Always global order | Excel sorted by element name |

---

## 10. Testing

- **1,374 tests** as of 2026-12-09 (collected per directory)

| Area | Tests |
|------|-------|
| `tests/processing/` | 390 |
| `tests/gui/` | 447 |
| `tests/utils/` | 75 |
| `tests/services/` | 265 |
| `tests/database/` | 46 |
| `tests/config/` | 19 |
| `tests/integration/` | 62 |
| `tests/` root | 70 |

Feature-level suites worth knowing about:
- `tests/processing/test_joint_drifts.py`, `test_joint_accelerations.py`,
  `test_joint_displacements.py` - parse -> import -> cache -> dataset
- `tests/processing/test_joint_reactions.py`, `test_wall_shear_hinges.py` -
  reaction cache merging and wall-only hinge parse -> import -> dataset separation
- `tests/gui/test_story_joint_views.py` - story selector, shared selection across views
- `tests/gui/test_point_inspector.py` - payload assembly and hover behaviour
- `tests/gui/test_comparison_set_dialog.py` - result types offered vs greyed out
- `tests/gui/test_comparison_load_case_grid.py`, `tests/services/test_load_case_comparison.py` - per-load-case mode

Tests needing full real-project workbooks take the `project_workbook` fixture (`tests/conftest.py`): they read `RPS_LOCAL_DATA/test_input/...`, skip when it is absent and fail when a file's fingerprint changes, so the suite runs on a clean checkout; CI covers the same behaviours with the trimmed fixtures in `tests/resources/`.

---

## 11. Extension Points

### Adding Result Types
1. `RESULT_CONFIGS['NewType'] = ResultTypeConfig(...)`
2. Only if its cache columns need another filter: subclass `GenericResultTransformer` and add it
   in `_build_transformer_registry()`

### Adding UI Views
1. Create widget extending `QWidget`
2. Add to `gui/project_detail/content.py` in `build_content_area()` and `ContentArea`
3. Map the tree's result type to (content-area show method, loader) in
   `view_loaders.SELECTION_VIEWS`; families of similar views are tables there
   (`POINT_VIEWS`, `COMPARISON_POINT_VIEWS`, `JOINT_VIEWS`, `STORY_JOINT_VIEWS`) with one loader each
4. Optional: add convenience wrappers in `gui/project_detail/dataset_loaders.py`

### Adding Import Sources
1. Extend `BaseImporter`
2. Implement `import_all()` method
3. Use `session_scope()` for transactions; helpers it calls flush and never commit

---

## 12. Performance

**Caching**:
- Cache tables: Wide format, indexed by result_set_id
- `ResultDataService` providers: up to 100 datasets each (`RPS_MAX_CACHE_SIZE`), least recently
  used evicted first

**Bulk Operations**:
- `bulk_create()` for batch inserts
- One commit per workbook (folder import) or per package import

**Lazy Loading**:
- Browser doesn't query until node clicked
- Datasets cached until invalidated

---

## 13. Known Limitations

- Single-user desktop app (no concurrent access)
- SQLite limits (no server-side processing)
- Time-series: global results only (element-level future)
- `Element.unique_name` generally holds the label, not the ETABS numeric id;
  beam, wall-shear, and brace-axial hinge results retain their source frame id separately.
- Soil pressures drop Story and Global X/Y/Z at import (parsed, then discarded - no columns for them)
- Joint accelerations and joint displacements import UX/UY only; UZ and the rotational
  components are ignored
- Custom window chrome: no Windows 11 snap-layout flyout on the maximize button, and a
  maximized window leaves no edge to reveal an auto-hide taskbar
- Project databases imported before 2026-12-09 from workbooks whose Joint Displacements,
  Joint Reactions, Joint Accelerations, Joint Drifts or Soil Pressures sheet carries a
  'Step Number' column hold values shifted by one column; re-import them. Before 2026-12-11 the
  other folder-import sheets were still read by position, so such a workbook could import
  nothing from them without an error (e.g. no story drifts). Every `ExcelParser` sheet is now
  read by header name (`read_fields`, §6); the time-history parser still reads by position.
- Pushover joint displacements imported before 2026-12-11 were cached under
  `"<story>-<label>"` instead of `"<story> - <label>"` and do not display; re-import them.
- Element profile caches built before 2026-12-11 kept the last record per element, story and
  load case rather than the envelope (§2); re-import the result set.
- A `Diaphragm Accelerations` sheet with Step By Step rows only (no Max/Min step types) imports
  no story accelerations (`result_processor.py` needs both Max and Min rows), without an error.
- Rows with a blank Story or Output Case are dropped without a message.

---

**For commands and conventions, see AGENTS.md**
**For design patterns, see DESIGN.md**
