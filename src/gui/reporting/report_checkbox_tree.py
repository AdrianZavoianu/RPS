"""Checkbox tree widget for selecting report sections."""

from __future__ import annotations

import logging
from typing import Callable

from PyQt6.QtWidgets import QTreeWidget, QTreeWidgetItem
from PyQt6.QtCore import QSize, Qt, pyqtSignal, QTimer
from sqlalchemy.orm import Session

from config.result_config import format_result_type_with_unit
from gui.styles import COLORS
from gui.icons.qss import qss_icon_url
from gui.icons.tree_binding import apply_tree_icons
from services.data_access import DataAccessService
from .report_models import ReportSection
from .report_section_loader import REPORTABLE_JOINT_TYPES, STORY_JOINT_TYPES

logger = logging.getLogger(__name__)


class ReportCheckboxTree(QTreeWidget):
    """Tree widget with checkboxes for selecting report sections.

    Structure:
    ☑ Global Results
      ☑ Story Drifts
        ☑ X Direction
        ☑ Y Direction
      ☐ Story Forces
        ☐ X Direction
        ☐ Y Direction
      ...
    """

    selection_changed = pyqtSignal()

    # Mapping of cache result types to display names and units
    RESULT_TYPE_LABELS = {
        "Drifts": "Story Drifts",
        "Forces": "Story Forces",
        "Displacements": "Floor Displacements",
        "Accelerations": "Floor Accelerations",
    }

    # Units for each result type (matches config/result_config.py)
    RESULT_TYPE_UNITS = {
        "Drifts": "%",
        "Forces": "kN",
        "Displacements": "mm",
        "Accelerations": "g",
    }

    # Element result type labels; the types not listed here take theirs from the result config
    ELEMENT_TYPE_LABELS = {
        "BeamRotations": "Beam Plastic Rotations",
        "ColumnRotations": "Column Plastic Rotations",
        "WallShears": "Wall Shears",
        "QuadRotations": "Quad Rotations",
        "ColumnShears": "Column Shears",
        "ColumnAxials": "Column Axials",
        "BraceAxials": "Brace Axials",
    }

    # Element result type units
    ELEMENT_TYPE_UNITS = {
        "BeamRotations": "%",
        "ColumnRotations": "%",
        "WallShears": "kN",
        "QuadRotations": "%",
        "ColumnShears": "kN",
        "ColumnAxials": "kN",
        "BraceAxials": "kN",
    }

    # Joint result type labels; the types not listed here take theirs from the result config
    JOINT_TYPE_LABELS = {
        "SoilPressures_Min": "Soil Pressures (Min)",
        "VerticalDisplacements_Min": "Vertical Displacements (Min)",
    }

    # Joint result type units
    JOINT_TYPE_UNITS = {
        "SoilPressures_Min": "kN/m²",
        "VerticalDisplacements_Min": "mm",
    }

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setHeaderHidden(True)
        self.setIndentation(20)
        self.setIconSize(QSize(16, 16))
        self.setStyleSheet(f"""
            QTreeWidget {{
                background-color: {COLORS['background']};
                border: none;
                color: {COLORS['text']};
                outline: none;
            }}
            QTreeWidget::item {{
                padding: 6px 4px;
                border-radius: 4px;
            }}
            QTreeWidget::item:hover {{
                background-color: {COLORS['hover']};
            }}
            QTreeWidget::indicator {{
                width: 16px;
                height: 16px;
            }}
            QTreeWidget::indicator:unchecked {{
                border: 1px solid {COLORS['border']};
                border-radius: 3px;
                background-color: transparent;
            }}
            QTreeWidget::indicator:checked {{
                border: 1px solid {COLORS['accent']};
                border-radius: 3px;
                background-color: {COLORS['accent']};
                image: url("{qss_icon_url('state.checkmark', '#ffffff')}");
            }}
            QTreeWidget::indicator:indeterminate {{
                border: 1px solid {COLORS['accent']};
                border-radius: 3px;
                background-color: {COLORS['hover']};
                image: url("{qss_icon_url('state.mixed-mark', COLORS['text'])}");
            }}
        """)

        self.itemChanged.connect(self._on_item_changed)
        self._updating = False  # Prevent recursive updates

        # Debounce timer for selection_changed signal
        self._signal_timer = QTimer(self)
        self._signal_timer.setSingleShot(True)
        self._signal_timer.setInterval(100)  # 100ms debounce
        self._signal_timer.timeout.connect(self.selection_changed)

    def populate_from_result_set(
        self, result_set_id: int, session_factory: Callable[[], Session]
    ) -> None:
        """Populate tree with available result types for the given result set.

        Args:
            result_set_id: Result set ID to populate from
            session_factory: Callable that returns a new Session (used by DataAccessService)
        """
        self._updating = True
        self.clear()

        # Use DataAccessService for all queries
        data_service = DataAccessService(session_factory)

        # Query available result types from cache
        available_types = self._get_available_types(result_set_id, data_service)
        available_element_types = self._get_available_element_types(result_set_id, data_service)
        available_joint_types = self._get_available_joint_types(result_set_id, data_service)
        curve_directions = self._get_available_curve_directions(result_set_id, data_service)

        if not (
            available_types or available_element_types or available_joint_types or curve_directions
        ):
            # Show empty state
            empty_item = QTreeWidgetItem(self, ["No results available"])
            empty_item.setFlags(Qt.ItemFlag.NoItemFlags)
            self._updating = False
            return

        # Pushover curves first: the main pushover output
        if curve_directions:
            curves_parent = QTreeWidgetItem(self, ["Pushover Curves"])
            curves_parent.setFlags(
                Qt.ItemFlag.ItemIsEnabled
                | Qt.ItemFlag.ItemIsUserCheckable
                | Qt.ItemFlag.ItemIsAutoTristate
            )
            curves_parent.setCheckState(0, Qt.CheckState.Unchecked)
            # "type" picks the app's capacity-curve icon (gui.icons.tree_binding)
            curves_parent.setData(
                0,
                Qt.ItemDataRole.UserRole,
                {"category": "Curves", "type": "pushover_curves_category"},
            )
            for direction in curve_directions:
                dir_item = QTreeWidgetItem(curves_parent, [f"{direction} Direction"])
                dir_item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
                dir_item.setCheckState(0, Qt.CheckState.Unchecked)
                dir_item.setData(
                    0,
                    Qt.ItemDataRole.UserRole,
                    {
                        "category": "Curves",
                        "type": "pushover_direction",
                        "result_type": "PushoverCurves",
                        "direction": direction,
                    },
                )
            curves_parent.setExpanded(True)

        # Create Global Results parent (if we have global results)
        if available_types:
            global_parent = QTreeWidgetItem(self, ["Global Results"])
            global_parent.setFlags(
                Qt.ItemFlag.ItemIsEnabled
                | Qt.ItemFlag.ItemIsUserCheckable
                | Qt.ItemFlag.ItemIsAutoTristate
            )
            global_parent.setCheckState(0, Qt.CheckState.Unchecked)
            global_parent.setData(0, Qt.ItemDataRole.UserRole, {"category": "Global"})

            # Add result types
            for base_type, directions in available_types.items():
                display_name = self.RESULT_TYPE_LABELS.get(base_type, base_type)

                type_item = QTreeWidgetItem(global_parent, [display_name])
                type_item.setFlags(
                    Qt.ItemFlag.ItemIsEnabled
                    | Qt.ItemFlag.ItemIsUserCheckable
                    | Qt.ItemFlag.ItemIsAutoTristate
                )
                type_item.setCheckState(0, Qt.CheckState.Unchecked)
                type_item.setData(
                    0, Qt.ItemDataRole.UserRole, {"category": "Global", "result_type": base_type}
                )

                # Add direction children
                for direction in sorted(directions):
                    dir_item = QTreeWidgetItem(type_item, [f"{direction} Direction"])
                    dir_item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
                    dir_item.setCheckState(0, Qt.CheckState.Unchecked)
                    dir_item.setData(
                        0,
                        Qt.ItemDataRole.UserRole,
                        {"category": "Global", "result_type": base_type, "direction": direction},
                    )

            global_parent.setExpanded(True)

        # Create Element Results parent (if we have element results like BeamRotations)
        if available_element_types:
            element_parent = QTreeWidgetItem(self, ["Element Results"])
            element_parent.setFlags(
                Qt.ItemFlag.ItemIsEnabled
                | Qt.ItemFlag.ItemIsUserCheckable
                | Qt.ItemFlag.ItemIsAutoTristate
            )
            element_parent.setCheckState(0, Qt.CheckState.Unchecked)
            element_parent.setData(0, Qt.ItemDataRole.UserRole, {"category": "Element"})

            # Add element result types (e.g., BeamRotations)
            for elem_type in available_element_types:
                display_name = self.ELEMENT_TYPE_LABELS.get(elem_type) or self._element_title(
                    elem_type
                )

                type_item = QTreeWidgetItem(element_parent, [display_name])
                type_item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
                type_item.setCheckState(0, Qt.CheckState.Unchecked)
                type_item.setData(
                    0,
                    Qt.ItemDataRole.UserRole,
                    {
                        "category": "Element",
                        "result_type": elem_type,
                        "direction": "",  # No direction for beam rotations
                    },
                )

            element_parent.setExpanded(True)

        # Create Joint Results parent (if we have joint results like SoilPressures)
        if available_joint_types:
            joint_parent = QTreeWidgetItem(self, ["Joint Results"])
            joint_parent.setFlags(
                Qt.ItemFlag.ItemIsEnabled
                | Qt.ItemFlag.ItemIsUserCheckable
                | Qt.ItemFlag.ItemIsAutoTristate
            )
            joint_parent.setCheckState(0, Qt.CheckState.Unchecked)
            joint_parent.setData(0, Qt.ItemDataRole.UserRole, {"category": "Joint"})

            # Story-scoped types sit under one parent per quantity, one child per direction
            story_parents: dict[str, QTreeWidgetItem] = {}
            for joint_type in available_joint_types:
                if joint_type in STORY_JOINT_TYPES:
                    base_type, direction = joint_type.rsplit("_", 1)
                    if base_type not in story_parents:
                        parent_item = QTreeWidgetItem(
                            joint_parent, [format_result_type_with_unit(base_type)]
                        )
                        parent_item.setFlags(
                            Qt.ItemFlag.ItemIsEnabled
                            | Qt.ItemFlag.ItemIsUserCheckable
                            | Qt.ItemFlag.ItemIsAutoTristate
                        )
                        parent_item.setCheckState(0, Qt.CheckState.Unchecked)
                        parent_item.setData(
                            0,
                            Qt.ItemDataRole.UserRole,
                            {"category": "Joint", "result_type": base_type},
                        )
                        story_parents[base_type] = parent_item
                    type_item = QTreeWidgetItem(
                        story_parents[base_type], [f"{direction} Direction"]
                    )
                else:
                    direction = ""  # One value per joint, no direction
                    label = self.JOINT_TYPE_LABELS.get(joint_type) or self._joint_title(
                        joint_type, ""
                    )
                    type_item = QTreeWidgetItem(joint_parent, [label])

                type_item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
                type_item.setCheckState(0, Qt.CheckState.Unchecked)
                type_item.setData(
                    0,
                    Qt.ItemDataRole.UserRole,
                    {"category": "Joint", "result_type": joint_type, "direction": direction},
                )

            joint_parent.setExpanded(True)

        apply_tree_icons(self)
        self._updating = False

    def _get_available_types(
        self, result_set_id: int, data_service: DataAccessService
    ) -> dict[str, set[str]]:
        """Query cache for available result types and directions via DataAccessService.

        The cache stores result_type as base type (e.g., "Drifts") and directions
        are embedded in the load case names of the results_matrix (a JSON column, read as a
        dict):
        - Drifts: "_X", "_Y" (e.g., "TH01_X", "TH01_Y")
        - Accelerations/Displacements: "_UX", "_UY" (e.g., "TH01_UX", "TH01_UY")
        - Forces: "_VX", "_VY" (e.g., "TH01_VX", "TH01_VY")

        A type without an X or Y load case has no section to offer: a global section is one
        direction of one type.
        """
        results = data_service.get_global_cache_with_matrix(result_set_id)

        available: dict[str, set[str]] = {}
        for result_type, results_matrix in results:
            for key in results_matrix:
                if key.endswith(("_X", "_UX", "_VX")):
                    available.setdefault(result_type, set()).add("X")
                elif key.endswith(("_Y", "_UY", "_VY")):
                    available.setdefault(result_type, set()).add("Y")

        for result_type in sorted({result_type for result_type, _ in results} - set(available)):
            logger.warning(
                "Global %s of result set %s has no X or Y load case; not offered",
                result_type,
                result_set_id,
            )
        return available

    def _get_available_curve_directions(
        self, result_set_id: int, data_service: DataAccessService
    ) -> list[str]:
        """Directions of the result set's pushover cases (none for an NLTHA result set)."""
        cases = data_service.get_pushover_cases(result_set_id)
        undirected = [case.name for case in cases if not case.direction]
        if undirected:
            logger.warning(
                "Pushover cases without a direction are not offered as curves: %s", undirected
            )
        return sorted({case.direction for case in cases if case.direction})

    def _get_available_element_types(
        self, result_set_id: int, data_service: DataAccessService
    ) -> list[str]:
        """Query element cache for available element result types via DataAccessService.

        Returns list of available element result types (e.g., BeamRotations, ColumnRotations).
        """
        types = data_service.get_available_types([result_set_id]).element_types

        available = []
        for result_type in types:
            # Map specific cache types to base types
            if result_type.startswith("BeamRotations"):
                if "BeamRotations" not in available:
                    available.append("BeamRotations")
            elif result_type.startswith("ColumnRotations"):
                if "ColumnRotations" not in available:
                    available.append("ColumnRotations")
            elif result_type.startswith("WallShears"):
                if "WallShears" not in available:
                    available.append("WallShears")
            elif result_type.startswith("QuadRotations"):
                if "QuadRotations" not in available:
                    available.append("QuadRotations")
            elif result_type.startswith("ColumnShears"):
                if "ColumnShears" not in available:
                    available.append("ColumnShears")
            elif result_type.startswith("ColumnAxials"):
                if "ColumnAxials" not in available:
                    available.append("ColumnAxials")
            elif result_type.startswith("BraceAxials"):
                if "BraceAxials" not in available:
                    available.append("BraceAxials")
            elif result_type.startswith("WallShearHinges"):
                if "WallShearHinges" not in available:
                    available.append("WallShearHinges")
            elif result_type.startswith("BraceAxialHinges"):
                if "BraceAxialHinges" not in available:
                    available.append("BraceAxialHinges")

        return available

    def _get_available_joint_types(
        self, result_set_id: int, data_service: DataAccessService
    ) -> list[str]:
        """Query joint cache for available joint result types via DataAccessService.

        Returns the reportable joint result types the result set holds, in report order.
        """
        types = set(data_service.get_available_types([result_set_id]).joint_types)
        return [result_type for result_type in REPORTABLE_JOINT_TYPES if result_type in types]

    @classmethod
    def _element_title(cls, result_type: str) -> str:
        """Section title of an element result type, with its unit."""
        if result_type in cls.ELEMENT_TYPE_LABELS:
            return f"{cls.ELEMENT_TYPE_LABELS[result_type]} [{cls.ELEMENT_TYPE_UNITS[result_type]}]"
        return format_result_type_with_unit(result_type)

    @classmethod
    def _joint_title(cls, result_type: str, direction: str) -> str:
        """Section title of a joint result type, with its unit."""
        if result_type in cls.JOINT_TYPE_LABELS:
            return f"{cls.JOINT_TYPE_LABELS[result_type]} [{cls.JOINT_TYPE_UNITS[result_type]}]"
        if direction:  # story-scoped: "Joint Drifts [%] - X Direction", like the global titles
            return format_result_type_with_unit(result_type.rsplit("_", 1)[0], direction)
        return format_result_type_with_unit(result_type)

    def _on_item_changed(self, item: QTreeWidgetItem, column: int) -> None:
        """Handle item check state changes."""
        if self._updating:
            return

        self._updating = True

        # Update parent states based on children
        self._update_parent_state(item)

        # Update children states based on parent
        self._update_children_state(item)

        self._updating = False
        # Debounce the signal to avoid excessive updates during rapid clicking
        self._signal_timer.start()

    def _update_parent_state(self, item: QTreeWidgetItem) -> None:
        """Update parent check state based on children."""
        parent = item.parent()
        if parent is None:
            return

        checked_count = 0
        total_count = parent.childCount()

        for i in range(total_count):
            child = parent.child(i)
            if child.checkState(0) == Qt.CheckState.Checked:
                checked_count += 1
            elif child.checkState(0) == Qt.CheckState.PartiallyChecked:
                checked_count += 0.5

        if checked_count == 0:
            parent.setCheckState(0, Qt.CheckState.Unchecked)
        elif checked_count == total_count:
            parent.setCheckState(0, Qt.CheckState.Checked)
        else:
            parent.setCheckState(0, Qt.CheckState.PartiallyChecked)

        # Recursively update grandparent
        self._update_parent_state(parent)

    def _update_children_state(self, item: QTreeWidgetItem) -> None:
        """Update children check states based on parent."""
        state = item.checkState(0)
        if state == Qt.CheckState.PartiallyChecked:
            return  # Don't propagate partial state to children

        for i in range(item.childCount()):
            child = item.child(i)
            child.setCheckState(0, state)
            self._update_children_state(child)

    def get_selected_sections(self, result_set_id: int, analysis_context: str = "NLTHA") -> list:
        """Get list of selected sections as ReportSection objects."""
        sections = []
        self._collect_selected_items(
            self.invisibleRootItem(), result_set_id, sections, analysis_context
        )
        return sections

    def _collect_selected_items(
        self,
        parent: QTreeWidgetItem,
        result_set_id: int,
        sections: list,
        analysis_context: str = "NLTHA",
    ) -> None:
        """Recursively collect checked leaf items."""
        for i in range(parent.childCount()):
            item = parent.child(i)
            data = item.data(0, Qt.ItemDataRole.UserRole)

            if item.childCount() == 0:
                # Leaf node - check if selected
                if item.checkState(0) == Qt.CheckState.Checked and data:
                    direction = data.get("direction", "")
                    result_type = data.get("result_type")
                    category = data.get("category", "Global")

                    if result_type:
                        # Element results (e.g., BeamRotations) don't have direction
                        if category == "Element":
                            section = ReportSection(
                                title=self._element_title(result_type),
                                result_type=result_type,
                                direction=direction,
                                result_set_id=result_set_id,
                                category=category,
                                analysis_context=analysis_context,
                            )
                            sections.append(section)
                        elif category == "Curves":
                            section = ReportSection(
                                title=f"Pushover Curves - {direction} Direction",
                                result_type=result_type,
                                direction=direction,
                                result_set_id=result_set_id,
                                category=category,
                                analysis_context=analysis_context,
                            )
                            sections.append(section)
                        elif category == "Joint":
                            section = ReportSection(
                                title=self._joint_title(result_type, direction),
                                result_type=result_type,
                                direction=direction,
                                result_set_id=result_set_id,
                                category=category,
                                analysis_context=analysis_context,
                            )
                            sections.append(section)
                        elif direction:
                            # Global results require direction
                            display_name = self.RESULT_TYPE_LABELS.get(result_type, result_type)
                            unit = self.RESULT_TYPE_UNITS.get(result_type, "")
                            # Match normal window format: "Story Drifts [%] - X Direction"
                            title = (
                                f"{display_name} [{unit}] - {direction} Direction"
                                if unit
                                else f"{display_name} - {direction} Direction"
                            )
                            section = ReportSection(
                                title=title,
                                result_type=result_type,
                                direction=direction,
                                result_set_id=result_set_id,
                                category=category,
                                analysis_context=analysis_context,
                            )
                            sections.append(section)
            else:
                # Parent node - recurse
                self._collect_selected_items(item, result_set_id, sections, analysis_context)

    def select_all(self) -> None:
        """Check all items."""
        self._updating = True
        for i in range(self.topLevelItemCount()):
            item = self.topLevelItem(i)
            item.setCheckState(0, Qt.CheckState.Checked)
            self._update_children_state(item)
        self._updating = False
        self._signal_timer.start()

    def clear_selection(self) -> None:
        """Uncheck all items."""
        self._updating = True
        for i in range(self.topLevelItemCount()):
            item = self.topLevelItem(i)
            item.setCheckState(0, Qt.CheckState.Unchecked)
            self._update_children_state(item)
        self._updating = False
        self._signal_timer.start()
