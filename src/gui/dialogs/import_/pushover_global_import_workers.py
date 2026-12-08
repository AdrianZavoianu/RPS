"""Worker threads for pushover global results import."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Callable, List

from PyQt6.QtCore import QThread, pyqtSignal

logger = logging.getLogger(__name__)


class PushoverImportWorker(QThread):
    """Worker thread for importing pushover data (global + elements).

    Thread Safety: Creates its own session using the provided session_factory to ensure
    thread-safe database access. Never shares a session with the main UI thread.
    """

    progress = pyqtSignal(str, int, int)  # message, current, total
    finished = pyqtSignal(dict)  # stats
    error = pyqtSignal(str)  # error message

    def __init__(
        self,
        project_id: int,
        session_factory: Callable[[], object],
        folder_path: Path,
        result_set_name: str,
        global_files: List[Path],
        wall_files: List[Path],
        column_files: List[Path],
        beam_files: List[Path],
        brace_files: List[Path],
        selected_load_cases_x: List[str],
        selected_load_cases_y: List[str],
        reaction_files: List[Path] = None,
        soil_pressure_files: List[Path] = None,
    ):
        super().__init__()
        self.project_id = project_id
        self.session_factory = session_factory
        self.folder_path = folder_path
        self.result_set_name = result_set_name
        self.global_files = global_files
        self.wall_files = wall_files
        self.column_files = column_files
        self.beam_files = beam_files
        self.brace_files = brace_files
        self.reaction_files = reaction_files or []
        self.soil_pressure_files = soil_pressure_files or []
        self.selected_load_cases_x = selected_load_cases_x
        self.selected_load_cases_y = selected_load_cases_y

    def run(self):
        """Run import in background thread with thread-safe session."""
        from processing.pushover.pushover_global_importer import (
            PushoverGlobalImporter,
            ensure_pushover_result_set,
        )
        from processing.pushover.pushover_wall_importer import PushoverWallImporter
        from processing.pushover.pushover_column_importer import PushoverColumnImporter
        from processing.pushover.pushover_column_shear_importer import (
            PushoverColumnShearImporter,
        )
        from processing.pushover.pushover_beam_importer import PushoverBeamImporter
        from processing.pushover.pushover_brace_importer import PushoverBraceImporter

        try:
            session = self.session_factory()
            try:
                combined_stats = {}

                # Import global results if present
                if self.global_files:
                    self.progress.emit("Importing global results...", 10, 100)

                    global_importer = PushoverGlobalImporter(
                        project_id=self.project_id,
                        session=session,
                        folder_path=self.folder_path,
                        result_set_name=self.result_set_name,
                        valid_files=self.global_files,
                        selected_load_cases_x=self.selected_load_cases_x,
                        selected_load_cases_y=self.selected_load_cases_y,
                        progress_callback=lambda msg, curr, total: self._on_progress(
                            f"Global: {msg}",
                            curr // 2,
                            100,
                        ),
                    )

                    self._run_importer(combined_stats, "Global results", None, global_importer)

                # Get the result set ID (created by global import or need to create)
                result_set = ensure_pushover_result_set(
                    session,
                    self.project_id,
                    self.result_set_name,
                )

                # Import wall results if present
                if self.wall_files:
                    self.progress.emit("Importing wall results...", 50, 100)

                    for wall_file in self.wall_files:
                        wall_importer = PushoverWallImporter(
                            project_id=self.project_id,
                            session=session,
                            result_set_id=result_set.id,
                            file_path=wall_file,
                            selected_load_cases_x=self.selected_load_cases_x,
                            selected_load_cases_y=self.selected_load_cases_y,
                            progress_callback=lambda msg, curr, total: self._on_progress(
                                f"Walls: {msg}",
                                50 + curr // 6,
                                100,
                            ),
                        )

                        self._run_importer(combined_stats, "Walls", wall_file, wall_importer)

                # Import column results if present
                if self.column_files:
                    self.progress.emit("Importing column rotations...", 70, 100)

                    for column_file in self.column_files:
                        column_importer = PushoverColumnImporter(
                            project_id=self.project_id,
                            session=session,
                            result_set_id=result_set.id,
                            file_path=column_file,
                            selected_load_cases_x=self.selected_load_cases_x,
                            selected_load_cases_y=self.selected_load_cases_y,
                            progress_callback=lambda msg, curr, total: self._on_progress(
                                f"Column Rotations: {msg}",
                                70 + curr // 8,
                                100,
                            ),
                        )

                        self._run_importer(
                            combined_stats, "Column rotations", column_file, column_importer
                        )

                    # Also import column shears from the same files
                    self.progress.emit("Importing column shears...", 75, 100)

                    for column_file in self.column_files:
                        column_shear_importer = PushoverColumnShearImporter(
                            project_id=self.project_id,
                            session=session,
                            result_set_id=result_set.id,
                            file_path=column_file,
                            selected_load_cases_x=self.selected_load_cases_x,
                            selected_load_cases_y=self.selected_load_cases_y,
                            progress_callback=lambda msg, curr, total: self._on_progress(
                                f"Column Shears: {msg}",
                                75 + curr // 8,
                                100,
                            ),
                        )

                        self._run_importer(
                            combined_stats, "Column shears", column_file, column_shear_importer
                        )

                # Import beam results if present
                if self.beam_files:
                    self.progress.emit("Importing beam results...", 80, 100)

                    for beam_file in self.beam_files:
                        beam_importer = PushoverBeamImporter(
                            project_id=self.project_id,
                            session=session,
                            result_set_id=result_set.id,
                            file_path=beam_file,
                            selected_load_cases_x=self.selected_load_cases_x,
                            selected_load_cases_y=self.selected_load_cases_y,
                            progress_callback=lambda msg, curr, total: self._on_progress(
                                f"Beams: {msg}",
                                80 + curr // 8,
                                100,
                            ),
                        )

                        self._run_importer(combined_stats, "Beams", beam_file, beam_importer)

                # Import brace results if present
                if self.brace_files:
                    self.progress.emit("Importing brace axial forces...", 82, 100)

                    for brace_file in self.brace_files:
                        brace_importer = PushoverBraceImporter(
                            project_id=self.project_id,
                            session=session,
                            result_set_id=result_set.id,
                            file_path=brace_file,
                            selected_load_cases_x=self.selected_load_cases_x,
                            selected_load_cases_y=self.selected_load_cases_y,
                            progress_callback=lambda msg, curr, total: self._on_progress(
                                f"Braces: {msg}",
                                82 + curr // 20,
                                100,
                            ),
                        )

                        self._run_importer(combined_stats, "Braces", brace_file, brace_importer)

                # Import joint displacements if present (from global results files)
                if self.global_files:
                    from processing.pushover.pushover_joint_importer import PushoverJointImporter

                    self.progress.emit("Importing joint displacements...", 88, 100)

                    for joint_file in self.global_files:
                        joint_importer = PushoverJointImporter(
                            project_id=self.project_id,
                            session=session,
                            result_set_id=result_set.id,
                            file_path=joint_file,
                            selected_load_cases_x=self.selected_load_cases_x,
                            selected_load_cases_y=self.selected_load_cases_y,
                            progress_callback=lambda msg, curr, total: self._on_progress(
                                f"Joints: {msg}",
                                88 + curr // 25,
                                100,
                            ),
                        )

                        self._run_importer(
                            combined_stats, "Joint displacements", joint_file, joint_importer
                        )

                # Import soil pressures if present
                if self.soil_pressure_files:
                    from processing.pushover.pushover_soil_pressure_importer import (
                        PushoverSoilPressureImporter,
                    )

                    self.progress.emit("Importing soil pressures...", 92, 100)

                    for soil_file in self.soil_pressure_files:
                        soil_importer = PushoverSoilPressureImporter(
                            project_id=self.project_id,
                            session=session,
                            result_set_id=result_set.id,
                            file_path=soil_file,
                            selected_load_cases_x=self.selected_load_cases_x,
                            selected_load_cases_y=self.selected_load_cases_y,
                            progress_callback=lambda msg, curr, total: self._on_progress(
                                f"Soil Pressures: {msg}",
                                92 + curr // 25,
                                100,
                            ),
                        )

                        self._run_importer(
                            combined_stats, "Soil pressures", soil_file, soil_importer
                        )

                # Import vertical displacements if present (from global results files)
                if self.global_files:
                    from processing.pushover.pushover_vert_displacement_importer import (
                        PushoverVertDisplacementImporter,
                    )

                    self.progress.emit("Importing vertical displacements...", 96, 100)

                    for vert_file in self.global_files:
                        vert_importer = PushoverVertDisplacementImporter(
                            project_id=self.project_id,
                            session=session,
                            result_set_id=result_set.id,
                            file_path=vert_file,
                            selected_load_cases_x=self.selected_load_cases_x,
                            selected_load_cases_y=self.selected_load_cases_y,
                            progress_callback=lambda msg, curr, total: self._on_progress(
                                f"Vert Displ: {msg}",
                                96 + curr // 25,
                                100,
                            ),
                        )

                        self._run_importer(
                            combined_stats, "Vertical displacements", vert_file, vert_importer
                        )

                # Import joint reactions (FZ Max/Min) from any file containing a
                # 'Joint Reactions' sheet (e.g. a dedicated "Piles Reactions.xlsx").
                if self.reaction_files:
                    from processing.pushover.pushover_joint_reactions_importer import (
                        PushoverJointReactionsImporter,
                    )

                    self.progress.emit("Importing joint reactions...", 98, 100)

                    for reaction_file in self.reaction_files:
                        reaction_importer = PushoverJointReactionsImporter(
                            project_id=self.project_id,
                            session=session,
                            result_set_id=result_set.id,
                            file_path=reaction_file,
                            selected_load_cases_x=self.selected_load_cases_x,
                            selected_load_cases_y=self.selected_load_cases_y,
                            progress_callback=lambda msg, curr, total: self._on_progress(
                                f"Joint Reactions: {msg}",
                                98 + curr // 50,
                                100,
                            ),
                        )

                        self._run_importer(
                            combined_stats, "Joint reactions", reaction_file, reaction_importer
                        )

                session.commit()
            finally:
                session.close()

            self.finished.emit(combined_stats)

        except Exception as e:
            self.error.emit(str(e))
            logger.exception("Import failed")

    def _run_importer(self, combined_stats: dict, label: str, source, importer) -> None:
        """Run one importer; a failure is recorded in `errors` and the others still run.

        Each importer commits or rolls back on its own, so a failed one leaves nothing behind
        and the families imported before it stay.
        """
        try:
            stats = importer.import_all()
        except Exception as exc:
            where = f" ({Path(source).name})" if source is not None else ""
            logger.exception("Pushover import of %s%s failed", label, where)
            combined_stats.setdefault("errors", []).append(f"{label}{where}: {exc}")
            return
        self._merge_stats(combined_stats, stats)

    def _merge_stats(self, combined_stats: dict, new_stats: dict):
        """Merge stats dictionaries."""
        for key, value in new_stats.items():
            if key in combined_stats:
                if isinstance(value, int):
                    combined_stats[key] += value
                elif isinstance(value, list):
                    combined_stats[key].extend(value)
            else:
                combined_stats[key] = value

    def _on_progress(self, message: str, current: int, total: int):
        """Relay progress updates."""
        self.progress.emit(message, current, total)


class PushoverScanWorker(QThread):
    """Worker thread for scanning pushover files."""

    progress = pyqtSignal(str, int, int)  # message, current, total
    finished = pyqtSignal(object)  # scan results
    error = pyqtSignal(str)  # error message

    def __init__(self, folder_path: Path):
        super().__init__()
        self.folder_path = folder_path

    def run(self):
        """Scan folder for pushover global and element results files."""
        from processing.pushover.pushover_global_parser import PushoverGlobalParser
        from processing.pushover.pushover_wall_parser import PushoverWallParser
        from processing.pushover.pushover_column_parser import PushoverColumnParser
        from processing.pushover.pushover_beam_parser import PushoverBeamParser
        from processing.pushover.pushover_brace_parser import PushoverBraceParser
        from processing.pushover.pushover_joint_reactions_parser import (
            PushoverJointReactionsParser,
        )
        from processing.pushover.pushover_soil_pressure_parser import (
            PushoverSoilPressureParser,
        )

        try:
            self.progress.emit("Scanning folder...", 0, 100)

            # Find Excel files
            excel_files = list(self.folder_path.glob("*.xlsx")) + list(
                self.folder_path.glob("*.xls")
            )

            if not excel_files:
                self.error.emit("No Excel files found in folder")
                return

            global_files = []
            wall_files = []
            column_files = []
            beam_files = []
            brace_files = []
            reaction_files = []
            soil_pressure_files = []
            all_load_cases_x = set()
            all_load_cases_y = set()
            all_piers = set()
            all_columns = set()
            all_beams = set()
            all_braces = set()

            total = len(excel_files)
            for idx, file_path in enumerate(excel_files):
                self.progress.emit(f"Scanning {file_path.name}...", idx + 1, total)

                # Try parsing as global results
                try:
                    parser = PushoverGlobalParser(file_path)
                    directions = parser.get_available_directions()

                    if directions:
                        global_files.append(file_path)

                        # Extract load cases for each direction
                        if "X" in directions:
                            cases_x = parser.get_output_cases("X")
                            all_load_cases_x.update(cases_x)

                        if "Y" in directions:
                            cases_y = parser.get_output_cases("Y")
                            all_load_cases_y.update(cases_y)

                except Exception:
                    logger.debug("Not a global results file: %s", file_path.name)

                # Try parsing as wall results
                try:
                    wall_parser = PushoverWallParser(file_path)
                    directions = wall_parser.get_available_directions()

                    if directions:
                        wall_files.append(file_path)

                        # Extract load cases for each direction
                        if "X" in directions:
                            cases_x = wall_parser.get_output_cases("X")
                            all_load_cases_x.update(cases_x)

                        if "Y" in directions:
                            cases_y = wall_parser.get_output_cases("Y")
                            all_load_cases_y.update(cases_y)

                        # Extract piers
                        piers = wall_parser.get_piers()
                        all_piers.update(piers)

                except Exception:
                    logger.debug("Not a wall results file: %s", file_path.name)

                # Try parsing as column results
                try:
                    column_parser = PushoverColumnParser(file_path)
                    directions = column_parser.get_available_directions()

                    if directions:
                        column_files.append(file_path)

                        # Extract load cases for each direction
                        if "X" in directions:
                            cases_x = column_parser.get_output_cases("X")
                            all_load_cases_x.update(cases_x)

                        if "Y" in directions:
                            cases_y = column_parser.get_output_cases("Y")
                            all_load_cases_y.update(cases_y)

                        # Extract columns
                        columns = column_parser.get_columns()
                        all_columns.update(columns)

                except Exception:
                    logger.debug("Not a column results file: %s", file_path.name)

                # Try parsing as beam results
                try:
                    beam_parser = PushoverBeamParser(file_path)
                    directions = beam_parser.get_available_directions()

                    if directions:
                        beam_files.append(file_path)

                        # Extract load cases for each direction
                        if "X" in directions:
                            cases_x = beam_parser.get_output_cases("X")
                            all_load_cases_x.update(cases_x)

                        if "Y" in directions:
                            cases_y = beam_parser.get_output_cases("Y")
                            all_load_cases_y.update(cases_y)

                        # Extract beams
                        beams = beam_parser.get_beams()
                        all_beams.update(beams)

                except Exception:
                    logger.debug("Not a beam results file: %s", file_path.name)

                # Try parsing as brace results
                try:
                    brace_parser = PushoverBraceParser(file_path)
                    directions = brace_parser.get_available_directions()

                    if directions:
                        brace_files.append(file_path)

                        # Extract load cases for each direction
                        if "X" in directions:
                            cases_x = brace_parser.get_output_cases("X")
                            all_load_cases_x.update(cases_x)

                        if "Y" in directions:
                            cases_y = brace_parser.get_output_cases("Y")
                            all_load_cases_y.update(cases_y)

                        # Extract braces
                        braces = brace_parser.get_braces()
                        all_braces.update(braces)

                except Exception:
                    logger.debug("Not a brace results file: %s", file_path.name)

                # Try parsing as joint reaction (FZ) results
                try:
                    reaction_parser = PushoverJointReactionsParser(file_path)
                    directions = reaction_parser.get_available_directions()

                    if directions:
                        reaction_files.append(file_path)

                        if "X" in directions:
                            all_load_cases_x.update(reaction_parser.get_output_cases("X"))

                        if "Y" in directions:
                            all_load_cases_y.update(reaction_parser.get_output_cases("Y"))

                except Exception:
                    logger.debug("Not a joint reactions file: %s", file_path.name)

                # Try parsing as soil pressure results (may be standalone file)
                try:
                    soil_pressure_parser = PushoverSoilPressureParser(file_path)
                    directions = soil_pressure_parser.get_available_directions()

                    if directions:
                        soil_pressure_files.append(file_path)

                        if "X" in directions:
                            cases_x = soil_pressure_parser.get_output_cases("X")
                            all_load_cases_x.update(cases_x)

                        if "Y" in directions:
                            cases_y = soil_pressure_parser.get_output_cases("Y")
                            all_load_cases_y.update(cases_y)

                except Exception:
                    logger.debug("Not a soil pressure file: %s", file_path.name)

            if (
                not global_files
                and not wall_files
                and not column_files
                and not beam_files
                and not brace_files
                and not reaction_files
                and not soil_pressure_files
            ):
                self.error.emit("No valid pushover results files found in folder")
                return

            # Return results
            results = {
                "global_files": global_files,
                "wall_files": wall_files,
                "column_files": column_files,
                "beam_files": beam_files,
                "brace_files": brace_files,
                "reaction_files": reaction_files,
                "soil_pressure_files": soil_pressure_files,
                "load_cases_x": sorted(all_load_cases_x),
                "load_cases_y": sorted(all_load_cases_y),
                "piers": sorted(all_piers),
                "columns": sorted(all_columns),
                "beams": sorted(all_beams),
                "braces": sorted(all_braces),
            }

            self.finished.emit(results)

        except Exception as e:
            self.error.emit(str(e))
