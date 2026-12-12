# ADR-0002 — The checkout holds what git holds

- **Status:** accepted (2026-12-13)
- **Context:**
  - ADR-0001 moved project data to the data root (`C:\SoftDev\RPS-projects` on the
    owner's machine). Everything else that was not code sat in one mixed sibling,
    `C:\SoftDev\RPS_Data`: private regression workbooks (`test_input/`), icon handovers
    and their review evidence (`input/`), the pre-rewrite git bundle and legacy data
    (`archive/`), refactor before/after captures and logs, and 530 MB of smoke and probe
    builds (`refactor-general/`).
  - The repository still tracked history: finished plans (`docs/REFACTOR_PLAN.md`,
    `docs/RESULT_PACKAGE_PLAN.md`, the l6-receipt lane plan `docs/STRUCTURE_GRAPH_PLAN.md`)
    and 16 dated fix and implementation notes in `docs/archive/`.
  - OPS (ADR-0052) and GEO split the same material into `<P>-projects`, `<P>-reference`,
    `<P>-evidence` and `<P>-work`.
- **Decided by the owner (2026-12-13):** adopt the OPS and GEO layout: historical records,
  reused inputs and machine scratch each get their own sibling folder outside the
  repository. History is not rewritten.

## Decision

- The checkout holds exactly what git holds. The siblings, what each holds, how it moves
  and how an old path resolves are in
  [ARCHITECTURE.md](../../ARCHITECTURE.md#code-data-and-machine-layout).
- `RPS_Data` is retired: its contents went to `RPS-reference`, `RPS-evidence` and
  `RPS-work` at the same relative paths, by same-volume rename. The tracked plans and
  notes were copied to `RPS-evidence/docs/` and removed from the tree. Every moved file
  was hashed before and checked by SHA-256 after (6,472 files, 1.27 GB); each sibling's
  `MOVED-2026-12-13.txt` lists them.
- `RPS_LOCAL_DATA` defaults to `C:\SoftDev\RPS-reference` (`tests/conftest.py`); the
  fingerprinted keys (`test_input/...`) are unchanged.
- A plan stays in `docs/` while ARCHITECTURE, DESIGN, PRODUCT or code cite it for a current
  contract (`PLAN-portable-data`, `PLAN-sas-launch`), and moves to `RPS-evidence/docs/`
  once finished and uncited. `PLAN-sas-descriptor` stays as the SAS descriptor contract
  OPS keeps in its own `docs/` too.
- Guard: `scripts/check_repo_hygiene.py` (a CI gate) fails on `docs/archive/` in the
  checkout, as it already does on an unexpected top-level folder or tracked project data.
- `build\` and `dist\` stay in the checkout as ignored build output: `build.bat`,
  `RPS.spec` and DEPLOYMENT use them, and they are rebuilt on every build.

## Consequences

- The tree is 19 tracked documents lighter; their blobs stay in git history.
- Finished plans keep their text unchanged, so their internal links and `RPS_Data` paths
  are historical; ARCHITECTURE maps each old path to its new place.

## Alternatives considered

- **Symlinks from the repository to the siblings.** Git would track or have to ignore the
  links, and the frozen build and CI would see different trees. Rejected.
- **Keep `RPS_Data` as one folder.** History would stay mixed with inputs that are read
  again and with disposable builds. Rejected, as in OPS.
- **Move `build\` and `dist\` to `RPS-work`.** Possible, but changes the build script,
  spec and deployment docs for no gain over an ignored folder. Not done.
