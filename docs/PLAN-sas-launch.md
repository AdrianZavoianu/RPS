# SAS native launch implementation

Scope: lane `rps-launch`, worktree `RPS-ui-launch`, branch `ui/launch`,
integration base `4f2668370968569bcca0a9776650e8d1fbd3a848`. Implementation is
ready for coordinator review only; native Windows acceptance remains separate.

## Contract and differences from phase 0

Use the read-only SAS export from `/home/az/SoftDev/SAS`, branch
`ui/integration`, commit `e55799368a9bd6b8a8e6174ba827f960627a844b`.
Vendor its app, launch-context and readiness schemas byte-for-byte in
`tests/fixtures/sas`, with adjacent provenance and raw SHA-256 witnesses.

- U50 added ordered template launch selectors before the generic input and
  completed-step rules. `component-from-evidence` explicitly selects the
  `results` slot's `rps.import-receipt.v1` and its recorded `data_root` path.
  RPS consumes that `target_path`; it never guesses a root or reruns import.
- The selector removes exact input references and filters by the requested
  schema; other output schemas may accompany the receipt. The general fallback
  instead requires exactly one remaining declared product. This replaces the
  phase-0 proposed SAS change; no SAS changes belong in this lane.
- The merged selector implementation chooses the latest successful matching
  slot completion, falling back to a failed completion if none succeeded.
  The generic completed-step fallback still uses the latest step. RPS does not
  reinterpret either resolution rule.
- `result-review` declares `launch = []` and uses the verified workbook input.
  Native-project locators, reviewed file hashes in `.sas/launch-inputs.json`,
  and optional `target_inputs` are now part of SAS. RPS supports its two target
  kinds only. Supplied companion witnesses must verify; they do not redefine
  target identity. Readiness equality remains `(kind, id_or_digest)`.
- Windows stop remains supervisor-owned: SAS posts WM_CLOSE to its witnessed
  Job Object. The declared direct stop command refuses with a stderr reason
  directing the caller to SAS Down; it must not acquire kill authority.

## Implementation sequence

1. Declare `open`, `readiness`, and `stop` argv in `sas.app.json`, using
   `{python} -m rps_sas_launch <command> {launch_context}`. No ports or tokens.
2. Validate immutable context, UTC calendar date, checkout/interpreter binding,
   workspace, store identity and locator containment before loading application
   storage. Bind job data before any database module initializes; settings,
   logs and atomic status belong to `.rps/launches/<instance_id>` in that job.
   Existing-only SQLite access must cover UI and worker sessions without
   `create_all`, legacy renames or accidental database creation.
3. Verify raw workbook SHA, retain one byte snapshot, and reuse preview parsing
   and rendering without catalog lookup or import actions. Display package
   validation, actual row categories/counts and workbook granularity.
4. For receipts, verify canonical D5, receipt shape, linked workbook and complete
   outcome. Require the CLI root marker and existing contained catalog/project
   databases. Match project and result-set identities against database contents.
   Open the project detail window and select the exact result-set tree node;
   readiness requires populated UI and matching controller context.
5. Publish observed target only after the view is shown. Bind state to the
   instance and immutable context hash. Withdraw receipt association on changed
   selection/unload/close. Probe emits one schema-valid JSON document, with a
   reason for every non-running status; foreign evidence yields `unknown`.
6. Preserve pending edits and active worker operations on close, including
   editable dialogs receiving WM_CLOSE independently. Clean windows close.
7. Update ARCHITECTURE.md, PRODUCT.md (then PRD.md) and DESIGN.md in their existing subject areas.
   Review the final diff and run focused tests, Black and Flake8.

## Owned paths

Only phase-0 section 6 paths, this plan, and vendored SAS fixture files may
change. No dependency/lockfile changes, migrations, owner data, network,
installation, commits or branch/history changes. Test resources are disposable.

## Verification and baseline

Before the first edit, the required combined command targeting
`tests/test_sas_descriptor.py` and `tests/test_sas_launch.py` exited 1 with
`file or directory not found: tests/test_sas_launch.py` (new file in this lane).
The existing focused baseline passed: **40 passed in 27.71s**, covering
`tests/test_sas_descriptor.py`, `tests/test_cli_sas.py`,
`tests/gui/test_import_package_dialog.py`, and `tests/gui/test_project_runtime.py`.
All ran with the specified environment's `Scripts/python.exe` from this worktree.
That executable reports Python 3.11.3 despite the environment directory name.

New offline checks will cover descriptor argv, schema validation including
date-time and readiness conditionals, workbook rendering/hash/row granularity,
real CLI receipt import in temporary non-default storage, exact non-first result
selection, unchanged store/databases on Open, bad/missing target and locator
evidence, foreign instance status, close refusal with pending edits, and two
independent jobs on the same checkout. Tests use offscreen Qt and temporary
directories, never the owner's native GUI or data. Coordinator checks actual
SAS supervision, startup timing and desktop WM_CLOSE after review.

Receipt identity describes the verified import observation and current selected
native set; it is not a claim that mutable numerical results remain byte-identical
to the imported workbook.

## Implemented decisions and qualification limits

- The launch observer guards Qt close events for all open dialogs conservatively,
  rather than changing individual dialog modules. Explicit Save/Cancel remains
  available; a native close waits even for a clean dialog. This also covers
  dialogs outside this lane's edit ownership. Offline tests inject equivalent
  close requests; real WM_CLOSE remains a coordinator check.
- Shared preview packages import existing dialog modules, but opening the preview
  performs no catalog lookup and creates no database. Runtime path binding occurs
  before those imports; existing-only guards cover indirect worker sessions.
- The existing data tree's complete byte snapshot serves as the checkout sentinel
  in the two-process test. A new sentinel file in checkout `data/` would be outside
  this lane's owned paths. All generated workbooks and imported databases are
  disposable temporary test resources.
- The repository has no `jsonschema` dependency. A fail-closed local validator
  implements the pinned schemas' keywords, including conditionals and calendar
  date-time, and the descriptor/probe tests validate against the vendored bytes.
- Offscreen captures cannot qualify native screen geometry or Windows supervisor
  timing. Tests register the installed Segoe UI font for readable captures because
  this host's offscreen backend does not discover system fonts automatically.
- Black's default cache access hangs in this environment. `--no-cache` runs the
  same formatting/AST checks successfully. No formatter settings are weakened.

The native project detail window retains its ordinary editing actions after
Open. Receipt association is checked against the current saved identities and
visible selection; changed/missing identities withdraw readiness. Preview is
read-only, and opening either surface does not repeat an import.
