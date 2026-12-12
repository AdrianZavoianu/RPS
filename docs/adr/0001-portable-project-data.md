# ADR-0001 — Project data outside the checkout, portable project folders, import provenance

- **Status:** accepted (2026-12-12); implemented on `feat/portable-data` (P1–P7 of
  [the plan](../PLAN-portable-data.md), which holds the stage evidence).
- **Context:** RPS kept its catalog, project databases, settings, logs and private
  real-project workbooks inside the checkout (`data/`, `test_input/`). The code should
  travel through GitHub and project data separately, to other Windows machines (SSH or a
  file share), and a stored result should name the code and dependencies that produced
  it. Adapted from OPS ADR-0050 (project data folder) and ADR-0051 (portable projects and
  code provenance).
- **Decided by the owner (2026-12-12):** frozen builds default to `Documents\RPS`; a
  copied project folder is registered by an explicit Register click; destination
  machines run Windows; SAS launches keep their storage binding; a provenance table in
  each project database; `.xls` refused; import replay options deferred.

## Decision 1 — one data root, resolved on first use

The data root holds `catalog.db` and `projects/<slug>/<slug>.db`. It is, in order: a SAS
or CLI binding; `RPS_DATA_DIR` (absolute); in a frozen build `Documents\RPS` (refused when
OneDrive syncs it); otherwise start-up stops and names the variable, so a source checkout
never writes data into itself. Settings and logs are machine state, in
`%LOCALAPPDATA%\RPS`. The editor lease stays in the data root it guards
(`config/runtime_paths.py`, [ARCHITECTURE.md](../../ARCHITECTURE.md#data-and-state-roots)).

## Decision 2 — the project folder is the transfer unit

A project folder carries everything about its project; the catalog is a local index and
does not travel. Listing and inspecting read databases with SQLite `mode=ro`. A folder
without a catalog row shows as "Not registered"; Register re-checks it (canonical slug,
exact `<slug>.db`, no journal, `quick_check`, one project row, no name clash) and adds a
catalog row only. Nothing registers automatically, so a folder whose delete failed does
not come back by itself.

## Decision 3 — import provenance as an append-only table

`result_materializations` gets one row per committed import unit, written in the
transaction that commits the data: scope, source file names and SHA-256 (no paths),
outcome, RPS version, commit, dirty flag, `Pipfile.lock` hash, Python version and
environment check. Unknown is stored as NULL and shown as unknown, never clean. A frozen
build carries the identity of its build checkout (`build-identity.json`, written only
from a verified environment). Results imported earlier are "Not recorded"; nothing is
backfilled. The table is additive: `create_all` adds it on a writable open, and older RPS
versions ignore it.

## Decision 4 — private workbooks leave the checkout

Real-project workbooks live under `RPS_LOCAL_DATA` and are checked by fingerprint;
CI keeps coverage with small trimmed fixtures in `tests/resources/`. The repository
hygiene check refuses tracked data files outside `tests/resources/`.

## Alternatives

- **Whole data root as the transfer unit.** Moves unrelated projects and machine state
  together and forces catalog merges; kept only for full-machine backup.
- **Result package as backup.** It covers ten tables; it stays the exchange format.
- **Drop the catalog.** SAS identity reads catalog rows.
- **Automatic registration.** Rejected by the owner.
- **Provenance columns on `result_sets`.** Column changes do not reach existing databases
  under `create_all`, and one stamp per set loses the history of re-imports.
- **No identity in frozen builds (as OPS).** The frozen exe is RPS's main distribution.

## Consequences

- Moving a project and reproducing its results:
  [DEPLOYMENT.md, Moving a project](../DEPLOYMENT.md#moving-a-project-to-another-machine).
- Editing a database with an RPS version older than this change is unsupported: it would
  write results without events.
- Not recorded: the import choices needed to replay an import automatically (for example
  the foundation joint selection). A result is traceable; reproducing it means repeating
  those choices.
