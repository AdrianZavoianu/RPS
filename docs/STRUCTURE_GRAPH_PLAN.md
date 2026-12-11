# Lane l6-receipt: import receipts

Baseline: `30a1c93ac342a00bfbe5b7b600375211e0110177`, branch
`structure-graph/l6-receipt`. Scope is the assigned receipt service, import hooks,
row accounting, two new test modules, vendored CGK inputs and specified docs.
The CGK contract and ten digest cases were copied first, with verified SHA-256
values and provenance sidecars. This plan precedes implementation.

## Findings from the baseline

- `ImportService.import_project_excel` reads `IMPORT_DATA`, calls
  `result_package.validate`, then creates the project, imports metadata, and
  imports normalized/cache rows. Validation refusal precedes all database writes.
- `import_metadata` returns database-local IDs in `ImportMappings`.
  `ResultSet.analysis_type` defaults to `NLTHA`; the importer does not copy an
  analysis type from the package. Receipts must read the created database rows.
- `import_database_json` already counts successful inserts in ten categories;
  existing name-resolution conditions determine skips. Return these counters
  plus input-count minus imported-count, without changing those conditions.
- `result_package.canonical_bytes` deliberately removes top-level `digest`.
  Store D5 must retain it, reuse `_integral_floats`, and reject non-string keys.
- Project creation uses a catalog and per-project database. Existing result-set
  names are unique: importing again into an unchanged destination already fails
  at the baseline. Receipt idempotence must not bypass or alter that behavior.
- Tests provide `isolated_application_storage` and an OPS pilot workbook/JSON
  pair. The existing package tests must remain unchanged.

## Implementation and verification

1. Add local D5, strict store-pointer checks, producer metadata, receipt building,
   and create-only staging in `exchange_receipt.py`. Resolve explicit store first,
   then `SIP_PROJECT_STORE`; no configured store means no receipt operations.
2. Read workbook bytes once when configured, so the artifact is exactly the
   workbook parsed. Check the store before database access. On package validation
   refusal, stage a refused receipt and raise the original message. On successful
   import, stage before the final success callback; failures explicitly report
   that database import succeeded but staging did not.
3. Preserve the first receipt's real UTC creation time when an otherwise
   identical receipt already exists. Verify repeat staging and equivalent imports
   into fresh disposable databases produce identical bytes and no extra files.
   Preserve the baseline duplicate-destination refusal.
4. Stage temporary files before making final files visible; accept identical
   existing content, reject conflicting content, and roll back newly created
   files on handled failures. Follow the contract's one-writer constraint.
5. Test all ten CGK digests; canonical bytes and envelope/reference rules; OPS
   database counts; unknown-name skips against unconfigured imports; validation
   refusals; store preflight; legacy/no-store paths; retries and staging failures.
6. Add one authoritative receipt section to `RESULT_PACKAGE.md`, plus one line
   each in `ARCHITECTURE.md` and `PRODUCT.md` (then `PRD.md`). Run the required focused suite, full
   pytest suite, repository Black check, and Flake8 on changed Python files.

## Boundaries

No model, migration, GUI, existing package key/sheet/refusal, dependency, or
history changes. CGK alone publishes staging. Filesystem rollback handles normal
I/O exceptions; multi-file crash transactions and concurrent writers are not
provided by the v1 store contract. Receipt retries retain the first observation's
time, rather than inventing a deterministic import timestamp from the package.
