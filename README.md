# Results Processing System (RPS)

A modern desktop application for processing and visualizing structural engineering results from ETABS/SAP2000 Excel exports. Built with PyQt6, featuring a dark web-style theme, database storage, and high-performance visualization.

## Quick Start

```bash
# Install dependencies exactly as locked
pipenv sync --dev

# Once: add RPS_DATA_DIR=<absolute data folder outside the checkout> to .env

# Run the application (databases are auto-created on first run)
pipenv run python src/main.py
```

### Repo hygiene

- Detect stray top-level folders (e.g., accidental extracted paths): `pipenv run python scripts/check_repo_hygiene.py`
- Layering audit report (package-level import edges): `pipenv run python scripts/layering_audit.py`
- After model changes, sync the dev migration template: `pipenv run alembic upgrade head && pipenv run alembic check`

## Features

✅ **Complete Data Pipeline** – Import, process, and store envelopes, element, and foundation results
✅ **Folder-Based Import** – Batch process Excel files with prescan, conflict resolution, and consolidated stats
✅ **Structured Logging & Diagnostics** – JSON logs under `%LOCALAPPDATA%\RPS\logs` plus an in-app Diagnostics dialog for quick tailing
✅ **Interactive Visualization** – PyQtGraph building profile plots with comparison sets, scatter plots, and max/min views
✅ **Modern UI** – GMP-inspired design system with dark theme and responsive layout
✅ **Configuration-Driven Extensibility** – Result types, transformers, and import tasks are declared in config/processing modules
✅ **Versioned Result Packages** – Full-project workbook and JSON exports share a checked v0 document, with legacy workbook imports retained

Working with results:
- **Import outcome** – a folder import ends as completed, completed with errors, or nothing imported, and lists skipped workbooks (with the reason), sheets no importer reads, and every error. Its sheets are read by column header; text in a number column stops that workbook's import with the file, sheet, column and row. The time-history import lists files whose scan failed and stories it dropped.
- **Result-set Summary** – the governing (largest-magnitude) value of every stored result type, with its location and load case.
- **Keyboard navigation** – arrow keys and Enter load views in the results tree; Ctrl+F filters the tree, and the project grid (which also sorts by newest or name).
- **Copy and save** – right-click a plot to copy it or save it as PNG; right-click a table (or Ctrl+C) to copy it as tab-separated text that pastes into Excel.
- **PDF reports** – global, element (including wall shear and brace axial hinges) and joint sections (including joint reactions and story-scoped joint results).

## Logs & Diagnostics

- All runtime logs are written to `%LOCALAPPDATA%\RPS\logs\rps.log` (JSON lines). Customize the location by calling `setup_logging(log_file=...)` before launching the UI.
- Open the log viewer (refresh the tail, copy path, open folder) from the Doc page: Troubleshooting > Diagnostics & Logs.
- Importers emit `import.start`, `import.phase`, and `import.complete` events, making it easy to correlate folder imports with the UI progress log.

## Documentation

- **[PRODUCT.md](PRODUCT.md)** - What RPS is, who it serves, requirements, known limitations and roadmap
- **[ARCHITECTURE.md](ARCHITECTURE.md)** - Technical architecture, data model, code map and design patterns
- **[DESIGN.md](DESIGN.md)** - Visual and interaction design
- **[AGENTS.md](AGENTS.md)** - Commands and conventions for developers and coding agents (`CLAUDE.md` imports it)
- **[docs/README.md](docs/README.md)** - Index of the other docs (deployment, testing guide, plans)
- **[Result package v0](docs/RESULT_PACKAGE.md)** - Producer contract, storage units, digest rules and the Typical DES fixture pair

## Technology Stack

- **UI Framework**: PyQt6
- **Visualization**: PyQtGraph (high-performance plotting)
- **Database**: SQLite with SQLAlchemy ORM + Alembic migrations
- **Data Processing**: Pandas, NumPy
- **Package Management**: Pipenv

## Project Status

**Production-ready** with core visualization features fully implemented:
- ✅ Project management with card-based UI
- ✅ Folder batch import (a folder may hold a single workbook)
- ✅ Story drifts, accelerations, and forces visualization
- ✅ Building profile plots with interactive selection
- ✅ Configuration-driven architecture for easy extension
- ✅ Hybrid normalized + cache data model for performance

**Next Steps**: see the roadmap in [PRODUCT.md](PRODUCT.md).

## Testing

```bash
pipenv run pytest
```

New tests cover the import task registry, folder import aggregators, project runtime/controller wiring, and logging utilities. Additions should keep parity by extending the relevant suites under `tests/`.

## Developer checklist

- `pipenv run black src tests`
- `pipenv run flake8`
- `pipenv run pytest`
- `pipenv run python scripts/check_repo_hygiene.py`

## Privacy & Local-First Philosophy

RPS is designed to protect user privacy and ensure absolute data ownership, which is highly aligned with the Next Generation Internet (NGI) core principles:
- **100% Offline & Local-First**: No data is ever transmitted to external servers. All processing and calculations run locally on your machine.
- **Zero Telemetry**: We do not collect or track usage analytics, crash reports, or user behavior.
- **Complete Data Ownership**: Your projects are stored entirely in open standard SQLite databases (`.db` files) in your data folder (`Documents\RPS` by default, or `RPS_DATA_DIR`). You have absolute control and can inspect, modify, or export your raw databases at any time.

## Platform Support

- **Primary**: Windows 10/11
- **Development**: Windows, WSL2, Linux (see `docs/TESTING_GUIDE.md` for Linux library dependencies)
- **Deployment**: Standalone `.exe` via PyInstaller (AppImage / Flatpak integration planned for Linux)

## License

This project is open-source and licensed under the **GNU General Public License v3 (GPLv3)**. See the [LICENSE](LICENSE) file for the full license terms.
