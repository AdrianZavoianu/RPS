# CLAUDE.md - Quick Development Guide

**RPS (Results Processing System)** - Structural engineering results processor (ETABS/SAP2000)
**Stack**: PyQt6 + PyQtGraph + SQLite + SQLAlchemy + Pandas
**Status**: Production-ready (v2.24 - August 2026)

---

## Documentation Structure
- **CLAUDE.md** (this file): Quick development tasks
- **ARCHITECTURE.md**: Technical architecture, data model, patterns
- **PRD.md**: Product requirements
- **DESIGN.md**: Visual design system

---

## Development Commands

```bash
# Setup (DBs are auto-created from the models on first run)
pipenv install --dev

# Migrations (dev only: keeps data/migration_schema.db in sync when models change)
pipenv run alembic upgrade head

# Run
pipenv run python src/main.py
pipenv run python dev_watch.py  # Hot-reload

# Test
pipenv run pytest tests/ -v

# Build
pipenv run pyinstaller src/main.py --onefile --windowed --name RPS
```

---

## Key Architecture Patterns

### Configuration-Driven Result Types
```python
# config/result_config.py - Add new result type in ~10 lines
RESULT_CONFIGS['NewType'] = ResultTypeConfig(
    name='NewType', unit='kN', direction='X',
    color_scheme='blue_orange', decimal_places=2
)

# processing/result_transformers.py
TRANSFORMERS['NewType'] = NewTypeTransformer()
```

### Repository Pattern
```python
# All repos extend BaseRepository[Model] - CRUD is automatic
class MyRepository(BaseRepository[MyModel]):
    model = MyModel
    def custom_query(self):
        return self.session.query(self.model).filter(...).all()
```

### Registry Pattern
```python
# Use PushoverRegistry for lazy loading importers/parsers
from processing import get_pushover_importer, get_pushover_parser
importer_cls = get_pushover_importer("beam")
parser_cls = get_pushover_parser("soil_pressure")
```

### Data Model (31 tables: 30 per-project + 1 catalog)
- **Catalog** (separate catalog DB): CatalogProject
- **Core**: Project, Story, LoadCase, ResultSet, ComparisonSet, ResultCategory, Element
- **Global Results**: StoryDrift, StoryAcceleration, StoryForce, StoryDisplacement
- **Element Results**: WallShear, QuadRotation, ColumnShear, ColumnAxial, BraceAxial, ColumnRotation, BeamRotation
- **Foundation**: SoilPressure, VerticalDisplacement
- **Story-scoped joints**: JointDrift, JointAcceleration, JointDisplacement
- **Pushover**: PushoverCase, PushoverCurvePoint
- **Cache**: GlobalResultsCache, ElementResultsCache, JointResultsCache, AbsoluteMaxMinDrift, TimeSeriesGlobalCache
- Joint reactions have no dedicated table - they live in JointResultsCache as `JointReactions_Max`/`JointReactions_Min`

---

## Key File Locations

### Configuration
- `config/result_config.py` - Result type definitions
- `config/visual_config.py` - Colors, styling

### Data Access
- `database/models/` - All ORM models (core, structure, element_results, cache, pushover, ...)
- `database/repositories/` - Domain repositories (project, story, element, cache, etc.)
- `database/repositories/base.py` - Generic CRUD operations (BaseRepository)
- `services/result_service/` - Data retrieval layer (service.py, providers.py, dataset_builder.py)

### Import System
- `processing/import_preparation.py` - Prescan service with parallel scanning
- `processing/folder_importer.py` - Main import with conflict resolution
- `processing/excel_parser.py` - Excel sheet parsing
- `processing/result_transformers.py` - Data transformation
- `processing/pushover/pushover_registry.py` - Centralized pushover importer/parser registry

### UI
- `gui/project_detail/` - Project detail window (window.py, view_loaders.py, event_handlers.py, content.py)
- `gui/project_detail/loaders/` - Per-family view loaders (foundation.py, rotations.py, comparisons.py)
- `gui/tree_browser/` - Results tree browser (browser.py, nltha_builders.py, comparison_builders.py)
- `gui/result_views/` - View widgets (standard_view.py, comparison_view.py, comparison_load_case_grid.py)
- `gui/components/point_inspector.py` - "Inspect" hover readout for scatter plots
- `gui/export/` - Export dialogs and workers
- `gui/reporting/` - PDF report generation (report_window.py, pdf_generator.py)
- `gui/styles.py` - Design system constants

### Utilities
- `utils/color_utils.py` - Gradient colors
- `gui/components/plot_builder.py` - Declarative plotting
- `utils/pushover_utils.py` - Shorthand mapping, direction detection

---

## Common Tasks

### Export System
- **Context-Aware**: Filters by NLTHA/Pushover tab automatically
- **Multi-Format**: Combined Excel or Per-File (Excel/CSV)
- **Multi-Result-Set**: Export multiple result sets with single timestamp
- Location: `gui/export/` (comprehensive_dialog.py, project_excel_dialog.py), `services/export/` package

### Import System
- **Folder Import**: Batch import with load case selection, conflict resolution
- **Foundation Support**: Shared foundation joint list from Fou sheet
- Location: `gui/dialogs/import_/folder_import_dialog.py`

### Pushover Analysis
**Import Workflow** (must follow order):
1. Import Pushover Curves first → Creates result set
2. Import Global Results → Select existing result set

**Key Points**:
- Direction from Output Case NAME (regex: `[_/]{direction}[+-]`)
- Joints imported automatically with global results
- Result types use `_Min` suffix: `SoilPressures_Min`, `VerticalDisplacements_Min`
- Joint reactions (foundation FZ envelopes): `JointReactions_Max` (compression) / `JointReactions_Min` (tension), joint list from FOU sheet

### Time-Series Analysis
1. Create result set via "Load NLTHA Data"
2. Click "Load Time Series" in NLTHA tab
3. Select existing result set, browse to Excel files
4. Animated view shows 4 building profiles + base acceleration

### Comparison System
- Compare multiple result sets (DES vs MCE vs SLE)
- Supports Global, Element, and Joint results
- Ratio columns show last/first (e.g., MCE/DES = 1.68)
- **Only types every selected result set has** are offered at creation and drawn in the
  tree - a type one side lacks is greyed out (with a tooltip naming the set) rather than
  stored, and existing sets are filtered at render time by `shared_result_types()`
- **Two view modes** (buttons top-right of the content area):
  - *Average* - table + one line per result set (load cases averaged)
  - *By load case* - scrollable grid, one panel per load case, shared x-range
- Location: `gui/dialogs/comparison/comparison_set_dialog.py`,
  `gui/tree_browser/comparison_builders.py`, `gui/result_views/comparison_load_case_grid.py`,
  `services/result_service/comparison_builder.py`

### Joint Results (story-scoped)
**Joint Drifts** (`Joint Drifts` sheet), **Joint Accelerations**
(`Joint Accelerations - Absolute` sheet) and **Joint Displacements**
(`Joint Displacements` sheet) are shown one story at a time:
- Tree: `Joints > Joint Drifts | Joint Accelerations | Joint Displacements > X/Y Direction > Plot | Table`
- A **Story** combo appears in the content header; the choice is shared by the plot and
  the table, and across all three result types
- Drifts cache as % (ratio x100), accelerations as **g** (mm/sec2 / 9810 - same conversion
  as global accelerations), displacements as **mm**; all keep the larger magnitude across
  the Max/Min step rows
- Three views read the `Joint Displacements` sheet, do not confuse them:
  *Joint Displacements* (per joint, Ux/Uy, story-scoped), *Vertical Displacements*
  (foundation joints from the `Fou` sheet, Uz only) and *Floors Displacements* (story level)
- Location: `gui/project_detail/loaders/foundation.py` (`STORY_JOINT_VIEWS`),
  `processing/excel_parser.py`, `processing/foundation_importer.py`, `processing/cache_builder.py`

### Inspecting Data Points
Scatter plots of individual values (all-rotations, joint scatter, comparison variants)
carry an **Inspect** toggle next to Crosshair. Hovering highlights the nearest point and
shows its value plus the host identification (element/joint label, unique name, story,
load case, hinge, result set - whichever the dataset carries).
- Location: `gui/components/point_inspector.py`
- To add it to a plot: build the widget's payloads with `build_row_payloads()` and call
  `inspector.begin_plot()` after `plot.clear()`, then `inspector.add_points(item, payloads)`

### Adding UI Components
Follow DESIGN.md:
- Colors: `COLORS['card']` (#161b22), `COLORS['accent']` (#4a7d89)
- Spacing: 4px increments
- Use `create_styled_button()`, `create_styled_label()` from `ui_helpers.py`

---

## Story Ordering

- **Global order**: `Story.sort_order` from Story Drifts sheet
- **Per-result order**: `<result>.story_sort_order` preserves Excel row order
- **Time-series**: Query `.desc()` on `story_sort_order` (ETABS exports top-to-bottom)

---

## Troubleshooting

- **"No such table"**: project DBs are created from the models via `create_all` on open; delete the broken DB under `data/projects/<slug>/` and re-import
- **Import fails**: Check sheet names (case-sensitive): "Story Drifts", "Pier Forces", etc.
- **Window title bar**: main and project windows draw their own caption in the header row, and every dialog gets a title row, on Windows (`gui/window_chrome.py`); under WSL/X11 they keep the native frame
- **Cache issues**: Delete `src/**/__pycache__` and restart
- **File in use errors**: Engine disposal handled automatically on window close

---

## Platform Notes

- **Target**: Windows 10/11
- **Development**: Windows recommended (full dark theme support)
- **Deployment**: Standalone .exe via PyInstaller

---

**Last Updated**: 2026-08-20
**Version**: 2.24
