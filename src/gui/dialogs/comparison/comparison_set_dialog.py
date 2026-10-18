"""Dialog for creating a new comparison set."""

from PyQt6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QGroupBox,
    QCheckBox,
    QScrollArea,
    QWidget,
    QMessageBox,
)
from PyQt6.QtCore import Qt

from gui.design_tokens import FormStyles, PALETTE
from gui.styles import COLORS
from gui.ui_helpers import create_styled_button, create_styled_label
from services.data_access import DataAccessService


class ComparisonSetDialog(QDialog):
    """Dialog to create or edit a comparison set by selecting result sets and result types."""

    def __init__(
        self,
        project_id: int,
        result_sets: list,
        session_factory,
        parent=None,
        comparison_set=None,
    ):
        super().__init__(parent)
        self.project_id = project_id
        self.result_sets = result_sets  # List of ResultSet objects
        self.session_factory = session_factory
        self.comparison_set = comparison_set
        self._data_service = DataAccessService(session_factory)

        # Get available result types from the database via DataAccessService
        result_set_ids = [rs.id for rs in result_sets]
        self.global_result_types = self._get_available_global_types(result_set_ids)
        self.element_result_types = self._get_available_element_types(result_set_ids)
        self.joint_result_types = self._get_available_joint_types(result_set_ids)

        # What each result set individually holds - a type is only offered when
        # every selected result set can contribute data for it.
        self._types_by_result_set = self._build_types_by_result_set(result_set_ids)
        self._result_set_names = {rs.id: rs.name for rs in result_sets}
        self._refreshing = False

        # Selected items
        self.selected_result_set_ids = []
        self.selected_result_types = []

        # Checkboxes
        self.result_set_checkboxes = {}
        self.result_type_checkboxes = {}
        self.availability_hint = None  # created in _setup_ui

        title_text = (
            f"Edit Comparison Set - {comparison_set.name}"
            if comparison_set
            else "Create Comparison Set"
        )
        self.setWindowTitle(title_text)
        self.setModal(True)
        # Wide-oriented like folder import
        self.setMinimumSize(1200, 650)
        self.resize(1400, 700)

        self.setStyleSheet(FormStyles.dialog())
        self._setup_ui()

    def _setup_ui(self):
        """Create dialog layout."""
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(16, 8, 16, 16)
        main_layout.setSpacing(12)

        # Header with larger font
        header_text = (
            f"Edit Comparison Set: {self.comparison_set.name}"
            if self.comparison_set
            else "Create Comparison Set"
        )
        header = create_styled_label(header_text, "header")
        header.setStyleSheet(f"color: {COLORS['text']}; font-size: 24px; font-weight: 600;")
        main_layout.addWidget(header)

        # ============ TOP ROW: Name and Description ============
        config_row = QHBoxLayout()
        config_row.setSpacing(8)

        # Name input - stretch=1 to align with Result Sets column
        name_group = QGroupBox("Comparison Set Name")
        name_group.setStyleSheet(self._groupbox_style())
        name_layout = QVBoxLayout(name_group)
        name_layout.setContentsMargins(8, 8, 8, 8)

        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("e.g., COM1, COM2, DES-MCE-Comparison...")
        self.name_input.setStyleSheet(self._entry_style())
        if self.comparison_set:
            self.name_input.setText(self.comparison_set.name)
        name_layout.addWidget(self.name_input)
        config_row.addWidget(name_group, stretch=1)

        # Description input - stretch=3 to align with Result Types column
        desc_group = QGroupBox("Description (optional)")
        desc_group.setStyleSheet(self._groupbox_style())
        desc_layout = QVBoxLayout(desc_group)
        desc_layout.setContentsMargins(8, 8, 8, 8)

        self.desc_input = QLineEdit()
        self.desc_input.setPlaceholderText("e.g., Comparison of DES and MCE results...")
        self.desc_input.setStyleSheet(self._entry_style())
        if self.comparison_set and self.comparison_set.description:
            self.desc_input.setText(self.comparison_set.description)
        desc_layout.addWidget(self.desc_input)
        config_row.addWidget(desc_group, stretch=3)

        main_layout.addLayout(config_row)

        # ============ MIDDLE ROW: Result Sets | Result Types ============
        data_row = QHBoxLayout()
        data_row.setSpacing(8)

        # Result Sets Selection
        result_sets_group = QGroupBox("Result Sets to Compare")
        result_sets_group.setStyleSheet(self._groupbox_style())
        result_sets_layout = QVBoxLayout()
        result_sets_layout.setContentsMargins(8, 12, 8, 8)
        result_sets_layout.setSpacing(4)

        # Quick actions for result sets
        rs_actions_layout = QHBoxLayout()
        select_all_rs_btn = create_styled_button("All", "ghost", "sm")
        select_all_rs_btn.clicked.connect(self._select_all_result_sets)
        deselect_all_rs_btn = create_styled_button("None", "ghost", "sm")
        deselect_all_rs_btn.clicked.connect(self._deselect_all_result_sets)
        rs_actions_layout.addWidget(select_all_rs_btn)
        rs_actions_layout.addWidget(deselect_all_rs_btn)
        rs_actions_layout.addStretch()
        result_sets_layout.addLayout(rs_actions_layout)

        # Scrollable result sets
        rs_scroll = QScrollArea()
        rs_scroll.setWidgetResizable(True)
        rs_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        rs_scroll.setStyleSheet(FormStyles.scroll_area())

        rs_container = QWidget()
        rs_container_layout = QVBoxLayout(rs_container)
        rs_container_layout.setContentsMargins(4, 4, 4, 4)
        rs_container_layout.setSpacing(0)

        # Create checkboxes for each result set
        initial_rs_ids = (
            set(self.comparison_set.result_set_ids or [])
            if self.comparison_set
            else {rs.id for rs in self.result_sets}
        )
        for result_set in self.result_sets:
            checkbox = QCheckBox(f"{result_set.name}")
            checkbox.setStyleSheet(self._checkbox_style())
            checkbox.setChecked(result_set.id in initial_rs_ids)
            checkbox.stateChanged.connect(self._update_selections)
            self.result_set_checkboxes[result_set.id] = checkbox
            rs_container_layout.addWidget(checkbox)

        rs_container_layout.addStretch()
        rs_scroll.setWidget(rs_container)
        result_sets_layout.addWidget(rs_scroll)

        result_sets_group.setLayout(result_sets_layout)
        # Reduce width to align with name field (stretch=1)
        data_row.addWidget(result_sets_group, stretch=1)

        # Result Types Selection
        result_types_group = QGroupBox("Result Types to Include")
        result_types_group.setStyleSheet(self._groupbox_style())
        result_types_layout = QVBoxLayout()
        result_types_layout.setContentsMargins(8, 12, 8, 8)
        result_types_layout.setSpacing(4)

        # Quick actions for result types
        rt_actions_layout = QHBoxLayout()
        select_all_rt_btn = create_styled_button("All", "ghost", "sm")
        select_all_rt_btn.clicked.connect(self._select_all_result_types)
        deselect_all_rt_btn = create_styled_button("None", "ghost", "sm")
        deselect_all_rt_btn.clicked.connect(self._deselect_all_result_types)
        rt_actions_layout.addWidget(select_all_rt_btn)
        rt_actions_layout.addWidget(deselect_all_rt_btn)
        rt_actions_layout.addStretch()
        result_types_layout.addLayout(rt_actions_layout)

        # Three-column layout for result types (no scrolling, no border)
        rt_columns_widget = QWidget()
        rt_columns_widget.setStyleSheet("""
            QWidget {
                background-color: transparent;
            }
        """)
        rt_columns_layout = QHBoxLayout(rt_columns_widget)
        rt_columns_layout.setContentsMargins(4, 4, 4, 4)
        rt_columns_layout.setSpacing(24)

        initial_types = set(self.comparison_set.result_types or []) if self.comparison_set else None

        # Column 1: Global Results (only show if available)
        if self.global_result_types:
            global_column = QVBoxLayout()
            global_column.setSpacing(0)
            global_label = QLabel("Global Results:")
            global_label.setStyleSheet(
                f"color: {COLORS['accent']}; font-size: 13px; font-weight: 600; padding: 4px 0px;"
            )
            global_column.addWidget(global_label)

            for result_type in self.global_result_types:
                checkbox = QCheckBox(result_type)
                checkbox.setStyleSheet(self._checkbox_style(indent=False))
                checkbox.setChecked(initial_types is None or result_type in initial_types)
                checkbox.stateChanged.connect(self._update_selections)
                self.result_type_checkboxes[result_type] = checkbox
                global_column.addWidget(checkbox)

            global_column.addStretch()
            rt_columns_layout.addLayout(global_column)

        # Column 2: Element Results (only show if available)
        if self.element_result_types:
            element_column = QVBoxLayout()
            element_column.setSpacing(0)
            element_label = QLabel("Element Results:")
            element_label.setStyleSheet(
                f"color: {COLORS['accent']}; font-size: 13px; font-weight: 600; padding: 4px 0px;"
            )
            element_column.addWidget(element_label)

            for result_type in self.element_result_types:
                checkbox = QCheckBox(result_type)
                checkbox.setStyleSheet(self._checkbox_style(indent=False))
                checkbox.setChecked(initial_types is None or result_type in initial_types)
                checkbox.stateChanged.connect(self._update_selections)
                self.result_type_checkboxes[result_type] = checkbox
                element_column.addWidget(checkbox)

            element_column.addStretch()
            rt_columns_layout.addLayout(element_column)

        # Column 3: Joint Results (only show if available)
        if self.joint_result_types:
            joint_column = QVBoxLayout()
            joint_column.setSpacing(0)
            joint_label = QLabel("Joint Results:")
            joint_label.setStyleSheet(
                f"color: {COLORS['accent']}; font-size: 13px; font-weight: 600; padding: 4px 0px;"
            )
            joint_column.addWidget(joint_label)

            for result_type in self.joint_result_types:
                checkbox = QCheckBox(result_type)
                checkbox.setStyleSheet(self._checkbox_style(indent=False))
                checkbox.setChecked(initial_types is None or result_type in initial_types)
                checkbox.stateChanged.connect(self._update_selections)
                self.result_type_checkboxes[result_type] = checkbox
                joint_column.addWidget(checkbox)

            joint_column.addStretch()
            rt_columns_layout.addLayout(joint_column)

        result_types_layout.addWidget(rt_columns_widget)

        self.availability_hint = QLabel("")
        self.availability_hint.setWordWrap(True)
        self.availability_hint.setStyleSheet(
            f"color: {PALETTE['text_muted']}; font-size: 12px; padding: 2px 4px;"
        )
        self.availability_hint.hide()
        result_types_layout.addWidget(self.availability_hint)

        result_types_group.setLayout(result_types_layout)
        # Increase width to fill space (stretch=3 to align with name+desc span of 1+2=3)
        data_row.addWidget(result_types_group, stretch=3)

        main_layout.addLayout(data_row, stretch=1)

        # ============ BOTTOM ROW: Buttons ============
        button_layout = QHBoxLayout()
        button_layout.setSpacing(12)
        button_layout.addStretch()

        self.cancel_btn = create_styled_button("Cancel", "ghost")
        self.cancel_btn.clicked.connect(self.reject)
        button_layout.addWidget(self.cancel_btn)

        btn_text = "Save Changes" if self.comparison_set else "Create Comparison Set"
        self.create_btn = create_styled_button(btn_text, "primary")
        self.create_btn.clicked.connect(self._validate_and_accept)
        button_layout.addWidget(self.create_btn)

        main_layout.addLayout(button_layout)

        # Initialize selections
        self._update_selections()

    @staticmethod
    def _groupbox_style() -> str:
        return FormStyles.group_box()

    @staticmethod
    def _entry_style() -> str:
        c = PALETTE
        return f"""
            QLineEdit {{
                background-color: {c['bg_tertiary']};
                border: 1px solid {c['border_default']};
                border-radius: 6px;
                padding: 8px 12px;
                color: {c['text_primary']};
            }}
            QLineEdit:focus {{
                border-color: {c['accent_primary']};
            }}
        """

    @staticmethod
    def _checkbox_style(indent: bool = False) -> str:
        return FormStyles.checkbox(indent=indent)

    def _select_all_result_sets(self):
        """Select all result set checkboxes."""
        for checkbox in self.result_set_checkboxes.values():
            checkbox.setChecked(True)

    def _deselect_all_result_sets(self):
        """Deselect all result set checkboxes."""
        for checkbox in self.result_set_checkboxes.values():
            checkbox.setChecked(False)

    def _select_all_result_types(self):
        """Select every result type available in all selected result sets."""
        for checkbox in self.result_type_checkboxes.values():
            if checkbox.isEnabled():
                checkbox.setChecked(True)

    def _deselect_all_result_types(self):
        """Deselect all result type checkboxes."""
        for checkbox in self.result_type_checkboxes.values():
            checkbox.setChecked(False)

    def _build_types_by_result_set(self, result_set_ids: list) -> dict:
        """Map result set id -> base result types that set has data for."""
        types_by_set = {}
        for result_set_id in result_set_ids:
            types = set(self._data_service.get_available_global_types([result_set_id]))
            for result_type in self._data_service.get_available_element_types([result_set_id]):
                types.add(result_type.split("_")[0])
            for result_type in self._data_service.get_available_joint_types([result_set_id]):
                types.add(result_type.split("_")[0])
            types_by_set[result_set_id] = types
        return types_by_set

    def _missing_from(self, result_type: str) -> list:
        """Names of the selected result sets that hold no data for a result type."""
        return [
            self._result_set_names.get(rs_id, str(rs_id))
            for rs_id in self.selected_result_set_ids
            if result_type not in self._types_by_result_set.get(rs_id, set())
        ]

    def _refresh_type_availability(self):
        """Disable result types that any selected result set cannot contribute to.

        Comparing a type only one side has produces an empty section, so those
        types are unchecked and greyed out rather than silently stored.
        """
        unavailable = []
        for result_type, checkbox in self.result_type_checkboxes.items():
            missing = self._missing_from(result_type)
            checkbox.setEnabled(not missing)
            if missing:
                checkbox.setChecked(False)
                checkbox.setToolTip("No data in: " + ", ".join(missing))
                unavailable.append(result_type)
            else:
                checkbox.setToolTip("")

        if self.availability_hint is None:
            return

        if unavailable:
            self.availability_hint.setText(
                "Excluded - missing from at least one selected result set: "
                + ", ".join(sorted(unavailable))
            )
            self.availability_hint.show()
        else:
            self.availability_hint.clear()
            self.availability_hint.hide()

    def _get_available_global_types(self, result_set_ids: list) -> list:
        """Get available global result types from cache via DataAccessService."""
        types = self._data_service.get_available_global_types(result_set_ids)

        # Map cache names to display names and maintain order
        type_map = {
            "Drifts": "Drifts",
            "Accelerations": "Accelerations",
            "Forces": "Forces",
            "Displacements": "Displacements",
        }

        return [display for cache, display in type_map.items() if cache in types]

    def _get_available_element_types(self, result_set_ids: list) -> list:
        """Get available element result types from cache via DataAccessService."""
        types = self._data_service.get_available_element_types(result_set_ids)

        # Extract base types (remove direction suffixes like _V22, _V33)
        base_types = set()
        for t in types:
            # Split on underscore and take first part (e.g., 'WallShears_V22' -> 'WallShears')
            base = t.split("_")[0]
            base_types.add(base)

        # Map cache names to display names and maintain order
        type_map = {
            "WallShears": "WallShears",
            "WallShearHinges": "WallShearHinges",
            "QuadRotations": "QuadRotations",
            "ColumnShears": "ColumnShears",
            "ColumnAxials": "ColumnAxials",
            "BraceAxials": "BraceAxials",
            "BraceAxialHinges": "BraceAxialHinges",
            "ColumnRotations": "ColumnRotations",
            "BeamRotations": "BeamRotations",
        }

        return [display for cache, display in type_map.items() if cache in base_types]

    def _get_available_joint_types(self, result_set_ids: list) -> list:
        """Get available joint result types from cache via DataAccessService."""
        types = self._data_service.get_available_joint_types(result_set_ids)

        # Extract base types (remove suffixes like _Min)
        base_types = set()
        for t in types:
            # Split on underscore and take first part (e.g., 'SoilPressures_Min' -> 'SoilPressures')
            base = t.split("_")[0]
            base_types.add(base)

        # Map cache names to display names and maintain order
        type_map = {
            "SoilPressures": "SoilPressures",
            "VerticalDisplacements": "VerticalDisplacements",
            "JointReactions": "JointReactions",
            "JointDrifts": "JointDrifts",
            "JointAccelerations": "JointAccelerations",
            "JointDisplacements": "JointDisplacements",
        }

        return [display for cache, display in type_map.items() if cache in base_types]

    def _update_selections(self):
        """Update selected result sets and result types."""
        if self._refreshing:
            return

        self._refreshing = True
        try:
            # Update selected result set IDs
            self.selected_result_set_ids = [
                rs_id
                for rs_id, checkbox in self.result_set_checkboxes.items()
                if checkbox.isChecked()
            ]

            # Types missing from one of the selected sets are taken off the table
            self._refresh_type_availability()

            # Update selected result types
            self.selected_result_types = [
                rt
                for rt, checkbox in self.result_type_checkboxes.items()
                if checkbox.isChecked() and checkbox.isEnabled()
            ]
        finally:
            self._refreshing = False

    def _validate_and_accept(self):
        """Validate inputs and accept dialog."""
        name = self.name_input.text().strip()

        if not name:
            QMessageBox.warning(
                self, "Invalid Input", "Please enter a name for the comparison set."
            )
            return

        if len(self.selected_result_set_ids) < 2:
            QMessageBox.warning(
                self, "Invalid Selection", "Please select at least 2 result sets to compare."
            )
            return

        if len(self.selected_result_types) == 0:
            QMessageBox.warning(
                self, "Invalid Selection", "Please select at least one result type to include."
            )
            return

        original_name = getattr(self.comparison_set, "name", None) if self.comparison_set else None
        if name != original_name and self._data_service.check_comparison_set_duplicate(
            self.project_id, name
        ):
            QMessageBox.warning(
                self,
                "Duplicate Name",
                f"A comparison set named '{name}' already exists.\n"
                "Please choose a different name.",
            )
            return

        self.accept()

    def get_comparison_data(self):
        """Get the comparison set configuration."""
        return {
            "name": self.name_input.text().strip(),
            "description": self.desc_input.text().strip() or None,
            "result_set_ids": self.selected_result_set_ids,
            "result_types": self.selected_result_types,
        }
