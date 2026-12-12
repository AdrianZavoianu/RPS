# Product - Results Processing System (RPS)

What RPS is, who it serves, its scope and requirements. How it is built is in
[ARCHITECTURE.md](ARCHITECTURE.md); its visual and interaction design is in
[DESIGN.md](DESIGN.md).

## Document info
- Status: production-ready
- Current release: v2.25 (2026-10-19)
- Last updated: 2026-12-11
- Owner: Structural engineering tools team (internal)

## Product summary
RPS is a desktop application for importing ETABS/SAP2000 Excel exports, persisting results to SQLite, and providing fast visualization, comparison, reporting, and export workflows for structural analysis data (NLTHA and pushover).

## Goals
- Reduce time to review key results (drifts, forces, displacements, accelerations).
- Provide consistent, repeatable processing and comparisons across multiple result sets.
- Offer responsive plots and tables for global, element, joint, and time-series results.
- Produce exportable outputs (Excel/PDF) suitable for review and deliverables.

## Non-goals
- Cloud or multi-user collaboration features.
- Direct ETABS/SAP2000 API integration.
- Full 3D model rendering or BIM viewer
- Web or mobile deployment.

## Target users
- Structural engineers reviewing NLTHA and pushover analysis outputs.
- Project leads preparing deliverables and reports.
- QA/peer reviewers validating envelopes and comparisons.

## Core user workflows
1. Create/open a project from the project grid.
2. Import results from a folder batch with load case prescan and conflict resolution.
3. Browse results via the tree and inspect tables/plots by direction, element, or joint.
4. Create comparison sets across multiple result sets and review ratio analysis.
5. Generate a PDF report of selected global, element and joint sections of a result set.
6. Export selected results (Excel/CSV) or export the full project.
7. Use diagnostics to review logs when imports or exports fail.

## Functional requirements

### Project management
- Maintain a catalog of projects with per-project SQLite databases under
  `<data root>/projects/{slug}`. The data root lives outside the program and source folders
  (`RPS_DATA_DIR`, or `Documents\RPS` for the installed app), so code and project data are
  updated and moved separately.
- A project folder copied into `projects/` from another machine shows as "Not registered"
  until the user registers it (Register, or Register all); a folder that cannot be
  registered says why (malformed name, missing or unreadable database, interrupted copy,
  a name already registered). Listing and inspecting never change a project file.
- A registered project whose database is missing or unreadable shows the reason and offers
  only "Remove registration", which drops the list entry and keeps the files.
- Prevent duplicate windows for the same project (single-instance per project).
- Support project deletion via catalog metadata.
- Filter the project grid by name or description (Ctrl+F) and sort it newest first or by
  name, with an explicit state when no project matches.
- Confirm a created project; refuse a name that is already taken.

### Import
- When a SIP project store is configured, stage a workbook and `rps.import-receipt.v1` for complete, partial, and package-refused imports, with actual row counts and explicit staging failures ([contract](docs/RESULT_PACKAGE.md#import-receipt-in-a-sip-project-store)).
- Support folder batch import (a folder may hold a single workbook).
- Prescan folders to discover load cases, detect conflicts, and collect foundation joints.
- Import NLTHA and pushover foundation vertical displacements without a manual
  Fou sheet. Prefer a populated Fou sheet case-insensitively; otherwise detect
  Base joints (or restrained candidate stories such as GFL when Base is absent)
  with max(abs(Ux/Uy)) <= 0.001 mm and max(abs(Uz)) > 0 across all cases/steps.
  Preserve joint order, exclude fixed and invalid-data joints, and retain
  shared foundation lists across folder imports. Success is matching the
  reference foundation joint sets and importing each selected result once.
- Allow conflict resolution and selective load case import.
- Import NLTHA global results, element results, and foundation/joint results, including floor displacements in Global, per-story joint drifts, joint accelerations (in g), per-joint displacements (in mm), and joint-reaction FZ compression/tension envelopes.
- Import wall shear hinges from wall (`W...`) rows in `Hinge States` as U2 plastic displacements in millimetres, independently of beam R3 plastic-rotation hinges.
- Import brace axial hinges from brace (`D...`) rows in `Hinge States` as U1
  plastic axial displacements in millimetres, independently of brace axial
  forces, wall shear hinges, and beam rotation hinges.
- Import pushover curves (first) and pushover results (second) into existing result sets, including foundation joint reactions (FZ compression/tension envelopes). Sheets the scan cannot read are listed in the import dialog before the import.
- Import time-series NLTHA data and associate with existing result sets.
- Record every committed import into a result set (source file names and hashes, load cases
  and families, outcome, RPS version, commit, uncommitted changes, lock hash, Python and
  environment check) and show it per result set; results imported before this was recorded
  are shown as "Not recorded", never as clean. Replaying an import automatically is out of
  scope: the import choices are not recorded.
- Provide progress updates and structured log events for each import phase.
- End a folder import with its outcome: completed, completed with N errors, or nothing
  imported. List every non-zero record count, each skipped workbook with its reason, the
  sheets of imported workbooks that no importer reads, and every prescan or import error in
  full (workbook, and sheet when known).
- In the NLTHA folder import, read every sheet by column header, so extra columns (such as
  Step Number) cannot shift values. A missing column, or text or an Excel error in a number column, stops
  that workbook's import with an error naming the file, sheet, column and (for a cell) the
  row; the folder's other workbooks still import.
- In the time-history import, keep files whose scan failed in the list with the reason (they
  are not imported), and report the stories dropped because the Story Drifts sheet does not
  list them.
- Validate versioned full-project result packages before creating a project or
  writing rows. Show package version, producer and digest state in preview, and
  display the exact contract refusal for unsupported versions, missing fields,
  storage-unit mismatches or digest mismatches. Require only the `IMPORT_DATA`
  sheet of a versioned package. Accept legacy documents without `schema_version`
  with a warning and their existing sheet check. See
  [the contract](docs/RESULT_PACKAGE.md).

### SAS job review
- Open the exact published workbook in a native read-only preview, showing
  package validation, warnings, raw SHA-256 and observed IMPORT_DATA row counts.
  Counts retain workbook granularity; cache matrices are not expanded into
  inferred entities or imported-row counts.
- Open a completed import receipt at its witnessed job data root, selecting the
  receipt's existing result set by ID and analysis context. Display receipt and
  workbook identities and observed imported/skipped counts. Open never imports.
- Report Running only for the actually loaded target. Missing data, changed
  bytes, mismatched native identities and foreign instance evidence must be
  distinguishable refusals. Navigation away withdraws the receipt association.
- Two jobs on one checkout have independent databases, settings, logs and
  lifecycle state. Closing one must leave the other running.
- SAS Down preserves pending edits and active operations. The owner resolves
  open dialogs or edits before closing; no forced termination is offered.
- Success measures: schema-valid readiness, exact non-first result-set selection,
  unchanged store/databases on Open, verified row granularity, simultaneous-job
  isolation and clean/refused close tests. Native supervisor timing and desktop
  behavior require coordinator acceptance after implementation review.

### SAS project mode
- Open an existing project of a chosen data root from a SAS project, editable as in a
  standalone start, and report Running only while that project is what is loaded.
  Identify and summary are read-only and never create or migrate a database.
- One editor per data root while a SAS project session is open: a standalone start
  refuses, and a SAS session on a data root open standalone reports busy (owner
  unknown). A missing or moved project database is reported as such, never as busy.
- The SAS suite header lists the project's apps and switches with one activation; when
  SAS cannot be reached or verified it disables switching and editing continues. A
  standalone start shows no header.
- The summary projects result sets, load cases, stories and story results with RPS's
  own units, bounded by the request.

### Processing and data model
- Normalize results into ORM tables and build cache tables for fast queries.
- Maintain global, element, joint, max/min, and time-series caches.
- Preserve story order and load case ordering consistently across views.
- Use configuration-driven result types and transformers for extensibility.

### Visualization
- Tree browser navigation for result sets, comparisons, and time-series, by mouse or
  keyboard: Enter loads the current item and an arrow-key move loads where it stops. A filter
  box (Ctrl+F, Esc clears) keeps matching items with their ancestors and subtrees.
- A Summary view per result set (NLTHA and pushover): for every stored result type and
  direction, the signed value of largest magnitude across locations and load cases, where it
  occurs, its load case, the mean over load cases at that location (NLTHA only) and how many
  load cases contributed. No engineering limits are applied.
- Copy a plot image to the clipboard or save it as PNG from the plot's context menu; the image
  includes the view's legend.
- Copy a result table, or one column, as tab-separated text (context menu or Ctrl+C), in the
  displayed order, without hidden rows or columns.
- Standard result view: table + building profile plot for directional results.
- Max/min envelope view where applicable (e.g., drifts).
- Element views for walls/columns/beams/braces; joint views for foundation results (soil pressures, vertical displacements, joint reactions).
- Wall shear-hinge views include all displacement points and per-wall displacement-over-height and Max/Min views.
- Brace axial-hinge views live under Braces and include all displacement points,
  per-brace displacement-over-height profiles, and signed Max/Min views.
- Story-scoped joint views (joint drifts, joint accelerations, joint displacements): a story selector in the content header drives both plot and table, and the selection is shared between them.
- Point inspection on individual-value scatter plots: hover a point to read its value and the element/joint that hosts it.
- Pushover curve view with table and plot plus load case mapping.
- Time-series animated view with playback controls and envelopes.

### Comparisons
- Create comparison sets across 2+ result sets.
- Offer only result types every selected result set holds; types one side lacks are excluded rather than shown as empty sections.
- Compare global, element, and joint results with ratio columns.
- Compare joint-reaction compression and tension envelopes; compare wall shear
  hinges and brace axial hinges both across all host elements and over height.
- Display comparison plots with multi-series legends.
- Offer a per-load-case mode alongside the averaged view: one plot per load case on a single scrollable page.

### Reporting and export
- Generate PDF reports with preview and print for NLTHA and pushover result sets: global
  results, element results (including wall shear hinges and brace axial hinges) and joint
  results (soil pressures, vertical displacements, joint reactions in compression and
  tension, and joint drifts, accelerations and displacements per direction), plus pushover
  curves for pushover sets. Pushover load cases print as shorthands with a key; tables use
  each result type's configured decimals; truncation and sections left out for lack of data
  are stated, never silent.
- Context-aware export dialog (NLTHA vs Pushover) with filtered result sets and types.
- Export every discovered global, element, joint, and curve result type to Excel or
  CSV, combined or per-result-set; CSV curve exports use one file per case.
- Export every selected result set to a full-project Excel workbook for re-import,
  including global, element, and joint cache data.
- Export `rps.result-package.v0` as additive fields on the existing `IMPORT_DATA`
  document and as an identical JSON sidecar. Include Package/Digest README rows,
  retain stored values and result-sheet contents, and complete or roll back the
  workbook/sidecar pair on handled write failures.

### Diagnostics and logging
- Write JSON logs to `%LOCALAPPDATA%\RPS\logs\rps.log` with import lifecycle events.
- Provide an in-app Diagnostics dialog to tail logs and open log folders, opened from
  the Doc page (Troubleshooting > Diagnostics & Logs).

### Configuration and extensibility
- Define result types in `config/result_config.py`.
- Register transformers in `services/result_service/transformers.py`.
- Provide extension points for new result types, import sources, and UI views.

## Non-functional requirements
- Desktop-only, offline operation.
- Windows 10/11 primary support; Linux/WSL2 supported for development.
- SQLite storage with per-project database files.
- Responsive UI through caching and lazy-loading of datasets.
- Safe session management with scoped transactions and error handling.
- Maintainable layered architecture (UI -> Service -> Repository -> Database).
- Automated tests via pytest for core processing and utilities.

## UX requirements
- Follow `DESIGN.md` for dark, minimal, data-first styling.
- Consistent typography, spacing, and color palette across dialogs and views.
- Subtle hover/selection states and geometric iconography (no emoji icons).
- Use consistent semantic glyphs for engineering quantities, retaining precise
  labels and units. Distinguish drift/displacement, pressure/nodal force, local
  rotation/hinge displacement, independent comparisons and response extrema.
- Share one DPI/state-aware PyQt6 adapter for migrated controls. Verify logical
  sizes at 100/125/150/200% scaling, and retain separate native disclosure and
  report inclusion states, including partially selected parents.
- Gate new domain artwork on semantic review. The revised 12-concept pilot is
  approved and integrated with tree, playback, report and shared control rendering
  (see DESIGN.md). Preserve original concepts rather than substituting stock glyphs.
- Reuse standardized dialog layouts for import, export, and reporting flows.

## Constraints and assumptions
- ETABS/SAP2000 Excel exports are the primary and supported input format, as `.xlsx` only:
  folder scans skip `.xls` files, and opening one directly is refused with an instruction to
  re-export as `.xlsx` (`.xls` needs `xlrd`, which is not a locked dependency).
- Single-user concurrency model (no shared DB writes).

## Known limitations (current)
- Single-user desktop app only (no concurrent multi-user access).
- SQLite limits for very large datasets.
- Time-series support is global results only (no element-level time series).
- A `Diaphragm Accelerations` sheet exported with Step By Step rows only (no Max/Min rows)
  imports no story accelerations.
- Rows with a blank Story or Output Case are dropped without a message.
- Soil pressure import discards story and global coordinates; joint acceleration and joint displacement imports cover UX/UY only.

## Success metrics
- Typical project folder import completes successfully with caches built.
- Engineers can locate and visualize key results within minutes.
- Exported Excel/PDF outputs are accepted for review/deliverables without rework.
- A producer's document validates against the
  [result-package schema file](docs/contracts/result_package_v0.schema.json).
- The Typical DES application export/import/export round trip preserves document
  bytes with only producer and timestamps masked, and reproduces the committed
  workbook/JSON fixture pair. The vendored OPS pilot workbook imports unchanged,
  and its RPS re-export validates against the schema file.

## Roadmap (based on current state)

### Near-term
- Expand regression tests and UI documentation.
- Add analytics/alerting views for quicker result QA.
- Improve diagnostics and traceability for imports and exports.

### Future
- Element-level time-series visualization.
- Broader element result coverage beyond piers.
- Optional external integrations for data exchange automation.
- Evaluate multi-user or shared database workflows.

## Out of scope
- Cloud collaboration, authentication, and permissions.
- Live ETABS/SAP2000 API integrations.
- Web-based deployment or mobile support.
