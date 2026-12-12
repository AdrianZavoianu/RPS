"""Scan a folder of pushover result workbooks, and import what the scan found.

The pushover import dialog's workers call these two functions; the importers stay separate
classes, one per result family, and this module decides their order.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Mapping, Optional, Sequence

import pandas as pd

from utils.excel_files import find_excel_files

from .pushover_beam_importer import PushoverBeamImporter
from .pushover_beam_parser import PushoverBeamParser
from .pushover_brace_importer import PushoverBraceImporter
from .pushover_brace_parser import PushoverBraceParser
from .pushover_column_importer import PushoverColumnImporter
from .pushover_column_parser import PushoverColumnParser
from .pushover_column_shear_importer import PushoverColumnShearImporter
from .pushover_global_importer import PushoverGlobalImporter, ensure_pushover_result_set
from .pushover_global_parser import PushoverGlobalParser
from .pushover_joint_importer import PushoverJointImporter
from .pushover_joint_reactions_importer import PushoverJointReactionsImporter
from .pushover_joint_reactions_parser import PushoverJointReactionsParser
from .pushover_soil_pressure_importer import PushoverSoilPressureImporter
from .pushover_soil_pressure_parser import PushoverSoilPressureParser
from .pushover_vert_displacement_importer import PushoverVertDisplacementImporter
from .pushover_wall_importer import PushoverWallImporter
from .pushover_wall_parser import PushoverWallParser

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[str, int, int], None]

# Stats keys that name where an importer wrote; read once and required to agree, never summed
_IDENTIFIER_KEYS = ("result_set_id",)


@dataclass(frozen=True)
class _ScanProbe:
    """Recognise one kind of pushover workbook by its parser's primary sheet."""

    files: str  # scan result key listing the workbooks of this kind
    parser: type
    kind: str  # names the kind in a scan error
    elements: Optional[str] = None  # scan result key for the element names, if any
    get_elements: Optional[str] = None  # parser method returning them


SCAN_PROBES = (
    _ScanProbe("global_files", PushoverGlobalParser, "global results"),
    _ScanProbe("wall_files", PushoverWallParser, "wall results", "piers", "get_piers"),
    _ScanProbe("column_files", PushoverColumnParser, "column results", "columns", "get_columns"),
    _ScanProbe("beam_files", PushoverBeamParser, "beam results", "beams", "get_beams"),
    _ScanProbe("brace_files", PushoverBraceParser, "brace results", "braces", "get_braces"),
    _ScanProbe("reaction_files", PushoverJointReactionsParser, "joint reactions"),
    _ScanProbe("soil_pressure_files", PushoverSoilPressureParser, "soil pressure"),
)


def scan_pushover_folder(folder_path: Path, progress: Optional[ProgressCallback] = None) -> Dict:
    """List the folder's pushover workbooks by kind, with their load cases and elements.

    Each workbook is opened once and every kind's parser reads it. A workbook is of a kind when
    the parser finds pushover directions on its primary sheet; no sheet, no 'Output Case'
    column or no X/Y case means it is not, and is not reported. Anything a parser raises while
    reading a workbook is reported in `scan_errors` ("<file>, sheet '<sheet>' (<kind>):
    <error>") and that workbook is not listed for that kind.

    Returns the workbook lists under the `SCAN_PROBES` keys, `load_cases_x`/`load_cases_y`, the
    element names (all sorted) and `scan_errors`. Raises ValueError when the folder holds no
    Excel file or no pushover workbook (naming the scan errors, if any).
    """
    report = progress or _no_progress
    report("Scanning folder...", 0, 100)

    excel_files = find_excel_files(folder_path)
    if not excel_files:
        raise ValueError("No Excel files found in folder")

    found: Dict[str, List[Path]] = {probe.files: [] for probe in SCAN_PROBES}
    cases = {"X": set(), "Y": set()}
    elements = {probe.elements: set() for probe in SCAN_PROBES if probe.elements}
    scan_errors: List[str] = []

    for idx, file_path in enumerate(excel_files, start=1):
        report(f"Scanning {file_path.name}...", idx, len(excel_files))
        try:
            workbook = pd.ExcelFile(file_path)
        except Exception:
            logger.warning("Skipping %s: not a readable workbook", file_path.name, exc_info=True)
            continue
        with workbook:
            for probe in SCAN_PROBES:
                try:
                    parser = probe.parser(file_path, excel_data=workbook)
                    directions = parser.get_available_directions()
                    if not directions:
                        continue  # not a workbook of this kind
                    file_cases = {
                        direction: parser.get_output_cases(direction)
                        for direction in ("X", "Y")
                        if direction in directions
                    }
                    names = getattr(parser, probe.get_elements)() if probe.elements else []
                except Exception as exc:
                    error = (
                        f"{file_path.name}, sheet '{probe.parser.PRIMARY_SHEET}' ({probe.kind}): "
                        f"{type(exc).__name__}: {exc}"
                    )
                    logger.warning("Pushover scan: %s", error, exc_info=True)
                    scan_errors.append(error)
                    continue
                found[probe.files].append(file_path)
                for direction, direction_cases in file_cases.items():
                    cases[direction].update(direction_cases)
                if probe.elements:
                    elements[probe.elements].update(names)

    if not any(found.values()):
        raise ValueError(
            "\n".join(["No valid pushover results files found in folder"] + scan_errors)
        )

    return {
        **found,
        "load_cases_x": sorted(cases["X"]),
        "load_cases_y": sorted(cases["Y"]),
        **{key: sorted(names) for key, names in elements.items()},
        "scan_errors": scan_errors,
    }


@dataclass(frozen=True)
class PushoverImportStep:
    """One importer run on each workbook of one kind, after the global results."""

    label: str  # names the step in the outcome's errors
    files: str  # scan result key listing its workbooks
    importer: type
    message: str  # progress message when the step starts
    prefix: str  # prefix of the importer's own progress messages
    start: int  # progress (of 100) when the step starts
    divisor: int  # the importer's progress (of 100) is divided by this and added to start


IMPORT_STEPS = (
    PushoverImportStep(
        "Walls", "wall_files", PushoverWallImporter, "Importing wall results...", "Walls", 50, 6
    ),
    PushoverImportStep(
        "Column rotations",
        "column_files",
        PushoverColumnImporter,
        "Importing column rotations...",
        "Column Rotations",
        70,
        8,
    ),
    PushoverImportStep(
        "Column shears",
        "column_files",
        PushoverColumnShearImporter,
        "Importing column shears...",
        "Column Shears",
        75,
        8,
    ),
    PushoverImportStep(
        "Beams", "beam_files", PushoverBeamImporter, "Importing beam results...", "Beams", 80, 8
    ),
    PushoverImportStep(
        "Braces",
        "brace_files",
        PushoverBraceImporter,
        "Importing brace axial forces...",
        "Braces",
        82,
        20,
    ),
    PushoverImportStep(
        "Joint displacements",
        "global_files",
        PushoverJointImporter,
        "Importing joint displacements...",
        "Joints",
        88,
        25,
    ),
    PushoverImportStep(
        "Soil pressures",
        "soil_pressure_files",
        PushoverSoilPressureImporter,
        "Importing soil pressures...",
        "Soil Pressures",
        92,
        25,
    ),
    PushoverImportStep(
        "Vertical displacements",
        "global_files",
        PushoverVertDisplacementImporter,
        "Importing vertical displacements...",
        "Vert Displ",
        96,
        25,
    ),
    # Any workbook with a 'Joint Reactions' sheet (e.g. a dedicated "Piles Reactions.xlsx")
    PushoverImportStep(
        "Joint reactions",
        "reaction_files",
        PushoverJointReactionsImporter,
        "Importing joint reactions...",
        "Joint Reactions",
        98,
        50,
    ),
)


def import_pushover_results(
    *,
    session_factory: Callable[[], object],
    project_id: int,
    folder_path: Path,
    result_set_name: str,
    files: Mapping[str, Sequence[Path]],
    selected_load_cases_x: Sequence[str],
    selected_load_cases_y: Sequence[str],
    progress: Optional[ProgressCallback] = None,
) -> Dict:
    """Import the scanned workbooks (`files`, keyed like the scan) into one pushover result set.

    The global results run first and create the result set if needed; then each step of
    `IMPORT_STEPS` runs on its workbooks. Each importer run is its own transaction: a failure is
    added to the returned stats' `errors` and leaves nothing behind, and the others still run.
    """
    report = progress or _no_progress
    stats: Dict = {}
    session = session_factory()
    try:
        if files["global_files"]:
            report("Importing global results...", 10, 100)
            importer = PushoverGlobalImporter(
                project_id=project_id,
                session=session,
                folder_path=folder_path,
                result_set_name=result_set_name,
                valid_files=files["global_files"],
                selected_load_cases_x=selected_load_cases_x,
                selected_load_cases_y=selected_load_cases_y,
                progress_callback=lambda message, current, total: report(
                    f"Global: {message}", current // 2, 100
                ),
            )
            _run_importer(stats, "Global results", None, importer)

        result_set = ensure_pushover_result_set(session, project_id, result_set_name)
        _merge_stats(stats, "Global results", None, {"result_set_id": result_set.id})

        for step in IMPORT_STEPS:
            if not files[step.files]:
                continue
            report(step.message, step.start, 100)
            for file_path in files[step.files]:
                importer = step.importer(
                    project_id=project_id,
                    session=session,
                    result_set_id=result_set.id,
                    file_path=file_path,
                    selected_load_cases_x=selected_load_cases_x,
                    selected_load_cases_y=selected_load_cases_y,
                    progress_callback=_step_progress(report, step),
                )
                _run_importer(stats, step.label, file_path, importer)

        session.commit()
    finally:
        session.close()
    return stats


def _step_progress(report: ProgressCallback, step: PushoverImportStep) -> ProgressCallback:
    return lambda message, current, total: report(
        f"{step.prefix}: {message}", step.start + current // step.divisor, 100
    )


def _run_importer(stats: Dict, label: str, source: Optional[Path], importer) -> None:
    """Run one importer; a failure is recorded in `errors` and the others still run.

    Each importer commits or rolls back on its own, so a failed one leaves nothing behind
    and the families imported before it stay.
    """
    try:
        importer_stats = importer.import_all()
    except Exception as exc:
        logger.exception("Pushover import of %s%s failed", label, _where(source))
        stats.setdefault("errors", []).append(f"{label}{_where(source)}: {exc}")
        return
    _merge_stats(stats, label, source, importer_stats)


def _merge_stats(stats: Dict, label: str, source: Optional[Path], importer_stats: Dict) -> None:
    """Sum the record counts, extend the lists, and take identifiers once.

    Every importer of one run writes into the same result set, so one naming another set is a
    defect, not something to sum or overwrite.
    """
    for key, value in importer_stats.items():
        if key in _IDENTIFIER_KEYS:
            current = stats.setdefault(key, value)
            if current != value:
                raise ValueError(
                    f"{label}{_where(source)} imported into result set {value!r}, not {current!r}"
                )
        elif isinstance(value, list):
            stats.setdefault(key, []).extend(value)
        elif isinstance(value, int) and not isinstance(value, bool):
            stats[key] = stats.get(key, 0) + value
        else:
            raise TypeError(f"{label}{_where(source)}: stat {key!r} is not a count: {value!r}")


def _where(source: Optional[Path]) -> str:
    return f" ({Path(source).name})" if source is not None else ""


def _no_progress(message: str, current: int, total: int) -> None:
    pass
