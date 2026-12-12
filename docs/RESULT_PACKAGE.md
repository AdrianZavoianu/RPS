# Result package v0

This is the authoritative producer/consumer contract for
`rps.result-package.v0`. The execution plan, finished and kept in
`RPS-evidence/docs/RESULT_PACKAGE_PLAN.md` (ADR-0002), records phase completion; the [schema](contracts/result_package_v0.schema.json) describes the
complete document. The contract versions the existing `IMPORT_DATA` document;
it does not introduce a separate payload or change existing keys or values.

## Storage units (R1.1)

The contract describes stored values, before display formatting. These units were
derived from the named R1 modules at baseline commit `7cbfad0`. The importer evidence points at
the live package importer, `src/services/import_database_json.py`, since the unused
`import_results.py` was deleted (2026-12-09); `tests/services/test_result_package.py`
(`test_unit_evidence_and_importer_preserve_values`) pins it:

| Quantity | Storage unit | Evidence |
|---|---|---|
| Drift | `ratio` | `src/config/result_config.py:101-105` displays `%` using multiplier `100.0`; `src/services/import_database_json.py:99` stores `drift` unchanged. |
| Length (displacement) | `mm` | `src/config/result_config.py:167-171` displays `mm` using multiplier `1.0`; `src/services/import_database_json.py:213` stores `displacement` unchanged. |
| Acceleration | `g` | `src/config/result_config.py:123-127` displays `g` using multiplier `1.0`; `src/services/import_database_json.py:139` stores `acceleration` unchanged; `src/database/models/global_results.py:58` explicitly identifies g units. |
| Force | `kN` | `src/config/result_config.py:145-149` displays `kN` using multiplier `1.0`; `src/services/import_database_json.py:179` stores `force` unchanged. |

`src/services/export/serialization.py:61-124` emits these normalized values
directly. Its cache serializers (`:180-256`) retain `results_matrix` values
unchanged. This establishes the existing package representation; it does not
calibrate source analysis results or introduce a conversion.

**Approved correction, 2026-10-19:** the plan's original example declared
`acceleration: "mm/s2"`. R1.1 found storage in `g`; the owner approved using `g`
in the contract while preserving every stored and exported value. No model,
result sheet, or existing document key changes to accommodate the declaration.

## Document fields and defaults

Keep all existing top-level fields: `version`, `export_timestamp`, `project`,
`result_sets`, `result_categories`, `load_cases`, `stories`, `elements`,
`result_sheet_mapping`, `normalized_data` and `cache_data`. The schema describes
their existing structures. Never rename, remove or re-type these fields, their
nested records or JSON-encoded matrix strings. The application version in
`version` is distinct from the contract identifier in `schema_version`.

Add the following seven fields. This example is an additive fragment; producer
version, export time and digest must describe the actual complete document:

```json
{
  "schema_version": "rps.result-package.v0",
  "producer": {
    "software": "RPS",
    "version": "<producer version>",
    "connector_id": "rps.export.excel",
    "exported_at": "2026-10-19T00:00:00Z"
  },
  "units": {"length": "mm", "force": "kN", "acceleration": "g", "drift": "ratio"},
  "conventions": {
    "story_sort_order": "0 is the top story, increasing downward",
    "directions": ["X", "Y"],
    "envelope": "abs is the largest magnitude over the case's steps; max and min keep their sign",
    "results_matrix_keys": "{case}_{X|Y}, values JSON-encoded strings"
  },
  "provenance": {"run_manifest": null, "fidelity": null, "notes": ""},
  "rights": {"statement": "Results produced by the user's own analysis; no third-party data redistributed."},
  "digest": "<sha256 of the complete document's canonical bytes>"
}
```

Every added field is required for v0; `provenance` may itself be null. A producer
can supply provenance and a rights statement; absent values use the defaults
shown above. No run identity or fidelity value is inferred. The units declare
stored values, not display multipliers. Conventions describe the existing story
order, directions, signed envelopes and encoded matrix keys; no conversion or
reinterpretation occurs. Embedded matrix strings remain byte-for-byte strings
when computing the digest.

## Workbook rules

A versioned package, one that carries `schema_version`, requires only the
`IMPORT_DATA` sheet. Its first row is a header containing `import_metadata`; the
cells below it in that column hold the JSON document in consecutive chunks, which
the importer concatenates in row order, skipping empty cells. RPS writes
30,000-character chunks, within Excel's 32,767-character cell limit. Every other
sheet is the producer's presentation and is not read by the importer. A `README`
sheet with the `Package:` and `Digest:` rows described under
[Project workbook export](#project-workbook-export-r2) is recommended. If
`result_sheet_mapping` names sheets the workbook lacks, the preview warns
`Missing result data sheets: <names>` without disabling import.

A legacy document, without `schema_version`, keeps the original check: the
workbook must also contain `README`, `Result Sets`, `Load Cases` and `Stories`,
or the preview reports `Missing required sheets: <names>` and disables import.
The import service itself reads only `IMPORT_DATA` in both cases.

**Owner decision, 2026-10-19 (R5):** the sheet-name check verified nothing this
contract specifies, so it no longer applies to versioned packages.

## Import rules and exact messages

| Check | Behavior / exact message |
|---|---|
| No `schema_version` | Legacy import is never refused by contract validation; warn `Legacy package: no version or digest`. |
| Unsupported version | Refuse `Unsupported result package version: <value>`. |
| Missing v0 field | Refuse `v0 package missing <field>` for `producer`, `units`, `conventions`, `provenance`, `rights` or `digest`. |
| Storage unit mismatch | Refuse `Unit <value> for <quantity> is not the storage unit <expected>; convert before export`. No conversion on import. |
| Digest mismatch | Refuse `Package digest mismatch`. |
| Unknown story or case in a row | Retain the existing name-resolution skip behavior; this is not a new package refusal. |

The following local helper rules define digest construction and validation order.

## Contract module and schema (R1)

The producer schema is [result_package_v0.schema.json](contracts/result_package_v0.schema.json),
using JSON Schema 2020-12. It describes the existing `IMPORT_DATA` document plus
seven additive keys: `schema_version`, `producer`, `units`, `conventions`,
`provenance`, `rights`, and `digest`. Only the top-level object forbids additional
properties; existing nested records retain their freedom.

`src/services/result_package.py` provides the local contract helpers. It has no
database, Excel, or third-party validation dependency. Export integration and
import enforcement are implemented in R2/R3 of the execution plan
(`RPS-evidence/docs/RESULT_PACKAGE_PLAN.md`).

- `attach_v0_fields(document, producer)` returns an independent copy with the v0
  fields and digest. The caller supplies the producer and export timestamp.
  Existing payload keys and values remain intact; supplied provenance and rights
  are retained, otherwise the plan's defaults apply.
- `canonical_bytes(document)` excludes only the top-level `digest`. It replaces
  every integral float recursively with an int, then applies
  `json.dumps(..., sort_keys=True, separators=(",", ":"), ensure_ascii=False,
  allow_nan=False)` and encodes UTF-8. Strings containing JSON are not parsed or
  rewritten. Non-finite numbers cannot be canonicalized.
- `digest(document)` returns the lowercase SHA-256 hex digest of those bytes.
- `is_legacy(document)` is true exactly when `schema_version` is absent.
- `validate(document)` returns refusal strings in version, required-field, unit,
  then digest order. It never rejects a legacy document; callers carry the warning
  `Legacy package: no version or digest`. An unsupported version stops v0 checks.
  Missing v0 fields are reported in producer, units, conventions, provenance,
  rights, digest order. Provenance may be null. Unit declarations must match the
  table exactly; an undeclared quantity has no storage unit (`None`). A present
  digest is checked even when another field fails, so a mutation can produce both
  a field refusal and `Package digest mismatch`.

Runtime validation implements the import refusal rules above. The published
schema additionally describes producer and payload structure for producers;
it is not loaded as a general-purpose runtime validator.

## Project workbook export (R2)

Full-project Excel exports attach v0 fields after building the existing document.
The producer is `RPS`, with the export service's version, connector ID
`rps.export.excel`, and a UTC ISO `exported_at` timestamp. The original `version`
and local `export_timestamp` fields keep their existing meanings and types.
Result sheets and serialized payload values are unchanged.
The committed fixture records the existing export service identifier `2.7` in
both `version` and `producer.version`. Those values are preserved independently
of the repository's v2.25 release metadata and the v0 schema identifier.

The hidden `IMPORT_DATA` sheet still stores compact JSON in 30,000-character
chunks under `import_metadata`. Its builder returns the same document to the
project exporter. The README remains the first worksheet and adds two rows:

| Column A | Column B |
|---|---|
| `Package:` | `rps.result-package.v0` |
| `Digest:` | First twelve characters of the document's full digest |

For the committed Typical DES pair the digest prefix is `9e9cf24225b2`.
The complete 64-character digest remains in the document and sidecar.

After preparing and formatting the workbook in memory, the exporter first writes
`<workbook stem>.result-package.json` beside it: the same complete document,
pretty-printed with two-space indentation, UTF-8 and a trailing newline.
The digest covers the complete document except its own top-level key, including
producer metadata and both export timestamps.

The completion dialog lists both files. The workbook is written to a temporary
file after the sidecar succeeds, then replaces the destination only when complete.
Handled write failures clean up partial files and remove the new sidecar; when
overwriting an existing export, the previous workbook and sidecar are preserved.
Success is reported only after both outputs are complete. Standalone
dataset exports retain their existing output behavior. The sidecar is for other
consumers; desktop JSON import is outside this plan.

## Workbook import and preview (R3)

The preview reports `package_version` (`legacy` or the declared version),
`producer` (software and version, or an empty string), and `digest_state`
(`verified`, `mismatch`, or `absent`). Legacy packages show an absent digest and
the warning `Legacy package: no version or digest`; their new-field contents do
not trigger contract refusals. Sheet requirements follow the
[workbook rules](#workbook-rules).

For versioned packages, the preview lists every contract refusal and disables
import. Digest state describes canonical-byte equality independently of the
other checks: a matching digest cannot override an unsupported version or wrong
units. The dialog displays all three fields and keeps import disabled after a
project-name edit if the preview refused the package.

`ImportService.import_project_excel` re-reads and validates the document before
calling `ensure_project_context`, so refusals precede catalog/project creation
as well as metadata and result writes. It raises the existing `ValueError` with
the first refusal in contract order, unchanged. A valid prior preview does not
bypass this check. Legacy imports log their warning once and continue through
the existing import path. Name resolution and existing unknown-name skips are
unchanged; no storage-unit conversion is performed.

## Association recovery during import (R4)

The existing drift rows omit their result-set/category identity. The importer
uses `absolute_maxmin_drifts` records with the same story, load case and direction
to recover a category only when they identify exactly one result set with exactly
one `Global` category. Missing or ambiguous evidence leaves the association unset,
as in legacy imports, and logs a count; it does not refuse the document or guess
an association. This recovery changes no package key, result value or sheet format.

Category mappings include category type as well as result-set and category name.
Thus `Global` and `Joints` categories both named `Envelopes` remain distinct;
normalized story accelerations, forces and displacements use the `Global` category.

## Typical DES fixture and round trip (R4)

The vendorable pair is
[`typical-des-v0.xlsx`](../tests/resources/result_package/typical-des-v0.xlsx) and
[`typical-des-v0.json`](../tests/resources/result_package/typical-des-v0.json).
Its [source receipt](../tests/resources/result_package/typical-des-v0.source)
records the input workbook's SHA-256, the application commit and the generation
command. The JSON is the unchanged application sidecar under the fixture name.

Regenerate from the repository root with:

```powershell
pipenv run pytest tests/integration/test_result_package_round_trip.py -q --write-result-package-fixture
```

The test uses disposable catalogs and project databases with the actual
`EnhancedFolderImporter`, project runtime, `ExportService` and `ImportService`.
The desktop's folder scan is nonrecursive: this input is
`test_input/Typical NLTHA DES/711Vic_DES180_all.xlsx`, not the alternative projects
in its subfolders. It produces 10 stories, 11 load cases, one result set and 19
result sheets; the maximum absolute normalized drift is `0.0161` (ratio).

The ten normalized/cache tables represented by the document are compared row
for row, including category associations, with database-local IDs resolved by
name and database timestamps excluded. Other database tables are outside this
document's existing payload. Both workbook documents must equal their JSON
sidecars and validate before comparison.

Document comparison masks only `producer`, `export_timestamp`,
`project.created_at` and `result_sets[*].created_at`. Each original digest must
verify; after masking, its derived checksum is recomputed. The complete JSON
documents are then serialized to UTF-8 with sorted object keys, compact separators
and no non-finite numbers, and compared byte for byte. List order and numeric
types are preserved, including the distinction between `1` and `1.0`. Names,
values, units, conventions, provenance, rights and sheet mappings are not masked.
A repeated export of project A must pass the same comparison, and ordinary test
runs also compare it to the committed fixture. Regeneration writes the fixture
only after the actual round trip succeeds.

## OPS pilot fixture (R5)

[`ops-pilot-v0.xlsx`](../tests/resources/result_package/ops-pilot-v0.xlsx) and
[`ops-pilot-v0.json`](../tests/resources/result_package/ops-pilot-v0.json) are
OPS's `fixtures/result_package/pilot-v0.*` pair from OPS commit `44f3cd9`, copied
byte for byte. The [receipt](../tests/resources/result_package/ops-pilot-v0.source)
is OPS's JSON `pilot-v0.source` with one added member, `"ops_commit": "44f3cd9"`;
its `files` hashes keep the OPS file names. The workbook holds `IMPORT_DATA` and
three presentation sheets, so it imports under the [workbook rules](#workbook-rules).

`tests/integration/test_result_package_ops_pilot.py` checks the vendored bytes
against the receipt, previews the workbook as verified with no warnings, imports
it with `ImportService`, and asserts the receipt's 13 stories and maximum absolute
drift `0.008059114624121216` (ratio). It then re-exports the project and validates
the OPS document and the RPS re-export against the
[schema](contracts/result_package_v0.schema.json). The validator is local to the
test and supports only this schema's keywords, because RPS declares no
`jsonschema` dependency.

```powershell
pipenv run pytest tests/integration/test_result_package_ops_pilot.py -q
```

## Import receipt in a SIP project store

`ImportProjectExcelOptions.store_dir` selects a store; otherwise RPS uses
`SIP_PROJECT_STORE`, the [CGK store contract](vendor/cgk-store-contract.md)
default. An unset or empty environment variable disables receipts. No GUI
configuration is added. With no store, the existing import path and refusals
remain unchanged. Before reading the workbook or touching a database, RPS
requires `project.json` to contain exactly `schema_version: "cgk.store.v1"`
and a lowercase SHA-256 `identity` naming an existing `exchange/<identity>.json`.
Invalid stores raise `Invalid SIP project store: <specific reason>` and import
nothing; RPS does not initialize or repair stores.

RPS owns the new `rps.import-receipt.v1` record. It follows CGK envelope v1:
`producer` is `{app: "rps", version: <pyproject version>, commit: <checkout
commit or null>}`, `created_utc` is the receipt's actual UTC creation time, and
`inputs` is empty. The commit is determined locally without network or history
changes. Payload fields are:

| Field | Meaning |
|---|---|
| `package` | `{schema_version, digest, producer, provenance}` copied from the parsed document; absent blocks are null. Legacy documents always have null schema version and digest. |
| `rps_project` | `{id, name, slug}` observed from the imported project; null on refusal. The ID is local to the project's database. |
| `result_sets` | `[{id, name, analysis_type}]` observed from the created result sets, ordered by database ID; empty on refusal. The analysis type is the stored value, not an inference from the package. |
| `rows` | Each of the ten normalized/cache categories below maps to `{imported: n, skipped: m}` for this import; empty on refusal. |
| `outcome` | `complete` when no rows were skipped, `partial` when any were skipped, or `refused` when package validation refused the document. This is an import observation, not engineering acceptance. |
| `refusal` | The exact first package validation refusal message, otherwise null. |

The counted categories are `story_drifts`, `story_accelerations`, `story_forces`,
`story_displacements`, `absolute_maxmin_drifts`, `quad_rotations`, `wall_shears`,
`global_results_cache`, `element_results_cache`, and `joint_results_cache`.
Counts come from the existing insertion branches; skipped is input rows minus
imported rows. Missing categories have zero counts. Metadata tables and rows
inside a cache matrix are not counted separately. Existing name resolution,
category recovery, units, values, import results and database models are unchanged.

`refs` has deterministic order: the workbook, then the package identity when
available, then created result sets in database-ID order. Each entry is
`{ref: <reference>, relation: <relation>}`:

- The workbook is `{kind: "artifact", sha256: <SHA-256 of workbook bytes>,
  media: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}`
  with relation `artifact`.
- A versioned package is `{kind: "native", app: "rps", scheme:
  "result-package", id: null, digest: <document digest>, digest_contract:
  "rps-package-v0"}` with relation `corresponds`. The declared digest is retained
  even for a digest-mismatch or unsupported-version refusal. If a refused
  document has no well-formed SHA-256 digest, its declaration remains in
  `package.digest` but no unusable native reference is fabricated.
- Each created result set is `{kind: "native", app: "rps", scheme:
  "result-set", id: "<project slug>/<result set name>", digest: null,
  digest_contract: null}` with relation `output`. All five native identity keys
  are always present. Refused imports have no outputs.

RPS captures the workbook bytes once and imports that captured workbook. It
stages those exact bytes at `staging/artifacts/<raw-sha256>.xlsx` and the receipt
at `staging/exchange/<D5>.json`. The receipt bytes are canonical D5: UTF-8,
sorted keys, compact separators, integral floats normalized (including negative
zero), no non-finite values or non-string keys. Unlike package canonicalization,
D5 never removes a `digest` key. The local encoder is checked against all ten
[vendored CGK digest cases](../tests/resources/cgk/geo_digest_cases.json), with
their pinned source recorded in the adjacent `.source` file.

Staging is create-only under CGK v1's single-writer rule. Identical existing
files are accepted; conflicting bytes are refused. Both temporary files are
prepared before publishing the workbook and then the receipt. Handled failures
remove this attempt's new files and preserve pre-existing content. This is not
a multi-file crash transaction. Only `cgk store import` publishes into the
store's final directories; RPS does not publish or update an index.

An otherwise identical receipt reuses its first creation time, found in staging
or published exchange records, so retries produce identical bytes. Equivalent
imports into fresh databases with the same project/result identities stage no
extra files. Importing again into an unchanged database still encounters the
base importer's duplicate-name constraint; receipts do not bypass it. After
CGK consumes staging, a retry can recreate the identical staged pair for CGK to
recognize as already published.

Package validation refusals stage a `refused` receipt before raising the original
`ValueError`; no project is created. If staging that refusal fails, the original
message is preserved, the staging exception is chained, and an error is logged.
Unreadable workbooks and database exceptions retain their existing failure path.
Metadata and payload rows are written in one transaction, so a database
exception leaves none of them; the project row and its catalog entry, created
first, remain.
If receipt building or staging fails after the database import commits, RPS
raises `Import succeeded, but the receipt was not staged: <reason>` and does not
emit the final success callback. It does not roll back an already committed
import or claim that staging succeeded. Invalid JSON values in copied producer
or provenance blocks cannot be encoded as a CGK record and follow this explicit
staging-failure path.
