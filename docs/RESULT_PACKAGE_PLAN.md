# Result package v0 (RPS side): the IMPORT_DATA document, versioned and checked

Status: **R1-R4 implemented; R6 pending; R5 awaits the OPS fixture.**
Originally written 2026-10-18 from `main` (last commit 2026-07-10,
v2.23) with 113 modified and 36 untracked files, including four uncommitted alembic versions.
This is work package **1.5**, later **R5**, of the SGL Vault's
`Research Directions/SIP/Portfolio Integration Plan.md`. Decisions D-d and D-e are cited there
and never restated here. RPS-App, the web port, follows in its own later lane (Vault 3.4) and
reads the same document.

RPS is the result plane of the SIP demonstrator chain. Its `IMPORT_DATA` document is already the
contract every producer speaks: this application exports and imports it, and OPS's
`rps_export.py` writes it from OpenSees results. What the document lacks is a version, the units
and conventions it assumes, who produced it, and a digest a consumer can check. This plan adds
those fields without changing a single existing key, so every workbook exported before this plan
still imports.

## 0. How to execute this plan

Runs on Windows in this repository (`pipenv`, as `AGENTS.md` shows). Read in this order:
`AGENTS.md`, `ARCHITECTURE.md` (import and export sections), this file, then only the modules each
step names.

- Prerequisite: the working tree is committed (Vault plan WP 0.3): on 2026-10-18 the uncommitted
  2.24 work modifies `src/config/result_config.py`, the `src/services/export/` modules and their
  tests, which this plan reads and changes, so a worktree from the July tip is not an option. The
  four alembic versions are the owner's call to commit or discard before R1. If `git status` shows
  modified tracked files, stop and report.
- Branches are `package/r<n>-<slug>`, each from the previous phase's branch; at every commit:

  ```powershell
  pipenv run pytest                      # whole suite (pyproject [tool.pytest.ini_options])
  pipenv run pytest tests/services -q    # focused
  pipenv run black <touched Python files>
  pipenv run flake8 <touched Python files>
  pipenv run flake8                     # compare findings against main
  ```

  Owner clarification, 2026-10-19: "clean" means no lint findings beyond `main`;
  new files must have zero findings. The R1 baseline at `d1fb660` is 214 findings
  across 97 existing files. Compare findings, not only counts. Baseline cleanup
  is outside this lane. Format only touched Python files; do not run Black over
  the whole tree. The whole-tree Black stall is an environment issue.

- Vocabulary. **Refuse** means raise the import service's existing error type with the quoted
  message, shown in the import dialog. **Record** means written once. **Frozen** means forbidden.
- Never: rename, remove or re-type an existing key of the `IMPORT_DATA` document; change what any
  result sheet contains; change a database model or add an alembic version (if one seems needed,
  stop and ask); add a dependency; refuse a legacy document that has no `schema_version`.
- Report at every gate as the Vault plan requires: phase and step, branch and commits, test counts
  before and after with the exact command, files touched with every caller, refusals, skips,
  `TODO`s with removal conditions.
- Stop and ask only when a gate fails for a reason outside this plan, a frozen item would change, a
  step would delete data, or a Vault decision is not taken.

## 1. Verified starting point (2026-10-18)

| Piece | State |
|---|---|
| Export | `src/services/export/excel_writer.py` line 89 calls `ImportDataBuilder(context, app_version).write_import_data_sheet(writer, metadata, result_sheets)` (`export/import_data.py`). The document: `version` (app version), `export_timestamp`, `project {name, slug, description, created_at}`, `result_sets`, `result_categories`, `load_cases`, `stories {name, sort_order, elevation}`, `elements`, `result_sheet_mapping`, `normalized_data {story_drifts, story_accelerations, story_forces, story_displacements, absolute_maxmin_drifts, quad_rotations, wall_shears}`, `cache_data {global_results_cache, element_results_cache, joint_results_cache}`; serialised with compact separators, split into 30000-character chunks, one per row of column `import_metadata` on sheet `IMPORT_DATA`. Serialisers in `export/serialization.py`. |
| Import | `src/services/import_service.py::ImportService.import_project_excel` runs `import_metadata` (names to ids, `ImportMappings`), `import_database_from_json` (`import_database_json.py`, normalized tables and caches by name), then `import_result_data` for the result sheets. `import_preview.py::preview_import` reassembles the JSON, requires the sheets `README`, `Result Sets`, `Load Cases`, `Stories`, `IMPORT_DATA`, and checks the result sheets named in `result_sheet_mapping`. |
| Models | `src/database/models/`: `core.py`, `structure.py`, `result_sets.py`, `global_results.py`, `element_results.py`, `joint_results.py`, `cache.py`, `pushover.py`; brace axials exist here already. |
| Result types | `src/config/result_config.py`: `ResultTypeConfig(name, direction_suffix, unit, decimal_places, multiplier, y_label, plot_mode, color_scheme)` and the variant specs; the storage units are derived from `multiplier` and the importers in R1.1, never assumed. |
| Tests | `tests/services/` (export writer, sections, pushover, result service, providers, cache invalidation), `tests/processing/`, `tests/integration/`, shared SQLite fixtures in `tests/conftest.py`; reference inputs under `test_input/` (`Typical NLTHA DES`, `Typical NLTHA MCE`, `Typical Pushover Results`, `Typical TH Data`, workbooks). |
| Producers | This application; OPS (`C:\SoftDev\OPS\src\ops\results\rps_export.py`, verified against this repository's serialisers, writes `version: "ops-0.1.0"`, stories top first, `results_matrix` values as JSON strings keyed `{case}_{X|Y}`, result types `Drifts`, `Accelerations`, `Displacements`, `Forces`). |
| Absent | A schema version, units, conventions, producer identity, provenance, rights and a digest on the document; a schema file producers can validate against; a `.json` sidecar for consumers that do not read Excel. |

## 2. The contract: `rps.result-package.v0`

The existing document plus the following top-level keys. Nothing existing changes.

```json
{
  "schema_version": "rps.result-package.v0",
  "producer": {"software": "RPS", "version": "2.24", "connector_id": "rps.export.excel", "exported_at": "2026-10-18T09:00:00Z"},
  "units": {"length": "mm", "force": "kN", "acceleration": "g", "drift": "ratio"},
  "conventions": {
    "story_sort_order": "0 is the top story, increasing downward",
    "directions": ["X", "Y"],
    "envelope": "abs is the largest magnitude over the case's steps; max and min keep their sign",
    "results_matrix_keys": "{case}_{X|Y}, values JSON-encoded strings"
  },
  "provenance": {"run_manifest": null, "fidelity": null, "notes": ""},
  "rights": {"statement": "Results produced by the user's own analysis; no third-party data redistributed."},
  "digest": "<sha256 of the canonical bytes of the document without the digest key>",
  "version": "2.24", "export_timestamp": "...", "project": {}, "result_sets": [], "...": "every existing key as today"
}
```

Rules, enforced on import and tested:

R1.1 correction approved by the owner on 2026-10-19: acceleration storage is `g`,
not the original example's `mm/s2`. The configuration's `g` display unit and
`1.0` multiplier, unchanged-value importer and serializer, and model annotation
agree. Use `g` in the contract and preserve all values; evidence is recorded in
`docs/RESULT_PACKAGE.md`.

| Rule | Detail |
|---|---|
| Legacy | A document without `schema_version` is a legacy export: it imports exactly as today and the preview carries the warning "Legacy package: no version or digest". Never refused. |
| Version | `schema_version` present and not `rps.result-package.v0`: refuse "Unsupported result package version: <value>". |
| Required fields | A v0 document missing `producer`, `units`, `conventions`, `rights` or `digest`: refuse "v0 package missing <field>". `provenance` may be null-valued but must be present. |
| Units | `units` must equal the storage unit table of R1.1; refuse "Unit <value> for <quantity> is not the storage unit <expected>; convert before export". No conversion on import. |
| Digest | Canonical bytes are `json.dumps(document_without_digest, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)` encoded UTF-8, after replacing every float with an integral value by the int. Refuse "Package digest mismatch" on a difference. This is the rule the Vault's shared vocabulary package carries (D-c); it is implemented locally and parity-tested later. |
| Names | As today: stories, load cases, result sets and categories resolve by name; a row naming an unknown story or case is skipped with the existing warning, not refused (legacy behaviour kept). |

## 3. Phases

### R1 — Schema and contract module

- **Read:** `src/config/result_config.py`; `src/services/import_results.py`;
  `src/services/export/serialization.py`; `src/database/models/global_results.py` and `cache.py`.
- **Do:**
  1. R1.1 Derive the storage unit table for drifts, displacements, accelerations and forces from
     the `multiplier` values and the importers; write it with file and line references at the top
     of `docs/RESULT_PACKAGE.md` (new).
  2. R1.2 `docs/contracts/result_package_v0.schema.json` (JSON Schema 2020-12): the full document,
     existing keys described as they are, the new keys required, `additionalProperties: false` at
     the top level only (existing nested rows keep their current freedom).
  3. R1.3 `src/services/result_package.py`: `canonical_bytes(document)`, `digest(document)`,
     `is_legacy(document)`, `validate(document) -> list[str]` returning the refusal messages of §2
     in order, `STORAGE_UNITS` from R1.1, `attach_v0_fields(document, producer) -> document`.
- **Proof:** `tests/services/test_result_package.py`: a valid v0 document validates; each refusal
  fires on a one-field mutation; a legacy document is legacy and valid; a recorded fixture digest
  reproduces; `1.0` and `1` give one digest.

### R2 — Export writes v0

- **Read:** `export/import_data.py`, `export/excel_writer.py`, `export/excel_sections.py`
  (`write_readme_sheet`), `tests/services/test_export_writer.py`, `test_export_excel_sections.py`.
- **Do:**
  1. R2.1 `ImportDataBuilder.write_import_data_sheet` builds the document as today, then
     `attach_v0_fields` with `producer = {"software": "RPS", "version": app_version,
     "connector_id": "rps.export.excel", "exported_at": <now, UTC, ISO>}`, computes the digest and
     chunks the result. The existing `version` and `export_timestamp` keys remain.
  2. R2.2 The README sheet gains two rows: `Package:` `rps.result-package.v0` and `Digest:` the
     first twelve characters.
  3. R2.3 The export also writes `<workbook stem>.result-package.json` beside the workbook: the same
     document, pretty-printed, for consumers that do not read Excel (CAL, diffing). The export
     dialog's completion message names both files.
- **Proof:** export tests assert the new keys, the digest's validity (recompute equals stored) and
  the sidecar's equality with the sheet content.

### R3 — Import validates v0

- **Read:** `import_preview.py`, `import_service.py`, `import_metadata.py`,
  `import_database_json.py`, the import dialog that shows `ImportPreview` (locate under
  `src/gui/dialogs/`).
- **Do:**
  1. R3.1 `ImportPreview` gains `package_version` (`"legacy"` or the version string),
     `producer` (software and version or empty), `digest_state` (`"verified"`, `"mismatch"`,
     `"absent"`). `preview_import` fills them with `result_package.validate` and sets `can_import`
     false on any refusal, adding the messages to `warnings`.
  2. R3.2 `import_project_excel` runs `validate` before `import_metadata`; a refusal raises before
     any row is written. Legacy documents pass with the warning.
  3. R3.3 The import dialog shows package version, producer and digest state on its summary.
- **Proof:** `tests/services/test_import_package.py`: a v0 workbook previews as verified and
  imports; a tampered digest previews as mismatch and refuses; a wrong unit refuses before any
  write (the project count is unchanged); a legacy workbook imports with the warning.

### R4 — Fixtures and round trip

- **Read:** `tests/conftest.py` fixtures; `test_input/Typical NLTHA DES`.
- **Do:**
  1. R4.1 Build project A in a temporary database from `test_input/Typical NLTHA DES` through the
     existing import path; export it; import the exported workbook as project B; assert the
     normalized tables and caches of A and B are equal row for row.
  2. R4.2 Export B; assert the two exported documents are equal except `producer.exported_at` and
     `export_timestamp`, and their digests are equal after removing those two keys.
  3. R4.3 Commit the exported workbook of A as `tests/resources/result_package/typical-des-v0.xlsx`
     with a `.source` file naming the input folder and the commit, for RPS-App's parity lane.
- **Proof:** both tests green; the fixture is reproducible (a second export is byte-identical
  except the timestamps).

Owner clarification, 2026-10-19: compare document bytes with producer and timestamps
masked and nothing else. The test explicitly masks `producer`, `export_timestamp`,
`project.created_at`, and `result_sets[*].created_at`; it validates both original
digests, then recomputes the derived checksum after masking. It preserves list
order and numeric types. Commit the application-exported workbook and its unchanged
JSON sidecar as `typical-des-v0.xlsx` and `typical-des-v0.json`, with a `.source`
receipt naming the input, application commit and generation command, for OPS to vendor.

R4 correction approved by the owner, 2026-10-19: restore drift category associations
only where existing max/min records identify one result set with one Global
category; retain legacy acceptance and unset associations when evidence is missing
or ambiguous. Include category type in the internal import mapping to distinguish
Global and Joints categories both named `Envelopes`. The initial regression lost
`Drifts_X`/`Drifts_Y`; the corrected round trip preserves both and passes the
document byte comparison and all ten represented tables' row comparisons.

### R5 — OPS fixture (after OPS O3, Vault WP 2.1, delivers it)

- **Do:** copy `C:\SoftDev\OPS\fixtures\result_package\pilot-v0.xlsx` (same machine) to
  `tests/resources/result_package/ops-pilot-v0.xlsx` with the OPS commit in a `.source` file;
  preview and import it in a test; assert the story count and the drift maximum equal the values
  OPS's receipt states.
- **Proof:** the test passes without edits to the importer. If it does not, the difference is a
  contract defect: report it to both lanes rather than patching around it.

### R6 — Documentation

- **Do:** `ARCHITECTURE.md` section "Result package v0" (document shape, rules, legacy behaviour);
  `PRD.md` requirement with success metric "a producer's document validates against the schema
  file"; `docs/RESULT_PACKAGE.md` for producers (fields, units, conventions, digest rule, sidecar);
  version bump following the repository's convention (`docs/README.md` or the changelog).

## 4. What stays out

- RPS-App (the web port): its parity lane reads this plan's §2 and the committed fixtures.
- A `.json` import path: the desktop imports workbooks; the sidecar is for consumers.
- Element, joint and pushover semantics beyond what the document carries today.
- Any model or alembic change; any change to the result sheets.

## 5. Acceptance

- **A.** Every workbook under `test_input/` and every pre-plan export still imports (legacy path),
  with the legacy warning.
- **B.** A v0 export round-trips through import and export byte-identically except timestamps.
- **C.** Every refusal of §2 has a test that triggers it.
- **D.** R5: the OPS pilot workbook imports unchanged.

## Appendix A — session brief

> Execute work package 1.5 from `docs/RESULT_PACKAGE_PLAN.md` in this repository, on Windows.
> Read §0 first, then do R1 to R4 and R6 in order, one branch per phase, stopping at each gate to
> report in the plan's format. Decisions D-d and D-e are embodied in §2 and §4 at their
> defaults. Legacy exports are never refused. Do not start before the 2.24 work is committed (0.3).
