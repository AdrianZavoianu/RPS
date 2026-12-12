# Documentation

This folder contains additional project documentation organized by category.

## Main Documentation (Project Root)

Core documentation files remain in the project root for easy access:
- **[README.md](../README.md)** - Project overview and quick start
- **[PRODUCT.md](../PRODUCT.md)** - What RPS is, who it serves, requirements and roadmap
- **[ARCHITECTURE.md](../ARCHITECTURE.md)** - Complete technical architecture
- **[DESIGN.md](../DESIGN.md)** - Visual design system and UI guidelines
- **[AGENTS.md](../AGENTS.md)** - Commands and conventions for developers and coding agents
  (`CLAUDE.md` only imports it)

## Documentation Folders

### Historical material

Finished plans and old fix and implementation notes are not kept here: they live in
`RPS-evidence/docs/` beside the checkout (`REFACTOR_PLAN.md`, `RESULT_PACKAGE_PLAN.md`,
`STRUCTURE_GRAPH_PLAN.md`, `archive/`), with the rest of the sibling layout in
[ARCHITECTURE.md](../ARCHITECTURE.md#code-data-and-machine-layout) and
[ADR-0002](adr/0002-checkout-holds-what-git-holds.md).

### Other Documentation

- [Result package v0](RESULT_PACKAGE.md) - Authoritative producer contract, storage
  units, conventions, digest rule, workbook README rows and JSON sidecar behavior
- [ADR-0001](adr/0001-portable-project-data.md) - project data outside the checkout,
  portable project folders, import provenance (accepted 2026-12-12)
- [ADR-0002](adr/0002-checkout-holds-what-git-holds.md) - the checkout holds what git
  holds; reference, evidence and scratch in sibling folders (accepted 2026-12-13)
- [Portable data plan](PLAN-portable-data.md) - the stages and their evidence; planned
  2026-12-12 at `7dc2aa4`, P1–P8 done on `feat/portable-data`, not pushed
- [Producer schema](contracts/result_package_v0.schema.json) - JSON Schema 2020-12
- [Typical DES workbook](../tests/resources/result_package/typical-des-v0.xlsx),
  [JSON](../tests/resources/result_package/typical-des-v0.json) and
  [source receipt](../tests/resources/result_package/typical-des-v0.source) - OPS vendor inputs
- [OPS pilot workbook](../tests/resources/result_package/ops-pilot-v0.xlsx),
  [JSON](../tests/resources/result_package/ops-pilot-v0.json) and
  [receipt](../tests/resources/result_package/ops-pilot-v0.source) - vendored OPS producer fixture (R5)
- [DEPLOYMENT.md](DEPLOYMENT.md) - Build and deployment instructions
- [TESTING_GUIDE.md](TESTING_GUIDE.md) - Manual testing of a build
- [WINDOW_ICONS.md](WINDOW_ICONS.md) - Icon system documentation

## v2.25 — Result package v0 (2026-10-19)

Project exports publish the same versioned, unit-declared, digested document in
Excel and JSON. Workbook imports validate before writes while accepting legacy
documents with a warning; a versioned package needs only its `IMPORT_DATA` sheet.
The Typical DES fixture pair is committed and its strict application round trip
passes, and the vendored OPS pilot workbook imports unchanged and re-exports a
schema-valid package. This completes R1-R6 of work package 1.5. No database migration
or dependency change is required. Package `schema_version` remains
`rps.result-package.v0`, independent of the application release number.

## Scripts

Check and utility scripts are located in:
- `scripts/` - Utility scripts (check_excel_sheets.py, project_tools.py, etc.)
- `tests/` - Test scripts (test_*.py files)
