# RPS desktop icon assets

`manifest.json` is the runtime authority for semantic IDs, optical masters,
revisions and provenance. The PyQt6 adapter is `gui.icons.qt_adapter.get_icon`.
See `DESIGN.md` for engineering meanings, visual grammar and placement rules.

The family has 58 IDs: 55 original native glyphs with 16/24 optical masters,
and the retained Plot/Table/Delete SVGs. Every SVG uses a 24-unit viewBox,
`currentColor`/`none` paint and a 1.5-2.0-unit stroke policy. Filled anchors and
outlined geometry share the same tinting contract. Unknown quantities must not
inherit a generic chart icon. `result_bindings.py` maps the 47 configured keys;
`tree_binding.py` covers the existing view/category dispatch contracts.

Use logical icon sizes, not pre-scaled bitmaps. QIcon rendering handles DPR,
normal/active/selected/disabled and checked states. Use `IconColors.on_accent()`
on filled action buttons. For native QSS marks, `qss_icon_url()` creates a private
process-local tinted SVG; Qt renders it at the display scale. Reapply surface
styles when changing their palette. Labels, disclosure and inclusion remain
separate controls. Icon-only buttons require accessible names and tooltips.

## Existing brand

- `RPS_icon.png`: existing square alpha mask used for the project header.
- `RPS.ico`: 16/24/32/48/64/128/256px Windows icon generated from that mask with
  the established header teal. Used by QApplication, windows and `RPS.spec`.
- `RPS_Logo.png`: existing report wordmark; other PNG brand studies are retained.

Rebuild the ICO with `pipenv run python scripts/build_app_icon.py`. This uses Qt
and the standard ICO container, without a Pillow build/runtime dependency.
The old nonexistent `app_icon.*` lookup and generated text placeholder are gone.

## Verification

From the checkout:

```powershell
pipenv run pytest tests/gui/test_semantic_icons.py tests/gui/test_icon_integration.py
pipenv run python src/main.py --verify-icons ../RPS_Data/input/icon-review/native
pipenv run python scripts/preview_icons.py --out ../RPS_Data/input/icon-review/native
pipenv run python ../RPS_Data/input/RPS_Desktop_Semantic_Icon_Handover/tools/lint_svg.py resources/icons
$env:RPS_HYGIENE_ALLOW = 'input'
pipenv run pytest
```

The hygiene override explicitly admits the user-supplied handover directory; it
is not a test exemption. The icon diagnostic opens no databases and renders all
58 IDs at 16/18/20/24 logical pixels, DPR 1/1.25/1.5/2, and eight Qt mode/state
combinations (7,424 renders), plus native mark fixtures and the multi-size brand.
It writes `verification.json`, `catalogue.png` and paginated state sheets.

Build the actual desktop package:

```powershell
pipenv run pyinstaller --noconfirm RPS.spec
.\dist\RPS\RPS.exe --verify-icons C:\Temp\rps-icon-evidence
```

Copy the entire `RPS` output directory to test without the checkout; the EXE
requires its `_internal` directory. The spec includes QtSvg and all resources.
`../RPS_Data/input/icon-review/verify_package.ps1` reproduces the isolated-copy diagnostic for
the review build and checks asset hashes. Moving the running app between physical
monitors and a human review with engineering project data remain manual checks.

## Review evidence and maintenance

The approved raster pilot, rejected alternatives, exact generation prompts,
family extension review, SVG reconstruction recipe, before/after source inventory,
widget fixtures, test logs and baseline snapshots live in `../RPS_Data/input/icon-review/`.
They are not packaged. The original audit is for commit `19b195fd` / version 2.23;
this checkout already had local 2.24 changes, including additional joint and hinge
quantities. Those have their own mappings and glyphs.

Optional text actions remain text-only; no icon is required on every button or
project-header link. Remaining Unicode in log messages, documentation diagrams,
engineering units and arithmetic is textual, not interactive icon rendering.
Native radio controls and plot/data geometry remain native. PNG wordmarks are
branding, not semantic quantity assets.

When changing artwork, update its manifest revision and provenance, validate the
SVG policy, and repeat native-size rendering. Keep code and manifest changes
coherent. For rollback in this dirty checkout, use the earliest saved per-file
baseline in `../RPS_Data/input/icon-review/baseline` or `integration-baseline` and review its
diff first; do not reset the repository or discard unrelated local changes.
