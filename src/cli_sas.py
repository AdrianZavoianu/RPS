"""Headless SAS adapter. Run with src on PYTHONPATH in a dedicated process."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from dataclasses import asdict
import hashlib
from io import BytesIO
import json
from pathlib import Path
import sys
import tempfile
import tomllib
from typing import Iterator

ROOT = Path(__file__).resolve().parents[1]
WORKBOOK_MEDIA = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MARKER = ".rps-cli-import.json"


def capabilities() -> dict:
    """Declare workbook transport; v0 is embedded IMPORT_DATA, not bare JSON."""
    with (ROOT / "pyproject.toml").open("rb") as source:
        version = tomllib.load(source)["project"]["version"]
    accepts = [WORKBOOK_MEDIA, "rps.result-package.v0"]
    return {
        "schema_version": "cgk.capabilities.v1",
        "app": "rps",
        "version": version,
        "commands": [
            {"command": "capabilities", "accepts": [], "produces": []},
            {"command": "preview", "accepts": accepts, "produces": []},
            {
                "command": "import",
                "accepts": accepts,
                "produces": ["rps.import-receipt.v1"],
            },
        ],
    }


def _text(value: str) -> str:
    if not value.strip():
        raise argparse.ArgumentTypeError("must not be empty or whitespace")
    return value


def _directory(value: str) -> Path:
    return Path(_text(value)).resolve()


def _check_data_root(root: Path) -> None:
    if root == (ROOT / "data").resolve():
        raise ValueError("--data-root must not be the repository's default data directory")
    if root.exists():
        if not root.is_dir():
            raise ValueError("--data-root must be a directory")
        if any(root.iterdir()):
            expected = {"schema_version": "rps.cli-storage.v1", "data_root": str(root)}
            try:
                valid = json.loads((root / MARKER).read_text(encoding="utf-8")) == expected
            except (OSError, ValueError):
                valid = False
            if not valid:
                raise ValueError("Non-empty --data-root was not created by rps-cli import")


@contextmanager
def _storage(root: Path) -> Iterator[None]:
    """Bind only this CLI invocation; restore globals and close its engines."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from database import base, catalog_base

    _check_data_root(root)
    root.mkdir(parents=True, exist_ok=True)
    marker = root / MARKER
    if not marker.exists():
        marker.write_text(
            json.dumps({"schema_version": "rps.cli-storage.v1", "data_root": str(root)}),
            encoding="utf-8",
        )
    engine = create_engine(f"sqlite:///{root / 'catalog.db'}")
    previous = (base.PROJECTS_DIR, catalog_base._catalog_engine, catalog_base.CatalogSessionLocal)
    existing_engines = set(base._project_engines)
    # shortcut: rebinds RPS storage module state as tests/conftest.py does; replace with an explicit data-root API in database/base.py once the owner's database work lands
    base.PROJECTS_DIR = root / "projects"
    catalog_base._catalog_engine = engine
    catalog_base.CatalogSessionLocal = sessionmaker(bind=engine)
    try:
        yield
    finally:
        for path in set(base._project_engines) - existing_engines:
            base.dispose_project_engine(path)
        base.PROJECTS_DIR, catalog_base._catalog_engine, catalog_base.CatalogSessionLocal = previous
        engine.dispose()


def _receipt(store: Path, workbook: bytes, project: str, refusal: str | None) -> tuple[Path, dict]:
    """Read the service's receipt, including an identical staged refusal retry."""
    from services.exchange_receipt import SCHEMA_VERSION, d5_bytes, d5_digest

    artifact = hashlib.sha256(workbook).hexdigest()
    matches = []
    for path in (store / "staging" / "exchange").glob("*.json"):
        try:
            record = json.loads(path.read_bytes())
        except ValueError:
            continue
        if not isinstance(record, dict) or record.get("schema_version") != SCHEMA_VERSION:
            continue
        expected_ref = {
            "ref": {"kind": "artifact", "sha256": artifact, "media": WORKBOOK_MEDIA},
            "relation": "artifact",
        }
        if not record.get("refs") or record["refs"][0] != expected_ref:
            continue
        if record.get("refusal") != refusal:
            continue
        if refusal is None and (record.get("rps_project") or {}).get("name") != project:
            continue
        if path.stem != d5_digest(record) or path.read_bytes() != d5_bytes(record):
            raise ValueError(f"Invalid staged receipt: {path}")
        if record.get("outcome") not in {"complete", "partial", "refused"}:
            raise ValueError(f"Invalid receipt outcome: {path}")
        matches.append((path, record))
    if len(matches) != 1:
        raise RuntimeError(
            f"Expected exactly one matching staged import receipt, found {len(matches)}"
        )
    return matches[0]


def _import(args: argparse.Namespace) -> tuple[dict, int]:
    import pandas as pd

    from services.import_preview import preview_import
    from services.result_package import validate

    _check_data_root(args.data_root)
    workbook = args.source.read_bytes()
    # Inspect only the selection contract here; all validation and importing stay
    # in RPS services. Freeze the bytes so preflight and import see the same file.
    metadata = pd.read_excel(BytesIO(workbook), sheet_name="IMPORT_DATA")
    document = json.loads("".join(str(x) for x in metadata["import_metadata"] if pd.notna(x)))
    if not isinstance(document, dict):
        raise ValueError("IMPORT_DATA must contain a JSON object")
    result_sets = document.get("result_sets")
    if (
        not isinstance(result_sets, list)
        or len(result_sets) != 1
        or not isinstance(result_sets[0], dict)
        or result_sets[0].get("name") != args.result_set
    ):
        raise ValueError("Workbook must contain exactly one result set matching --result-set")
    refusals = validate(document)
    from services.exchange_receipt import configured_store

    store = configured_store(args.store)
    with tempfile.TemporaryDirectory(prefix="rps-cli-") as directory:
        snapshot = Path(directory) / "source.xlsx"
        snapshot.write_bytes(workbook)
        preview = preview_import(snapshot)
        if not preview.can_import and not refusals:
            raise ValueError("; ".join(preview.warnings))
        with _storage(args.data_root):
            from services.import_models import ImportProjectExcelOptions
            from services.import_service import ImportService

            try:
                context = ImportService().import_project_excel(
                    ImportProjectExcelOptions(
                        snapshot, new_project_name=args.project, store_dir=store
                    )
                )
            except ValueError as error:
                if not refusals or str(error) != refusals[0] or error.__cause__ is not None:
                    raise
                path, receipt = _receipt(store, workbook, args.project, refusals[0])
                return {"outcome": receipt["outcome"], "receipt": receipt, "path": str(path)}, 1
            path, receipt = _receipt(store, workbook, context.name, None)
            return {
                "project_name": context.name,
                "project_slug": context.slug,
                "data_root": str(args.data_root),
                "outcome": receipt["outcome"],
                "receipt": receipt,
                "path": str(path),
            }, {"complete": 0, "partial": 3, "refused": 1}[receipt["outcome"]]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="rps-cli", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("capabilities")
    preview = commands.add_parser("preview")
    preview.add_argument("source", type=Path, help="Excel workbook containing IMPORT_DATA")
    importer = commands.add_parser("import")
    importer.add_argument("source", type=Path, help="Excel workbook containing IMPORT_DATA")
    importer.add_argument("--data-root", type=_directory, required=True)
    importer.add_argument(
        "--project", type=_text, required=True, help="RPS project name (not slug)"
    )
    importer.add_argument(
        "--result-set", type=_text, required=True, help="Exact sole workbook set name"
    )
    importer.add_argument(
        "--store", type=_directory, required=True, help="Explicit CGK project store"
    )
    args = parser.parse_args(argv)
    try:
        if args.command == "capabilities":
            output, status = capabilities(), 0
        elif args.command == "preview":
            # Avoid ImportService's database imports for this read-only operation.
            from services.import_preview import preview_import

            preview_result = preview_import(args.source)
            output, status = asdict(preview_result), 0 if preview_result.can_import else 1
        else:
            output, status = _import(args)
        print(json.dumps(output, ensure_ascii=True, allow_nan=False))
        return status
    except Exception as error:
        # The services can commit before failing. Never describe such a failure
        # as a completed import or silently substitute a receipt from an old run.
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
