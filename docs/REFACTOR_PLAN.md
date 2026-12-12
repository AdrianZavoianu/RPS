# Refactor plan: whole codebase (`/refactor general`)

Status: **implemented through R21** (see [Results](#results)) and merged to `main` in
`508d3b4`. Written 2026-12-09 against `main` @ `8a9fc77`
("Before refactor"). Produced by a `/partner-plan` run (two independent proposals, cross-critique,
one reconciliation round; see [Partner record](#partner-record)). File and line references are
valid at `8a9fc77` and shift once `ui/integration` is merged (stage S0).

Evidence marks used below: **(R)** reproduced by running code against disposable data,
**(V)** read in the source by the coordinator or by Codex, **(A)** reported by a read-only audit
pass and to be re-read when the item is executed.

## 0. How to execute this plan

Runs on Windows in this repository with `pipenv`. Read `AGENTS.md`, `ARCHITECTURE.md`, this file,
then only the modules a stage names.

- Branch `refactor/general` from `main` after S0; one branch or lane per stage item; small
  imperative commits; nothing is pushed or merged without the owner asking.
- Gate at every commit (after S1 makes it green):

  ```powershell
  $env:QT_QPA_PLATFORM = "offscreen"
  pipenv run pytest                       # baseline: 1,183 passed, 1 failed (hygiene, see R3)
  pipenv run flake8                       # zero findings after S1
  pipenv run black --check src tests
  pipenv run python scripts/layering_audit.py --strict --disallow gui:database   # after S3
  ```

- A structural change (S5) starts with a committed characterization test that passes on the
  untouched code. No characterization, no change.
- A deletion follows the [deletion contract](#deletion-contract).
- A stage that changes packaging or dependencies also passes the frozen-build smoke in §4.
- Suitable for `/codex-team`: lanes are listed with owned paths; at most two at a time.

## 1. Selected approach and rationale

**Summary.** The layering is sound: there are no import cycles, `database`/`config`/`utils`
import nothing upward, and GUI reads go through services. The work that pays is not a
restructure. In order of leverage it is: (1) defects at the import boundary that can store wrong
or partial engineering data; (2) roughly 4,000–5,000 lines with no production caller, plus the
tests that only pin them; (3) failures that are swallowed or shown as success, against the
fail-fast rule; (4) two measured, cheap performance problems; (5) a bounded set of clone
families, each consolidated only behind a characterization test. Correctness and deletion come
first because they are small, independently verifiable, and shrink everything after them.

### Findings, ranked by leverage

**R1. Bind result sheets by header, not by column position · impact high · effort S**
- Where: `src/processing/excel_parser.py:349-365` (joint displacements; consumers at `:316`,
  `:818`, `:870`), same pattern at `:649-657` (joint reactions FZ) and `:932-943` (joint
  accelerations) (V); also `:722-740`, `:993-1006` (A).
- Problem: columns are selected by index and renamed afterwards. A workbook with a `Step Number`
  column shifts every value: with `Step Number=42, Ux/Uy/Uz=11/22/−33` the readers returned
  horizontal `42/11` and vertical `+22` (R). `ARCHITECTURE.md` §13 lists it as a known limitation;
  it flips the sign of a foundation displacement.
- Change: select the required fields by header name, normalise the supported spellings, raise on
  a missing or ambiguous field of a present sheet; keep the absent-sheet result, the magnitude
  rule and the signed foundation minimum.
- Risk/notes: future imports of affected workbooks produce different (correct) values. Existing
  project databases imported from such workbooks keep the shifted values until re-imported; the
  plan does not touch stored data. One regression per sheet with both layouts.

**R2. Delete code with no production caller · impact med-high · effort S**
- Where (each item is deleted only under the [deletion contract](#deletion-contract)):
  - `src/gui/reporting/renderers/` (5 files, 1,149 lines; unreachable from `main`) (V). The
    earlier decision to keep `renderers/plot_renderer._nice_ticks` separate is moot.
  - `src/gui/helpers/` (273), `src/gui/components/import_dialog_base.py` (304),
    `src/gui/dialogs/load_case/sheet_conflict_dialog.py` (392),
    `load_case_selection_dialog.py` (360): tests only (V).
  - `src/gui/results_plot_widget.py:302-431` (three plot methods never called) (V).
  - `src/gui/project_detail/window.py:215-278` (16 of 19 forwarders), `dataset_loaders.py:10-144`
    (20 of 23 wrappers), unused repository attributes and view aliases on the window,
    `click_handlers.py` branches for item types no builder produces,
    `maxmin_drifts_widget.py:618-704`, six unused `FormStyles` methods, the 13-site
    `window.data_service or DataAccessService(...)` fallback (A).
  - `src/processing/pushover/pushover_registry.py` (199; referenced only by two `__init__`
    files and its own test) (V); the test-only part of `cache_builder_config.py` (427 total;
    the four global configs resolved at `cache_builder.py:290-297` stay) (A);
    `result_processor.py:917-1029`; `import_preparation.py:262-344`;
    `folder_importer.py:217-223, 294-315, 831-869`; `_detect_conflicts_in_selection` (`:611`)
    together with the `conflict_resolver`, `selection_provider` and `parent_widget` parameters
    that no production caller passes (V).
  - `src/services/import_results.py` (260) and `import_service.py:160-223`, after the four
    storage-unit assertions at `tests/services/test_result_package.py:282-294` are ported to
    the live JSON importer and `docs/RESULT_PACKAGE.md:16-19` is repointed (V).
  - ≈290 lines of `services/export/service.py:489-729`, five `DataAccessService` methods (one
    calls a repository method that does not exist), 12 repository methods, unused session
    helpers, test-only utilities in `utils/` (A).
  - `scripts/check_cache.py`, `check_load_cases.py` (cannot run: `sys.path` points at
    `scripts/src`) and the three one-off `migrate_*` scripts (owner decision, 2026-12-09).
- Problem: readers and every later change pay for code that cannot run; three of these modules
  are advertised as patterns in `CLAUDE.md`/`ARCHITECTURE.md` and steer new work into dead ends.
- Change: delete, with the tests that exercise only the deleted code and the re-exports; fix
  the docs that describe them.
- Risk/notes: the test count drops; each commit message lists deleted symbols and tests.

**R3. A gate that can pass · impact med · effort S**
- Where: `scripts/check_repo_hygiene.py:17-36` rejects `.worktrees`, so the suite is red wherever
  lane worktrees exist (R); `pipenv run flake8` at the root reports 1,289 findings because it
  lints the worktree copies, 199 without them (174 in `src tests`, 25 in `scripts`) (R);
  `pyqt6-tools` (`Pipfile:21`) is unused and breaks `pip check` (R); `.gitignore:16,25` ignore
  the tracked `Pipfile.lock` and `RPS.spec`; `pyproject.toml` configures isort and mypy, which
  are not installed; no CI.
- Change: exclude `.worktrees` in the hygiene script, flake8 and black; clear the lint findings
  in path-owned batches after the deletions (add the real `QPainter`/`MaxMinDataset` imports for
  the ten annotation-only F821s; keep side-effectful calls behind unused assignments); remove
  `pyqt6-tools` so that the `Pipfile.lock` diff shows only the removed packages; drop the two
  stale `.gitignore` entries and the unused isort/mypy configuration with its `CONTRIBUTING.md`
  lines; add a `windows-latest` workflow running the gate (owner decision) and allow `.github`
  in the hygiene script.
- Risk/notes: every `Pipfile` entry is `"*"`; a lock regeneration that moves PyQt6, pandas or
  SQLAlchemy is rejected.

**R4. Result cache: invalidation and comparison order · impact high · effort S**
- Where: `src/services/result_service/service.py:712-717` (`invalidate_all` skips
  `_load_case_comparison_cache`), `:731-741` (`_key_matches` tests `list/tuple/set`, keys hold a
  `frozenset`), `:586-595` (key uses `frozenset(result_set_ids)` while
  `comparison_builder.py:149-156` computes last/first in list order) (V, order effect R);
  `story_loader.py:16-22` never reloads stories (A).
- Problem: after a re-import the "By load case" comparison can show old values; a comparison
  requested as `[B, A]` after `[A, B]` returns the ratio of the first request.
- Change: targeted invalidation stays (seven live call sites) and is fixed; both invalidators
  clear the load-case comparison cache and reload stories; the comparison key is the ordered
  tuple; `invalidate_joint_dataset` (no caller) goes under R2.
- Risk/notes: `tests/services/test_result_cache_invalidation.py` uses tuple keys and passes
  against the bug; rewrite it with real key shapes and add the reversed-selection regression.

**R5. Fail loud · impact high · effort S–M**
- Where: `src/config/result_config.py:471-473` and `src/processing/result_transformers.py:159-161`
  return the Drifts entry for an unknown type (V); production reaches it for per-pier quad
  rotations (A). Pushover `_parse_direction` methods turn any exception into `None`, which
  importers skip (A). `pushover_global_import_dialog.py:788-826`,
  `time_history_import_workers.py:117`, `gui/export/comprehensive_worker.py:200-203, 388-390,
  544-547` report success or "no data" on failure (A). Both windows hide the status bar
  (`project_detail/window.py:157`, `main_window.py:91`) that 111 `showMessage` calls write to
  (V). `comparison_builder.py:120, 278, 433, 584` swallow exceptions without logging;
  `project_service.py:163-187` shows a broken database as an empty project (A).
- Change: an unknown result type raises and the missing quad mapping is added; a parser returns
  `None` only for an absent sheet; import and export workers return an outcome with an `errors`
  list, and a non-empty list gives a warning in a dialog that stays open; `ContentArea` gets one
  inline message state used by every loader; comparison series keep partial results with the
  existing banner, while an exception is logged with its traceback and shown as a failure for
  that series.
- Risk/notes: workbooks that "worked" may now report errors; run the `test_input/` folders
  before merging and triage with the owner. `tests/config/test_result_config.py:34` pins the
  fallback and changes deliberately.

**R6. PDF report prints the sections the preview shows · impact high · effort S**
- Where: `src/gui/reporting/pdf_generator.py:262-305` handles only Beam/Column rotations and
  `SoilPressures_Min` (V); other element and joint sections reach the PDF as a title (R,
  offscreen render); `report_checkbox_tree.py:365-374` offers six story-scoped joint types that
  have no loader (A).
- Change: route generic element and joint sections through the drawer the preview already has
  (`report_page_builder.py:288-337`); stop offering types without a loader.
- Risk/notes: the test asserts a body label and a plotted value below the heading; an ink count
  passes on a title-only page.

**R7. Package import is one project transaction · impact high · effort M**
- Where: `src/services/import_service.py:107-118`; separate commits at
  `import_metadata.py:93` and `import_database_json.py:382`; `BaseRepository.create` commits per
  row (`src/database/repositories/base.py:20-25`) (V). A failure on the first drift insert of
  the OPS pilot left 1 result set, 13 stories, 1 load case and 0 drifts (R).
- Change: `create` becomes add + flush (the five `get_or_create` methods inherit it); the
  operation that owns the write commits; `project_service.py:92` gains its commit; metadata and
  payload share one session and commit once. Read scopes are untouched.
- Risk/notes: validation still refuses before any write; a receipt-staging failure after a
  successful commit still reports that the import succeeded (`docs/RESULT_PACKAGE.md:360`).
  The 28 import call expressions do not change; one base method and one caller do.

**R8. Folder replacement cannot lose existing results · impact high · effort L**
- Where: `src/processing/folder_importer.py:659-723` deletes every replaced (task, load case)
  for all files up front and `data_deleter.py:132` commits, before the file loop at `:732`;
  handlers commit mid-file (`selective_data_importer.py` ×5, `element_importer.py` ×9,
  `foundation_importer.py` ×6; also `cache.py:206`) (V). An injected reader failure removed the
  existing drift, left its cached value and reported zero files (R).
- Change: one enclosing project transaction per folder import; a savepoint per workbook holding
  that workbook's deletes and inserts (ownership derived from `PrescanResult.file_load_cases`
  in sorted order, the sheet-conflict winner and the keep/replace choice); a failed workbook
  rolls back and independent files continue; caches rebuild once from the resulting state; a
  cache failure rolls back the batch; inner commits on these paths are removed.
- Risk/notes: SQLite savepoints need an explicit `BEGIN` on the connection (with plain
  `Session.begin()` a released savepoint survived an outer rollback) (R). Nothing is published
  until the end, see experiment E1. Ships before R15.

**R9. Pushover rows belong to a result set · impact high · effort S–M**
- Where: inserts without `result_category_id` at
  `src/processing/pushover/pushover_global_importer.py:262-268, 301-307, 340-346` (V) and in the
  column and column-shear importers (A); cache queries filter by load case only (`:486-494`) (V);
  only the beam importer deletes before insert (`pushover_beam_importer.py:108-117`).
- Problem: two pushover result sets with the same case names, or a re-import, mix rows.
- Change: new imports write the category (existing nullable column, no schema change), cache
  queries filter by it, imports delete before insert. Rows already stored without a category
  stay visible until their result set is re-imported (owner decision, the rule the beam
  importer follows).
- Risk/notes: regression with two result sets sharing a case name, distinct sentinel values,
  scoped and NULL rows, and a re-import.

**R10. Display and GUI defects · impact med-high · effort S each**
- `src/processing/result_transformers.py:20-49` strips the direction suffix anywhere and keeps
  the last `_` token: `MCE_X_01_X` and `MCE_Y_01_X` both become `01` (R). Use `removesuffix`.
- `src/gui/comparison_all_rotations_widget.py:282` labels hinge comparisons in mm "Rotation (%)"
  (V); `combined_responses_widget.py:121-128` collapses `MCE_TH01`/`MCE_TH02` into one entry
  (V); two legend style strings contain `{{ }}` without being f-strings; Combined Responses keeps
  the previous title; `comparison_joint_scatter_widget.py:334-338` omits
  `_inspector.begin_plot()` (A).
- `src/services/reporting_data.py:37-70` omits the beam-rotation scope filter that views and
  exports apply (A).
- `src/gui/dialogs/import_/folder_import_dialog.py:820-841` holds a session across a modal
  dialog; `src/gui/reporting/report_view.py:303` calls a repository directly;
  `gui/tree_browser/comparison_builders.py:12` imports `database` for typing (V). Use
  `DataAccessService`, close the session before the dialog opens, type against service data.
- Each fix ships with a regression on the real widget or service.

**R11. Schema initialisation once per engine · impact med · effort S · measured**
- Where: `src/database/session.py:86-93` calls `create_all` on every session
  (`base.py:126-128`) (V). `get_result_sets()` issues 33 statements on each of two successive
  calls (R, measured independently twice).
- Change: `create_all` runs in `_get_or_create_engine`; one cached `sessionmaker` per engine.
- Measurement protocol: baseline `8a9fc77`; a disposable project database built from the
  committed Typical DES fixture through the real importer; count statements with a
  `before_cursor_execute` listener around `DataAccessService.get_result_sets()` and around
  `load_project_data`; oracle: identical DTOs, plus dispose/reopen and failed-initialisation
  checks; accept on the count (33 → the query itself); time (median of 5 after one warm-up) is
  reported, and a gain is claimed only beyond the observed spread; cap 30 minutes; raw samples
  to new files under `..\RPS_Data\refactor-general\` (outside the checkout, beside the icon
  review evidence), never over an earlier measurement.

**R12. Report logo coloured once · impact med · effort S · measured**
- Where: `src/gui/reporting/report_header_footer.py:21-43` recolours a 1024×308 logo pixel by
  pixel in Python on every preview page (V), about 1.2 s per call; copies at
  `pdf_generator.py:59-81` and `main_window.py:120-132` (A).
- Change: one cached helper used by all three.
- Measurement protocol: baseline `8a9fc77`; time `ReportPreviewWidget.set_sections` with six
  sections offscreen, median of 5 after one warm-up; oracle: the coloured logo is
  pixel-identical; cap 15 minutes; raw samples to new files.

**R13. Approved behaviour changes (owner decisions, 2026-12-09) · impact med · effort S each**
- Folder import: Import stays disabled until at least one load case is ticked; the legacy
  `FolderImporter` (`folder_importer.py:73-223`) and the `use_enhanced` switch
  (`folder_import_dialog.py:707`, `folder_import_workers.py:86-159`) are deleted.
- The Home-tab single-file import (`src/gui/import_dialog.py`, `main_window.py:239, 488-581`)
  is removed.
- The tree shows only sections with data: `tree_browser/browser.py:51-62` and
  `comparison_builders.py:30-40` no longer treat missing availability as "has everything".
  `tests/gui/test_tree_browser.py:342` pins the old rule and changes deliberately.
- Pushover per-file CSV exports drop the Average/Maximum/Minimum columns so that they match the
  Excel exports (`gui/export/comprehensive_worker.py:509, 521` omit `is_pushover`). This changes
  an export layout.
- `DiagnosticsDialog` gets an entry point (`main_window.py:93-96` exists but nothing calls it),
  placed according to `DESIGN.md`.

**R14. Tree builders: seven clone families · impact med · effort M**
- Where: a similarity scan over the 47 builder functions (string literals normalised, ratio
  ≥ 0.80) finds 6 clusters, 16 functions, 1,409 of 3,291 lines, plus joint drifts duplicating an
  existing helper (R): brace axials (`nltha_builders.py:1026-1139` ≈ `pushover_builders.py:672-785`,
  0.99); wall/brace hinges (`nltha_builders.py:555-639` ≈ `:1142-1226`); shears (five functions);
  beam rotations; soil pressure / vertical displacement (three); comparison walls/columns
  (`comparison_builders.py:270-453` ≈ `:456-626`); joint drifts (`nltha_builders.py:1383-1487`
  vs the helper at `:1490-1552`).
- Change: one family per change, limited to the subtree the family really shares (NLTHA shears
  add a Max/Min leaf; pushover beam rotations show a placeholder for an empty list; comparison
  walls and columns share only the V2/V3 subtree). Stop a family when the shared function would
  branch through most of each original. Nothing beyond these seven.
- Risk/notes: requires the committed tree-contract test first (§4). The 291-node fixture named
  in `ARCHITECTURE.md` is outside the repository, has no labels or expansion state and covers 41
  of 56 click types.

**R15. One NLTHA importer · impact high · effort M**
- Where: `src/processing/selective_data_importer.py:110-690` repeats the 19 handlers of
  `data_importer.py:163-428` and re-implements `foundation_importer.py` because
  `FoundationImporter` takes no `allowed_load_cases`; the copies have diverged (selective
  vertical displacements skip the delete at `foundation_importer.py:107-113`); per-task metadata
  lives in five label-keyed tables (`TARGET_SHEETS`, `import_tasks.py`, `data_deleter.py`,
  `import_preparation.py`, `metadata_importer.py`) (A).
- Change: `FoundationImporter(allowed_load_cases=…)`; one importer with an optional per-task
  load-case filter (after R13 nothing else constructs `DataImporter`); `ImportTask` carries
  sheet, handler and delete target, and the other tables derive from it.
- Risk/notes: guarded by R8's failure-injection tests, `tests/processing/test_import_tasks.py`,
  `test_folder_importers.py` and the row-level round trip; `data_deleter.py` has no tests, add
  them first.

**R16. Pushover orchestration leaves the GUI worker · impact med-high · effort M**
- Where: `src/gui/dialogs/import_/pushover_global_import_workers.py:56-324` sequences ten
  importers and `:353-581` builds seven parsers per file, each opening the workbook
  (`pushover_base_parser.py:54`); 17 of the 29 gui→processing import edges (V).
- Change: `scan_pushover_folder()` and `import_pushover_results()` in `processing/pushover/`,
  one workbook open per file, one transaction per import; the workers shrink to thin wrappers.
  Importer classes stay separate (preserved decision); they share one result-category helper,
  one load-case helper and one cache-build helper on the base importer.
- Risk/notes: only the soil-pressure step is tested; add an ordering test with stub importers
  and characterization for the global, column and column-shear importers first.

**R17. Export: one frame provider · impact med · effort M**
- Where: dispatch exists four times (`gui/export/comprehensive_worker.py:92-198, 289-386,
  463-542`, `services/export/service.py:130-165`); the beam-rotation wide frame is built three
  times (`export/service.py:316-475`, `export/discovery.py:311-467`,
  `result_service/service.py:336-414`); the availability query six times
  (`data_access.py:720-778, 857-895`, `export/discovery.py:492-537`) (A).
- Change: `ExportService` provides the frame for (result set, type); the worker is a loop plus
  a sink; one `get_available_types(result_set_ids)`.
- Risk/notes: `tests/integration/test_export_e2e_golden.py` imports no export module and guards
  nothing (V). A characterization that executes the three worker modes comes first.

**R18. Reporting: merge beam and column drawing within each stack · impact med · effort S–M**
- Where: preview `report_plot_renderer.py:235-416` ≈ `:418-603` (0.96); PDF
  `pdf_section_drawers.py:197-395` ≈ `:568-766` (0.95); the table drawers likewise (R).
- Change: one parameterised function per stack for plots and one for tables, keeping axis
  labels, placeholders and the generic preview plot that already delegates to the beam plot
  (`report_plot_renderer.py:747`).
- Risk/notes: no drawer has a test; characterize single-series, long-story-name and empty cases.

**R19. Smaller consolidations · impact med · effort S–M each**
- Comparison builders: three copies (`comparison_builder.py:22-182 / 183-339 / 340-495`);
  `build_load_case_comparison(fetch_dataset=…)` at `:547` has the right shape. Element and joint
  variants have no direct tests; add them first (A).
- Loader families: `loaders/rotations.py:31-264`, `comparisons.py:26-290`, the four table loaders
  in `foundation.py`, one parameterised function per family in the `STORY_JOINT_VIEWS` style (A).
- Import dialogs: the load-case checklist is built four times; two dialogs write checkmark PNGs
  to `%TEMP%` instead of using `FormStyles.checkbox()`; no dialog guards closing mid-import.
  One `LoadCaseChecklist` widget and one reject guard, after R15 and R16 (A).
- Scatter widgets keep their four classes and share the crosshair block, the legend card, the
  result-set palette and the axis-label map (each exists three or four times) (A).
- `processing/result_transformers.py` is display-time code whose only consumer is
  `services/result_service/dataset_builder.py`; `TimeSeriesRepository` sits in
  `processing/time_history_importer.py:198-320`. Move both to their consumers' side, which
  removes the services→processing edges. `Query.get()` ×3 in `processing/pushover/` becomes
  `session.get`.

**R20. Packaging: alembic leaves the runtime bundle · impact low-med · effort S**
- Where: `Pipfile` lists `alembic` under `[packages]` and `RPS.spec:23-35` bundles the folder
  and hidden imports, though `src` never imports it (V).
- Change: move `alembic` to dev-packages and out of `RPS.spec`.
- Risk/notes: pytest cannot see a packaging break; the frozen-build smoke in §4 is the gate and
  also settles experiment E2.

**R21. Documentation that owns a changed fact · effort S, inside each stage**
- `ARCHITECTURE.md` §5/§6 (transformers are display-time; no registry), §8 "Adding UI Views"
  step 4, §10 counts, §12 caching claim, §13 limitations removed by R1 and R6; the table count
  (32 per-project tables against 31 and 30 in the docs) (A); `CLAUDE.md`/`AGENTS.md` name
  `dev_watch.py`, which does not exist, and `CLAUDE.md`'s build command contradicts `build.bat`.

### Deletion contract

An item is deleted only when all of these hold:

1. It has no reference outside the proposed deletion in `src`, `scripts`, `RPS.spec` and the
   frozen entry points, string literals included; or it is reachable only through a parameter
   that no production caller passes, in which case the parameter, its callback path and the
   package re-exports go in the same commit.
2. The tests that reference it exercise nothing live. A mixed-purpose test is kept and trimmed.
3. One commit per package area; the message lists the deleted symbols and the deleted tests.

## 2. Stages and dependencies

| Stage | Content | Depends on | Lanes (owned paths) |
|---|---|---|---|
| **S0** Baseline | Owner merges `ui/integration` into `main`; the baseline is re-run and recorded; findings touching the merged files are re-read; `.worktrees` excluded from hygiene, flake8, black (first part of R3) | owner | one |
| **S1** Delete and gate | R2; the two removals of R13 (legacy folder importer, single-file import); then lint to zero, dev environment, CI (rest of R3); R20 | S0 | G: `src/gui/**` · P: `src/processing/**` · V: `src/services/**`, `src/database/**`, `src/utils/**`, `scripts/` · then tooling alone |
| **S2** Import integrity | R1 ∥ R7, then R8, then R9; the processing half of R5 (parsers, `project_service` summary) | S1 | one lane: `src/processing/**`, `src/services/import*`, `src/services/project_service.py`, `src/database/**` |
| **S3** Fail loud and defects | R4, the GUI/config half of R5, R6, R10, the rest of R13 | S1 | one lane: `src/gui/**`, `src/config/**`, `src/services/result_service/**`, `src/services/reporting_data.py` |
| **S4** Measured performance | R11, R12; experiment E3 | S2 (R11 touches `database/`) | one |
| **S5** Structural | R14 · R18 · R15 · R16 · R17 · R19 | S2 and S3; R15 after R8; R16 after R9; R17 after R13's CSV change; dialog part of R19 after R15 and R16 | T: `src/gui/tree_browser/**` · Rp: `src/gui/reporting/**` · I: `src/processing/*import*`, `import_tasks.py`, `data_deleter.py` · Pu: `src/processing/pushover/**`, `gui/dialogs/import_/pushover_*` · E: `src/services/export/**`, `src/gui/export/**`, `src/services/data_access.py` |

In S1 the three deletion lanes run first; the two R13 removals span `src/gui` and
`src/processing`, so they follow as single changes once those lanes have merged, and the tooling
work comes last so that lint is cleared on the surviving code only. S2 and S3 have disjoint
paths and can run as two lanes. In S5, suggested pairs are T + I, then Rp + Pu, then E + the
R19 items. R21 travels with whichever stage changes the fact.

## 3. Interfaces and data contracts

**Unchanged.**
- Database schema: no model, table, column, index or migration change. R9 writes an existing
  nullable column.
- Result package `rps.result-package.v0`: every key, including `version` and `producer.version`
  = `2.7`, which the contract preserves independently of the application release
  (`docs/RESULT_PACKAGE.md:150-152`). `ExportService.APP_VERSION` stays.
- Import receipt `rps.import-receipt.v1`, including the outcome when the database commit
  succeeds and staging then fails.
- Excel export layouts, sheet names and file names; the `--verify-icons` CLI; persisted settings.
- Tree item dictionaries, labels, flags, expansion and emitted signal tuples (R14).
- The preserved decisions of the June/July pass: separate pushover importer classes and curve
  parser, whole-table export serialization, dev-template-only alembic, the approved icon system.

**Changed, approved by the owner on 2026-12-09.**
- Pushover per-file CSV exports lose the Average/Maximum/Minimum columns.
- Folder import requires at least one ticked load case; the single-file import is removed.
- Tree sections without data are hidden.
- Old pushover rows without a category stay visible until their result set is re-imported.

**Changed as corrections.**
- Imports of workbooks with a `Step Number` column store the correct columns (R1).
- A failed package import leaves no partial project payload (R7); a failed workbook in a folder
  import leaves its previous results in place (R8).
- An unknown result type, a malformed present sheet and a failed worker step are errors (R5).

**Internal interfaces introduced or changed.**
- `BaseRepository.create` and the `get_or_create` methods add and flush; the owning operation
  commits (R7).
- Import/export outcome: a value with an `errors` list returned by workers (R5).
- `ContentArea` inline message state (R5).
- `scan_pushover_folder()`, `import_pushover_results()` (R16); `ExportService` frame provider and
  `get_available_types(result_set_ids)` (R17); `LoadCaseChecklist` (R19).
- GUI workers may call one processing entry point each; they do not sequence importers or own
  transactions. `ARCHITECTURE.md` §1 states this rule (R16, R21).

## 4. Acceptance criteria

- **Every commit:** the gate in §0. A commit that lowers the test count names the deleted tests.
- **S0:** baseline of the merged `main` recorded (tests, flake8, black); `pytest` no longer
  fails on `.worktrees`.
- **S1:** the import-reachability scan from `main` and the name scan report none of the deleted
  symbols and no new orphan; `python -c "import gui.main_window"`; `pipenv run pip check` clean;
  `Pipfile.lock` diff limited to removed packages; `pipenv run flake8` and `black --check`
  clean; the CI job passes on the branch; frozen-build smoke: build from `RPS.spec` in a
  disposable checkout (`build.bat:19` clears outputs), `RPS.exe --verify-icons <dir>`, open the
  frozen app with an isolated catalog, import the OPS pilot workbook with a configured store
  and inspect the receipt.
- **S2:** R1: both layouts through the real reader give exact floor UX/UY, joint envelopes and
  signed foundation UZ; absent sheet, missing field and ambiguous header tested separately.
  R7: failure after metadata and on a result insert leaves pre-import rows only; refusal
  messages, row counts, post-commit receipt behaviour and both producer round trips unchanged.
  R8: seeded database, failures injected after the replacement delete, during insert and during
  cache generation; reopen and compare old rows and cache; retry succeeds without duplicates;
  workbook A succeeds, B fails, C succeeds. R9: the two-result-set isolation test.
- **S3:** one failing-first regression per defect on the real widget or service; reversed warm
  comparison selection; a loader with a raising service shows a visible message; PDF body label
  and plotted value for each section type; the two `test_input/` folder imports succeed or the
  newly visible errors are triaged with the owner.
- **S4:** the protocols under R11 and R12; statement counts asserted in tests.
- **S5:** the lane's characterization is identical before and after. Tree contract: sibling
  order and path, text, complete `UserRole` data, flags, expansion, icon and emitted signal
  tuple, for dense and sparse NLTHA, X-only/Y-only, empty elements, a Quad element, the
  `_X/_Y` joint keys, pushover curves, mixed analysis types, time-series cases and comparisons;
  perturbing one payload and one child order must fail it. Export: file names, sheets, ordered
  columns and values for NLTHA, pushover and empty input in all three worker modes. Reporting:
  the R18 cases. Then a manual click-through of the lane's surface on Windows.
- **Not verified by this plan:** physical-monitor rendering, acceptance on a real engineering
  project, frozen-build behaviour beyond the smoke, hosted-CI behaviour before the workflow is
  pushed.

## 5. Remaining uncertainties and experiments

- **E1. One long write transaction against UI reads.** Question: does a folder import that
  holds a single SQLite write transaction (R8; default rollback journal, no timeout configured)
  block or fail reads from an open project window? Method: start a real folder import from
  `test_input/` on the R8 branch and, from a second session, run `get_result_sets()` and one
  dataset query every second until the import ends; record errors and wait times. Decision
  rule: any `database is locked` error or a read blocked longer than 2 s switches R8 to its
  alternative, an independent commit per workbook including that workbook's affected caches,
  with the same failure-injection tests.
- **E2. Receipts in a frozen build.** `exchange_receipt.py:113-115` reads `pyproject.toml`,
  which `RPS.spec` does not bundle. Method: the frozen workbook import with a configured store
  in S1. Decision rule: if staging fails, the version source is bundled or read from package
  metadata in the same stage, with a frozen re-run.
- **E3. Repeated workbook reads.** "Hinge States" is parsed three times per file and the
  pushover scan opens each workbook seven times (A). Method: count workbook opens and sheet
  parses per file with a counting wrapper and time a real folder import (median of 5). Decision
  rule: act only if repeated reads exceed 10 % of the per-file import time; R16 removes the
  pushover part regardless.
- **Savepoints under pysqlite.** Reproduced in memory only; R8's first commit is the failing
  test that proves outer rollback removes a released savepoint's rows with this engine setup.
- **Existing data.** How many project databases were imported from `Step Number` workbooks, and
  how many hold pushover rows without a category, is unknown; both are corrected by re-import.
- **Audit-only items.** Everything marked (A) was traced by one read-only pass and is re-read
  before it is changed; an item that does not hold is dropped, not adapted.
- **Line references** move with the `ui/integration` merge.
- **Instruction files.** The untracked `.claude/CLAUDE.md` ("rapid prototyping", tests
  optional) contradicts the owner's global standards; this plan follows the global baseline.

## 6. Rejected alternatives worth revisiting

- **Declarative NodeSpec rewrite of the tree builders** (deferred in July): the variation is in
  data (79 item types, 30 key shapes), so a table relocates it. Revisit only if the seven
  families leave builders that still grow by copy.
- **Routing tables** for `click_handlers.py` (56 branches) and `event_handlers.py:90-233` (36):
  a separate decision once the tree contract test exists and R5 has settled loader feedback.
- **One drawer set for preview and PDF:** a scale factor cannot reproduce both outputs today
  (the preview omits the average curve and legend entry for one series, the PDF draws both;
  story labels truncate to six and seven characters). Revisit when a rendering rule resolves
  those differences.
- **Commit-on-exit for `DataAccessService` scopes:** expires rows that loaders read after the
  session closes (`data_access.py:676-690`), `DetachedInstanceError` reproduced.
- **A service in front of every importer** to remove all gui→processing imports: a pass-through
  layer; R16 moves the orchestration instead.
- **Generic "add missing nullable column" repair** for the schema-evolution gap: deferred until
  a concrete schema change needs it, with owner approval, supported starting databases and a
  backup/restore procedure.
- **Merging the four scatter widgets**, **migrating 179 `session.query` sites to `select()`**,
  **typed `Mapped` columns**, **`typing.Dict` → builtins**: no defect removed for a large diff.
- **`datetime.utcnow` ×25:** deprecated from Python 3.12; the project pins 3.11.3. When the
  interpreter moves, keep naive UTC values so stored timestamps keep their format.
- **Styling literals** (253 `setStyleSheet` calls, 214 lines with literal hex outside the token
  files): real, low leverage; only inside files a stage already edits.
- **Instruction-file restructure** (`PRD.md` → `PRODUCT.md`, `CLAUDE.md` reduced to
  `@AGENTS.md`): a separate documentation task. Done 2026-12-11 on `improve/docs`.

## 7. Sources

- The repository at `8a9fc77628c7b97841e94a70d9326300e0e81ad0`; `AGENTS.md`, `ARCHITECTURE.md`,
  `CLAUDE.md`, `docs/RESULT_PACKAGE.md`, `docs/RESULT_PACKAGE_PLAN.md`, `docs/TESTING_GUIDE.md`,
  `pyproject.toml`, `Pipfile`, `RPS.spec`, `scripts/layering_audit.py`.
- Commands run at that revision: `pipenv run pytest` (offscreen), `pipenv run flake8 src tests`,
  `pipenv run flake8`, `pipenv run black --check src tests`, `pipenv run pip check`,
  `pipenv run python scripts/layering_audit.py --show-files`, `git rev-list` against
  `ui/integration`.
- Read-only scans written for this plan (import reachability from `main`, unreferenced
  definitions, function-similarity over the tree builders and the report drawers) and the
  probes against in-memory or disposable SQLite databases described under each finding.
- The June/July 2026 improvement pass, as recorded in commits `425bd4f`..`487bf45`.

## Partner record

- Mode: full run (independent proposals, reciprocal critiques, one reconciliation round of two
  allowed), 2026-12-09.
- Codex thread `01a25585-76ae-7861-82ca-dcd65cf69ca6`, model `gpt-6.2-astra`
  (`~/.codex/config.toml`), reasoning effort `max`, read-only sandbox.
- Run directory (session scratchpad, not durable):
  `C:\Users\OEM\AppData\Local\Temp\claude\s\172149229027\scratchpad\partner-plan\rps-refactor-general\`
  with the brief, both proposals, both critiques, the register and the reconciliation turn.
- Baseline at `8a9fc77`: pytest 1,183 passed / 1 failed in 7m45s
  (`tests/test_repo_hygiene.py::test_repo_hygiene_script_passes_for_current_tree`, caused by the
  `.worktrees` folder); flake8 174 findings in `src tests`; black would reformat 1 file.

| ID | Decision | Resolution | Basis |
|---|---|---|---|
| D1 | Form of dead-code deletion | accepted: the deletion contract in §1; no headline line count as a finding | `folder_importer.py:396-401` guards the helper behind a parameter no production caller passes; `cache_builder.py:290-297` shows config-string dispatch, so references are counted with string literals included |
| D2 | Exporter identifier `2.7` | accepted: unchanged; Claude's item withdrawn | `docs/RESULT_PACKAGE.md:150-152` |
| D3 | Mechanism for single-transaction imports | accepted: `create` adds and flushes, the owning operation commits, read scopes untouched | 28 import call expressions unchanged, one base method and one caller (`project_service.py:92`) change; the alternative leaves a committing `create` reachable inside imports |
| D4 | Result-cache invalidation | accepted: targeted invalidators stay and are fixed; Claude's "single `invalidate_all`" withdrawn | live callers at `main_window.py:549`, `import_actions.py:26-131`, `management_actions.py:50`, `manage_results_dialog.py:505` |
| D5 | Comparison cache key | accepted: ordered tuple | `service.py:586-595` against `comparison_builder.py:149-156`; order effect reproduced |
| D6 | Comparison builder exceptions | accepted: partial results with the banner; exceptions logged and shown as failures | `comparison_view.py:276`; fail-fast rule |
| D7 | Tree-builder scope | accepted: seven families, one change each, common subtree only, nothing beyond; Claude's "3.5k → 1.3k" and Codex's "two families" both withdrawn | similarity scan (6 clusters, 16 functions, 1,409 lines) and the divergences at `nltha_builders.py:451`, `pushover_builders.py:610`, `comparison_builders.py:366, 552` |
| D8 | Reporting | accepted: PDF body fix, within-stack merges; shared preview/PDF drawer deferred; Claude's unification lane withdrawn | `report_plot_renderer.py:127` vs `pdf_generator.py:516`; `:384` vs `pdf_section_drawers.py:346` |
| D9 | Rollback unit and order | experiment E1: workbook savepoints in one enclosing transaction, before the importer fold | `folder_importer.py:659-732`; ownership derivable from `PrescanResult.file_load_cases` (`import_preparation.py:25`); savepoint behaviour reproduced in memory |
| D10 | Positional reads beyond displacements | accepted: all positional readers | `excel_parser.py:649-657, 932-943` |
| D11 | Silent fallbacks as a stage | accepted | `result_config.py:471-473`, `result_transformers.py:159-161`, `window.py:157`, `main_window.py:91` |
| D12 | Existing pushover rows without a category | user: stay visible until re-import | owner, 2026-12-09 |
| D13 | Generic nullable-column repair | accepted: deferred | schema rule; no concrete column change pending |
| D14 | Gate definition | accepted: root commands with `.worktrees` excluded; layering strict after the type-only import and the widget repository call are removed | 1,289 vs 199 flake8 findings; `comparison_builders.py:12`; `report_view.py:303` |
| D15 | Verification of report and export changes | accepted: body label and value; three worker modes | `test_export_e2e_golden.py` imports no export module |
| D16 | Packaging smoke | accepted: includes a frozen workbook import with a configured store | `main.py:24`; `exchange_receipt.py:113` |
| D17 | Operator scripts | user: delete `check_cache.py`, `check_load_cases.py` and the three `migrate_*` scripts | owner, 2026-12-09 |
| D18 | `ui/integration` | user: merge before the refactor | owner, 2026-12-09 |
| D19 | Behaviour changes | user: all four approved (no case ticked = no import; hide empty sections; remove single-file import; pushover CSV columns) and the Diagnostics entry point | owner, 2026-12-09 |
| D20 | `create_all` per session | accepted | 33 statements per call, measured independently twice |
| D21 | Lock regeneration | accepted: lock diff limited to removed packages | `Pipfile` entries are `"*"` |
| D22 | Test-only dialogs | accepted: deleted under the contract | their tests exercise only the unreachable classes |
| D23 | CI | user: add the workflow | owner, 2026-12-09 |

## Lanes

Ledger of the `/codex-team` run started 2026-12-09 on `refactor/general` (base `a726173`, which
merges `ui/integration`). Lanes run in `.worktrees/RPS-<lane>` on branches `refactor/<lane>`.

| Lane | Worktree | Branch | Thread id | Status | Verification | Acceptance |
|---|---|---|---|---|---|---|
| s1-gui-dead | `.worktrees/RPS-s1-gui-dead` | `refactor/s1-gui-dead` | `01a25606-6382-7720-8dda-316b676d982b` | stopped twice by the low-memory reaper; the partial edits were complete enough to review | coordinator: GUI+integration+root 402 passed, other packages 828 passed; flake8 adds no finding; black clean | accepted, merged `324e4f2` |
| s1-proc-dead | | | | cancelled (reaper); done by the coordinator in the main checkout instead | see Results | n/a |
| s1-svc-dead | | | | not launched (memory); done by the coordinator in the main checkout instead | see Results | n/a |

Lanes were abandoned after S1's first lane: the machine had about 2.5-4 GB free, and each Codex
lane plus its test run crossed the reaper's limit. Later stages run in the main checkout, one
commit per change, with the gate run in the foreground.

## Results

**S0** (2026-12-09). `ui/integration` merged into `refactor/general`; hygiene check allows
`.worktrees`. Post-merge baseline: 1,256 passed, 0 failed.

**S1** (2026-12-09), `a726173..73991ee`:
- Deleted under the contract, one commit per area: GUI (`6da2569`), processing (`aadd35f`,
  `040861f`), utils/config/scripts (`31451d2`), database and data access (`23d7d05`), export
  (`d006fd9`), the sheet-based result importer (`c645a34`), unreachable overrides and
  parameters (`93a963e`), and the test-only wrappers a second name scan found (`e516cd3`).
  Each commit message lists the deleted symbols and tests.
- R13 removals: folder import needs a ticked load case and the legacy `FolderImporter` is gone
  (`15834fb`); the Home-tab single-file import is gone (`f1b5aef`). Side fix: the import worker
  now passes the imported result set id, so the
  project window invalidates that set instead of every cache.
- Tooling: `pyqt6-tools` removed, `alembic` dev-only and out of `RPS.spec`, isort/mypy config
  dropped (`657c887`); flake8 zero (`374aacb`); CI workflow (`84101bc`, not yet run: nothing
  pushed).
- Gate at `374aacb`: pytest 1,112 passed, 0 failed (1,256 at S0; the difference is the deleted
  tests named in the commits plus two new folder-import tests); `pipenv run flake8` 0 findings;
  `black --check src tests` clean; `pip check` clean after removing the dropped packages from
  the venv (pip warns about a leftover `~umpy` directory from an interrupted numpy install).
- Scans: import reachability from `main` finds no orphan except the SAS entry points
  `cli_sas`/`rps_sas_launch` (launched through `sas.app.json`); the second name scan leaves
  only Qt overrides, test accessors, `BaseRepository.list_all`, `rps_sas_launch.request_close`
  and `_show_diagnostics` (wired in S3).
- Frozen build from `RPS.spec` in a disposable clone: builds; `RPS.exe --verify-icons` exits 0
  with 44 images. **E2 confirmed and fixed** (`73991ee`): receipts could not be staged in any
  frozen build (`FileNotFoundError: dist/RPS/pyproject.toml`); the spec now copies the file
  beside the executable, and a frozen probe calling the real `_producer()` returns the version.
  **Not done:** the interactive frozen import of the OPS pilot workbook with a configured store;
  the owner should run it once.
- Left as found: `services/result_package.py:17` (contract code) still names the deleted
  `import_results` module in a comment. **Resolved** in `5c6214e`: the comment names
  `import_database_json`.

**S2** (2026-12-09), `9dd83c2..a862ecd`:
- **R1** (`f5377f5`): Joint Displacements, Joint Reactions, Joint Accelerations, Joint Drifts
  and Soil Pressures are read by header (`ExcelParser.read_fields`). All 48 reads of these
  sheets across `test_input/` and `RPS_Data` return identical frames, except the two `Step
  Number` workbooks (`711Vic_PushCurves_DES`, `TH02_Global`), which were read one column off.
  No new import errors.
- **R7** (`76705fc`): a package import is one transaction after the project row; failures
  injected on the first drift insert and inside metadata leave only the project row.
- **New finding, fixed** (`a2c0e3a`): existing-data detection never saw story-level results
  (cache keys are `{case}_{direction}`), so the dialog offered no keep/replace for drifts,
  accelerations, forces or floor displacements, and a re-import added a second set of rows.
  Found while writing R8's retry test; an existing test had pinned the defect.
- **R8** (`b9f0d1e`, `63c19e3`): the savepoint fact was reproduced (released savepoint
  survives an outer rollback without an explicit `BEGIN`). **E1 ran and selected the
  alternative**: on `RPS_Data/test_input/Results/INI` (5 workbooks, 14 MB database) with a
  second process reading every second, pre-R8 failed 0/93 reads; the folder-wide transaction
  5/61 (`database is locked`, 7.5 s each); one transaction per workbook still 3/82, inside the
  22 MB workbook, because SQLite takes an exclusive lock when a transaction spills its 2 MiB
  page cache. Per-workbook transactions with a 256 MiB cache ceiling on the import connection:
  0/96 (max wait 0.81 s), and 0/119 on `Results/STR` (max 0.15 s). Shipped: one commit per
  workbook, caches included; the cache ceiling is a deviation from the plan text, chosen on
  this evidence. Per-workbook cache rebuilds cost about 8 % of import time (10.6 s against
  3.0 s). `write_transaction` from `b9f0d1e` was removed again in `63c19e3`.
- **R9** (`fc860de`): pushover story drifts, displacements and forces carry the set's
  ("Pushover", "Global") category; column rotations and column shears its ("Pushover",
  "Elements") category. Each import deletes its own rows of the selected cases first, and the
  caches read only the set's rows. `beam_rotation_scope` became
  `result_set_scope(model, ...)`; it now also scopes column rotations, which showed every
  unscoped row in every set, and the pushover story export. The isolation test imports the
  711Vic workbook into two sets (B scaled ×1000): 7 of its 9 checks fail before the change.
  Wall, quad, brace and beam already scoped their rows; consolidating the helpers is R16.
- **R5, processing half** (`cbfa6a2`, `a862ecd`): a pushover parser gives `None` only for an
  absent sheet; a present but unreadable sheet raises with the file and sheet named. The
  global importer parses every selected direction before adding a workbook's rows: before,
  a Y-parse failure left that workbook's X rows to be committed (regression test). A project
  database that cannot be read, or holds no project record, gives a summary with an `error`.
  The card shows the error instead of zero counts, and export metadata refuses the project.
  **`test_input/` triage:** every workbook under `test_input/` and `RPS_Data` was run through
  the nine parsers. The only new raises are the synthetic
  `tests/resources/pushover/sample_push.xlsx`, which tests read with pandas and not the
  parsers, and an NLTHA workbook (`160Wil_DES_Global`) fed to the pushover global parser,
  which the importer never does. No real pushover workbook changes outcome. Not run: the
  summary against the owner's real project catalog, because opening those databases runs
  the schema initialisation on them.
- Gate at `a862ecd`: pytest 1,171 passed (827 + 344), 0 failed; flake8 0; black clean.

**S3** (2026-12-09), `c913050..0c80bc2`:
- **R4** (`f512cb4`): comparison keys hold the ordered tuple of result set ids, both
  invalidators clear the load-case comparison cache and reload stories, and the targeted one
  matches only the id tuple (the old matcher also dropped keys whose element id equalled the
  set id). The tests import two sets through the real folder importer and go through the
  project runtime: reversed selection, re-import with each invalidator, story reload, and an
  unrelated comparison surviving. All five fail before the change.
- **R5, config half** (`a7ab2ec`): `get_config` and `get_transformer` raise on an unknown key.
  The production fallback was per-pier quad rotations: the tree asks for direction "Rotation",
  and the cache holds `QuadRotations_Pier`. Fixed with a `Pier` variant, and by looking up the
  element config through the cache type the provider resolved. `MinAxialTransformer`, never
  requested and itself resolved to Drifts, is removed. On a scratch project imported from both
  NLTHA `test_input/` folders, 995 tree-shaped requests raise nothing.
- **R5, workers and comparisons** (`c00de5b`): the export worker separates failed items from
  "no data" and reports them; the pushover import runs each importer through `_run_importer`,
  so a failure becomes an error item instead of aborting the families after it unrefreshed;
  the time-history import fails instead of skipping a file whose prescan fails; comparison
  builders log the traceback of a failed set. A non-empty errors list gives a warning, and
  the dialog stays open.
- **R5, inline messages** (`dde6450`): `ContentArea.show_message` replaces every project-detail
  loader's write to the hidden status bar. "No data" is muted, a failure names what failed in
  the error colour, and the story selector stays. Combined Responses names a type that failed
  to load instead of logging it at debug level. 46 variables fed only the deleted "Loaded …"
  confirmations and went with them. The test makes a loader's service raise and checks the
  message is visible (DESIGN.md, Panel Layouts).
- **R10** (`1a1d16e`, `37a923a`, `5939f54`, `d27793f`), each with a test that fails on the
  previous commit:
  - Global columns keep the whole load case name; only the trailing `_{direction}` of the cache
    key is removed. The plan's `removesuffix` alone would still have kept the last token and
    merged `MCE_X_01` with `MCE_Y_01`. Real `test_input/` names (`TH01`, `Push Modal X`) are
    unchanged. Two service tests used a `DES_` key prefix the cache never writes.
  - Hinge comparisons keep the caller's mm label; Combined Responses list `MCE_TH01` and
    `MCE_TH02` separately and set their own title; clearing the joint scatter resets Inspect.
  - Five plain strings held `{{ }}`, not two. The export options rule now applies; the three
    legend card rules, never applied, are removed so the legends keep today's look, and the
    project Excel rule targeted a name no widget has.
  - Report beam and column rotations use `result_set_scope`; the pushover path added every
    uncategorised row to any set.
  - Layering: the folder import closes its session before the conflict dialog, the report view
    reads result sets through `DataAccessService`, and no GUI module imports `database`
    (enforced by a test). `ProjectDetailWindow` still hands `runtime.repos.cache` to its
    controllers behind a Protocol. Closed in `0c80bc2`: the pushover mapping reads
    `DataAccessService.get_global_load_cases` (a session per call), and a test keeps `src/gui`
    off `runtime.repos`. `layering_audit.py --strict --disallow gui:database` exits 0.
  - **Follow-up, not done:** `pushover_global_importer` caches `Push_X+Ecc+` as `Push-X+Ecc+`
    to dodge the old last-token split. It is redundant now, but removing it changes the keys
    new imports write while existing caches keep hyphens, so it waits for an owner decision.
- **R6** (`fafd514`): the PDF prints every section the preview draws. Element types other than
  beam and column rotations, and joint types other than soil pressures, were dropped from the
  printed file; they now replay the preview's drawing through a `QPicture` scaled to the page
  (divided by the printer-to-picture DPI ratio, otherwise 3x too large). The report tree offers
  only the joint types the loader can build (`REPORTABLE_JOINT_TYPES`). The test reads the PDF
  text back with QtPdf.
- **R13** (`98424a5`, `0651146`, `5dc3d3f`), the remaining owner-approved behaviour changes:
  - Pushover per-file CSV exports carry the Excel exports' columns (`ExportOptions.is_pushover`
    reaches the element, joint and standard dataset calls).
  - The tree shows only sections with data. A set without an availability entry has none;
    Global, Envelopes, Combined Responses and the pushover Global Results types are drawn only
    when the set has their data. On the 711Vic DES import the tree is identical before and
    after (1,053 items); only sets without data change. The two tests that pinned the
    fallback changed deliberately.
  - Diagnostics & Logs opens from a Troubleshooting section on the Doc page.
- **Test-suite findings:**
  - `tests/gui/test_sas_launch.py` receipt child: returning with `app` and `window` as locals
    released `app` first, and the window's later destruction crashed the child at exit
    (`0xC0000005`). Latent on `HEAD` (0 of 27 runs); the R13 tree made it fire in about a
    third of runs. Deleting the window first: 0 of 12 (`bde24ac`). **Finding, not fixed:**
    `rps_sas_launch.run` and `main.main` hold the window and app the same way; no crash has
    been observed through them, but the order is the same.
  - `tests/gui/test_widgets.py` alone ends with a Qt access violation in about 1 run of 3 on
    clean `HEAD`, after its tests pass. Importing GUI modules at collection time, before
    `qt_app` exists, made the whole GUI chunk abort reliably; the new tests import inside the
    test functions instead.
  - `tests/test_sas_launch.py::test_two_native_jobs_same_checkout_are_isolated` intermittently
    sees a child exit with `0xC0000005` after it closes its window. It failed twice in full
    chunk runs and never alone. Three-way parallel runs: 1 of 9 failed on `dde6450` (before
    R10), 0 of 9 on `d27793f`. It is the same exit-time teardown class as above.
- **Finding, not fixed:** the pushover joint displacement tree items
  (`pushover_joint_displacement_result`) have no click handler. On the 711Vic workbook,
  `PushoverJointParser` returns empty frames, because its `[_/]X[+-]` pattern does not match
  "Push Modal X", so the section never appears today.
- Gate at `c00de5b`: pytest 1,185 passed (831 + 354), 0 failed; flake8 0; black clean.
- Gate at `d27793f`: pytest 1,202 passed (835 + 367) plus the intermittent SAS launch exit
  crash above (passes alone and under load); flake8 0; black clean.
- **Finding, not fixed:** the vertical displacements report table (preview and PDF) shows the
  source `Average`/`Maximum` columns next to `Avg`/`Max`/`Min`.
- Gate at `5dc3d3f`: pytest 1,210 passed (836 + 374), 0 failed; flake8 0; black clean. The
  SAS launch module passed 12 three-way parallel runs after `bde24ac`.
- Gate at `0c80bc2` (end of S3): pytest 1,212 passed (837 + 375), 0 failed; flake8 0; black
  clean; strict layering audit clean.

**S4** (2026-12-09), `67eaa66..3264f97`. Each measurement ran on a disposable project built
from `test_input/Typical NLTHA DES/711Vic_DES180_all.xlsx` through the real importer; raw
samples are new files under `..\RPS_Data\refactor-general\` (`r11-*`, `r12-*`, `e3-*`). The
baseline is the commit before each change, not `8a9fc77`: S1 to S3 had changed the measured
code since.
- **R11** (`67eaa66`): `create_all` runs once per engine, with one cached `sessionmaker`;
  dispose forgets both, and a failed `create_all` is retried. `get_result_sets` 33 → 1
  statements (median 9.2 → 3.2 ms); `load_project_data` 297 → 9 statements, 288 of them
  `PRAGMA table_info` (median 113.0 → 57.6 ms). DTOs identical after dispose and reopen.
- **R12** (`b756fb0`): `icon_utils.colored_logo_image` colours the logo once per colour with
  numpy; the main window, preview pages and PDF generator use it. `set_sections` with six
  sections (three pages): median 1,816 → 1.3 ms. The drawn logo is byte-identical, and a test
  compares the image with the old per-pixel loop. The main window now finds the logo through
  `ICONS_DIR`; its source-tree path is not where `RPS.spec` puts resources (by the layout,
  not checked in a frozen run).
- **E3 ran; the rule says act.** Prescan plus import of the 711Vic workbook: median 39.9 s,
  of which 18.3 s (46 %) is full re-parses of a sheet already parsed. openpyxl parses the
  whole sheet on every read, whatever `usecols` asks for. Breakdown:
  - The prescan read Joint Displacements in full twice. **Fixed** (`3264f97`):
    `get_load_cases_only` keeps its result per sheet; 39.9 → 36.9 s, prescan 17.1 → 14.2 s.
  - **Owner decision, about 35 %:** the import re-parses every sheet the prescan read (Soil
    Pressures 7.2 s, Joint Displacements 2.9 s, column forces 2.3 s, both hinge sheets about
    1.4 s). Options: hand the prescan's frames to the import, which holds them in memory
    while the user picks load cases; or read with `python-calamine` (a new dependency; pandas
    supports `engine="calamine"`), which needs value-for-value characterisation against
    openpyxl on every `test_input/` workbook.
  - **Not done, about 3.6 %:** the import parses Hinge States three times (beam, wall and
    brace columns). One read of the column union is possible, but the frames must first be
    shown to be identical (duplicate-header mangling depends on which columns are read).
- Gate at `3264f97`: pytest 1,220 passed (841 + 379), 0 failed; flake8 0; black clean; strict
  layering audit clean.
- Test harness (`bde24ac`, `87a2408`): both SAS test-child return paths now delete the window
  before the app; the two-jobs test had started failing in every run.

**S5** (2026-12-09). Characterization `36d5b2c`: `tests/gui/test_tree_contract.py` against
`tests/gui/golden/tree_contract.json` (612 nodes, 91 node types, 5 scenarios; text, payload,
flags, expansion, icon and the signals each click emits).
- **R14** (`b79e4c2..305b128`), all seven families, one commit each, golden unchanged
  throughout. NLTHA/pushover brace axials, shears and column axials (five builders), soil
  pressure and vertical displacement (four), and beam rotations now live in
  `gui/tree_browser/element_builders.py`, keyed by category or by a small family table; wall
  and brace hinges share one NLTHA function; comparison walls and columns share only
  `_add_shears_subtree`; joint drifts call the story-scoped helper. The five builder
  modules went from 3,564 to 2,785 lines (`36d5b2c` → `305b128`). The contract has no pushover set with beam rotations but no
  beams, so `test_pushover_beam_rotations_without_beams_show_a_placeholder` pins that
  branch; it passes on the previous builder too.
- Gate at `305b128`: pytest 1,224 passed (842 + 382), 0 failed; flake8 0; black clean; strict
  layering audit clean.
- **R18** (`6cae156..babff90`). Characterization first: `tests/gui/test_report_drawers_contract.py`
  records every painter call of both rotation sections in both stacks with a fake painter
  (typical, single-series, long names, stories without data, empty, plus the generic element
  plot); the drawers use fixed coordinates and no font metrics, so the golden does not depend
  on installed fonts. It exposed a **defect**, fixed on its own (`aba552c`): the preview's
  column rotations table advanced its header twice per load case, so load-case labels drifted
  and Avg/Max/Min headers were drawn past the table; only those header positions changed in
  the golden. Then one function per kind-pair in each stack (`c7d64dc` preview, `babff90` PDF),
  golden unchanged; `reporting/constants.ROTATION_KINDS` holds what the kinds differ in. Two
  dispatch tests cover the result-type routing above the contract. The six reporting modules
  went from 3,517 to 2,847 lines (`aba552c` → `babff90`). Not done: a look at the preview and the PDF on Windows.
- **R15** (`06c4ccf..6069d8c`), four commits. `LoadCaseDataDeleter` got its tests first
  (every result table in two result sets). `FoundationImporter` takes `allowed_load_cases`
  and the shared foundation joints, and the selective importer's five copies of it went;
  they had diverged: **defect fixed** (`9d05e54`), re-importing a vertical-displacement load
  case without an existing-data resolution failed the workbook on the table's unique
  constraint, as the copy never deleted first. Then one `DataImporter` runs every task with
  an optional per-task load-case filter (`7b0c848`; `selective_data_importer.py` removed);
  `ImportTask` names the importer and method, and (`6069d8c`) the result table and cache
  result types, from which `TARGET_SHEETS`, `TASK_CACHE_RESULT_TYPES` and the deleter
  derive. Real-data check: both Typical NLTHA folders through the folder importer give
  identical stats and rows (61,853 per folder, ids mapped to names) on `9d05e54`, after the
  merge and after the derivation (`..\RPS_Data\refactor-general\r15-*.json`); those
  workbooks hold no hinge, brace, quad, joint drift or joint acceleration sheets, which only
  the unit tests cover. Visible changes: three error nouns follow the task label ("floors
  displacements", "column axials", "brace axials"), and the per-handler parse/process/db
  timing sub-phases are gone. The eight import modules went from 2,792 to 1,922 lines
  (`354d1a7` → `6069d8c`). The plan's fifth table, `metadata_importer.py`, holds no
  per-task data today.
- Gate at `6069d8c`: pytest 1,238 passed (850 + 388), 0 failed; flake8 0; black clean; strict
  layering audit clean.
- **R16** (`dd5d090..0a3ee45`), four commits. First an ordering test with stub importers
  (call order, files and load cases per importer, progress messages, stats merge, a failed
  importer reported while the rest run) and a cache characterisation on seeded rows for walls,
  quads, column shears, column rotations and braces (no real pushover workbook holds walls or
  braces). Then (`efd76a4`) `processing/pushover/pushover_folder.py`: `scan_pushover_folder()`
  opens each workbook once for all seven parsers (they accept an opened workbook), and
  `import_pushover_results()` runs the global importer and the `IMPORT_STEPS` table. The
  workers call one function each (598 → 106 lines); gui → processing import edges 27 → 12.
  **Deviation:** each importer run stays its own transaction, not one per import, on R8's
  evidence that a folder-wide transaction locks out readers. Then (`0a3ee45`) one load-case
  helper for the three importer bases, the wall and brace copies of the category helper
  removed, one result-set helper, and `_cache_element_values` for five cache builders (the
  beam cache keeps its own max-of-absolute rule). Real-data check: scanning, importing and
  re-importing the 711Vic pushover workbook plus Piles Reactions gives an identical scan
  result, outcome and every table on `5555b49` and after each change (`..\RPS_Data\refactor-general\r16-*.json`). Visible changes:
  a workbook the scan cannot open logs one warning instead of seven debug lines; the global
  importer marks an existing set as pushover itself. Worker plus package: 5,804 → 5,268
  lines. Removed test: `test_worker_outcomes::test_pushover_import_keeps_going_past_a_failed_importer`
  (covered by the ordering test's failure case).
- Gate at `0a3ee45`: pytest 1,244 passed (857 + 387), 0 failed; flake8 0; black clean; strict
  layering audit clean.
- **R17** (`0fd4ac0..1226ce2`), four commits. First a characterisation of the worker's three
  modes (combined workbook, per-file Excel, per-file CSV) over a fake data layer. Then
  (`0680c70`) `ExportService.get_export_frame()` and `get_curve_frames()` are the one frame
  provider; the worker is a loop over `_tables()` plus a writer per mode (566 → 273 lines).
  Then (`5c40550`) `services/export/beam_rotations.py` builds the beam rotation export table
  for the per-type export and the project workbook; the table view's beam table stays
  separate (it scales x100, always summarises and filters its own scope). Then (`1226ce2`) one
  `DataAccessService.get_available_types(result_set_ids)` replaces five methods and export
  discovery's own three queries. Real-data check: every file of the three modes for the
  Typical NLTHA DES and 711Vic pushover sets, and the types offered, compared after each change
  (`..\RPS_Data\refactor-general\r17-*.json`). Visible changes: a per-file CSV export of a
  global type with no data is skipped instead of reported as an error; the combined workbook
  lists a pushover set's curves as skipped when it has none; the per-type pushover beam
  rotation sheet lists X cases before Y cases (import order, as every other sheet) instead of
  alphabetically. Worker, export package and `data_access.py`: 2,406 → 1,900 lines.
- Gate at `1226ce2`: pytest 1,252 passed (860 + 392), 0 failed; flake8 0; black clean; strict
  layering audit clean.
- **R19** (`fd8f4ea..6da46fa`), ten commits, each family characterised first:
  - Comparison builders (`fd8f4ea`, `85345e0`): one `_compare()` loop behind the three
    `build_*_comparison` wrappers (682 → 418 lines). The test covers a missing set id, a set
    with no data and a set missing the metric or joint. Visible change: a set that fails
    part-way no longer contributes the rows it read before failing. Real data: the Typical
    NLTHA comparisons are identical before and after (`..\RPS_Data\refactor-general\r19-cmp-*.json`).
  - Loader families (`110252d`, `d36fc77`): `tests/gui/test_view_routes.py` pins what 85 tree
    selections show; then `POINT_VIEWS`, `COMPARISON_POINT_VIEWS` and `JOINT_VIEWS` with one
    loader each, and `view_loaders.SELECTION_VIEWS` replaces the event handler's if-chain
    (loaders, `view_loaders.py` and `event_handlers.py`: 1,788 → 1,057 lines). Visible changes:
    error messages name the view ("Error loading all quad rotations: …"), the empty quad
    comparison is titled "All Quad Rotations Comparison", and the "> " title prefix is gone.
  - Import dialogs (`1de69b0`, `79a4efc`): `gui/components/load_case_checklist.py` replaces the
    four checklists, and the pushover-global and time-history dialogs no longer paint checkmark
    PNGs into `%TEMP%` (checkboxes use `FormStyles.checkbox()`). `CloseGuard` keeps all five
    import dialogs open while their scan or import worker runs ("Still working"). Dialogs plus
    checklist: 3,647 → 3,379 lines.
  - Scatter widgets (`973b84c`, `aaaeb34`): each part existed twice, not three or four times (the
    legend card three times, counting the averaged comparison plot).
    `gui/components/scatter_parts.py` holds `HoverCrosshair`, `ResultSetLegend`, the scatter
    palette and `joint_value_label()` (widgets plus parts: 2,108 → 1,932 lines). Visible changes:
    the joint comparison legend uses the square swatch and type of the others; an unknown joint
    type raises instead of labelling the axis "Value". The scatter palette (orange first) still
    differs from the line comparisons' (blue first): left to the owner, marked `TODO`.
  - Moves (`2ede80c`, `6da46fa`): `services/result_service/transformers.py` and
    `database/repositories/time_series.py`; `services` no longer imports `processing`. The
    pushover importers use `Session.get`. No behaviour change.
  - In all: `src` 2,416 lines removed, 988 added; tests 1,232 added, 102 removed.
- Gate at `6da46fa`: pytest 1,374 passed (865 + 509), 0 failed, 0 skipped; flake8 0; black clean;
  strict layering audit clean, with no services→processing edge left.
- **R20** landed in S1 (`657c887`): `alembic` is a dev package and `RPS.spec` bundles neither
  the folder nor its imports. `docs/DEPLOYMENT.md` still listed them in the bundle; corrected
  with R21. Not verified: no frozen build was made on this branch (§4's frozen-build smoke).
  **Resolved** in `5c6214e`: `build.bat` step 4 smoke-tests every frozen build
  (`pyproject.toml` beside `RPS.exe`, `RPS.exe --verify-icons` exits 0 and writes its report).
- **R21**: `ARCHITECTURE.md` now states the GUI-worker rule (§1), 32 per-project tables (§2),
  transformers as display-time code with the generic registry (§4, §5, §11), import without
  transformers (§6), the shared scatter and import-dialog parts (§8), `SELECTION_VIEWS` for new
  views (§11), current test counts (§10) and the provider cache size (§12); "element results
  limited to piers" is gone from §13. `CLAUDE.md` gets the build script and the table count with
  the two hinge tables; `dev_watch.py` (deleted in `23caa91`) leaves `CLAUDE.md`, `AGENTS.md`,
  `README.md` and `CONTRIBUTING.md`. `docs/DEPLOYMENT.md`: no alembic in the bundle,
  `pyproject.toml` beside `RPS.exe`, the icon is set, and the data folder is next to `RPS.exe`
  (`config/runtime_paths.py`), not `%APPDATA%`. The audit's §8 step 4 item did not hold
  (`dataset_loaders.py` exists and holds the wrappers it names) and was dropped.
