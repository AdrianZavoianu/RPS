"""Project detail window - shows results browser and data visualization."""

import logging

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QMainWindow

from gui.controllers.project_detail_controller import ProjectDetailController
from gui.controllers.result_view_controller import ResultViewController
from gui.settings_manager import settings
from gui.settings_popup import SettingsPopup
from gui.styles import COLORS
from gui.tree_browser import ResultsTreeBrowser
from gui.window_chrome import install_window_chrome
from gui.window_utils import enable_dark_title_bar
from services.project_runtime import ProjectRuntime

from . import dataset_loaders
from . import event_handlers
from . import export_actions
from . import import_actions
from . import management_actions
from . import project_data
from .content import ContentArea, build_content_area
from .header import ProjectHeader
from .window_view import ProjectDetailWindowView

logger = logging.getLogger(__name__)


class ProjectDetailWindow(QMainWindow):
    """Project detail window with results browser, table, and plots."""

    def __init__(self, runtime: ProjectRuntime, parent=None):
        super().__init__(parent)
        self.runtime = runtime
        self.context = runtime.context
        self.session = runtime.session
        self.data_service = runtime.data_service

        # Repositories (shared via runtime helper)
        self.project_repo = runtime.repos.project
        self.result_set_repo = runtime.repos.result_set
        self.cache_repo = runtime.repos.cache
        self.story_repo = runtime.repos.story
        self.load_case_repo = runtime.repos.load_case
        self.abs_maxmin_repo = runtime.repos.abs_maxmin
        self.element_repo = runtime.repos.element
        self.element_cache_repo = runtime.repos.element_cache
        self.joint_cache_repo = runtime.repos.joint_cache

        self.project = runtime.project
        self.project_id = self.project.id
        self.project_name = self.project.name
        self.result_service = runtime.result_service

        # Selection + context controller
        self.controller = ProjectDetailController(
            project_id=self.project_id, cache_repo=self.cache_repo
        )
        self.view_controller = ResultViewController(
            self.project_id, self.cache_repo, self.controller
        )

        self.setup_ui()
        self.load_project_data()
        enable_dark_title_bar(self)

        # Connect to settings changes for layout borders
        settings.settings_changed.connect(self._on_settings_changed)
        self._apply_layout_borders()

    def showEvent(self, event):
        """Ensure the window opens maximized for better workspace visibility."""
        super().showEvent(event)
        self.setWindowState(self.windowState() | Qt.WindowState.WindowMaximized)

    def setup_ui(self):
        """Setup the user interface."""
        self.setWindowTitle(f"RPS - {self.project_name}")
        self.setMinimumSize(1400, 800)

        # Central widget
        central_view = ProjectDetailWindowView()
        self.setCentralWidget(central_view)
        layout = central_view.layout

        # Header bar (modular component)
        self.header = ProjectHeader(
            self.project_name,
            on_switch_context=self._switch_context,
            on_load_nltha=self.load_data_from_folder,
            on_load_time_series=self.load_time_series,
            on_create_comparison=self.create_comparison_set,
            on_manage_results=self.open_manage_results,
            on_export_nltha=self.export_results,
            on_load_pushover_curves=self.load_pushover_curves,
            on_load_pushover_results=self.load_pushover_results,
            on_export_pushover=self.export_results,
            on_export_project=self.export_project_excel,
            on_settings=self._show_settings_popup,
            on_open_reporting=self.open_reporting,
            on_open_pushover_reporting=self.open_pushover_reporting,
        )
        self.header.set_context("NLTHA")
        self.header.add_window_controls(install_window_chrome(self, self.header))
        layout.addWidget(self.header)

        # Spacing below header (stored for border mode adjustment)
        self._header_spacer = central_view.header_spacer
        layout.addWidget(self._header_spacer)

        # Main content splitter (browser | table + plots)
        self._main_splitter = central_view.main_splitter
        splitter = self._main_splitter

        # Left: Results browser
        self.browser = ResultsTreeBrowser(self.project_id)
        self.browser.selection_changed.connect(self.on_browser_selection_changed)
        self.browser.comparison_selected.connect(self.on_comparison_selected)
        self.browser.comparison_element_selected.connect(self.on_comparison_element_selected)
        self.browser.result_set_rename_requested.connect(self.rename_result_set)
        self.browser.result_set_delete_requested.connect(self.delete_result_set)
        self.browser.comparison_set_edit_requested.connect(self.edit_comparison_set)
        self.browser.comparison_set_rename_requested.connect(self.rename_comparison_set)
        self.browser.comparison_set_delete_requested.connect(self.delete_comparison_set)
        self.browser.manage_results_requested.connect(self.open_manage_results)
        splitter.addWidget(self.browser)

        # Right: Content area (table + plots)
        self._content_area = build_content_area()
        self._content_widget = self._content_area.widget

        # Expose views for existing handlers
        self.content_title = self._content_area.content_title
        self.standard_view = self._content_area.standard_view
        self.comparison_view = self._content_area.comparison_view
        self.maxmin_widget = self._content_area.maxmin_widget
        self.all_rotations_widget = self._content_area.all_rotations_widget
        self.comparison_all_rotations_widget = self._content_area.comparison_all_rotations_widget
        self.comparison_joint_scatter_widget = self._content_area.comparison_joint_scatter_widget
        self.soil_pressure_plot_widget = self._content_area.soil_pressure_plot_widget
        self.beam_rotations_table = self._content_area.beam_rotations_table
        self.pushover_curve_view = self._content_area.pushover_curve_view
        self.story_selector = self._content_area.story_selector
        self.story_selector.currentIndexChanged.connect(self._on_story_selector_changed)
        splitter.addWidget(self._content_widget)

        # Set splitter proportions (browser 220px, rest for content)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 5)
        splitter.setSizes([220, 1180])  # Browser 220px default for full text visibility

        layout.addWidget(splitter)

        # Hide status bar for cleaner UI
        self.statusBar().hide()

    def _on_story_selector_changed(self, _index: int) -> None:
        """Reload the active story-scoped joint view for the newly selected story."""
        event_handlers.on_story_selection_changed(self, self._content_area.current_story())

    def _switch_context(self, context: str):
        """Switch between NLTHA and Pushover contexts."""
        current_ctx = self.controller.get_active_context().value
        logger.debug("_switch_context called: '%s' -> '%s'", current_ctx, context)

        if self.controller.get_active_context().value == context:
            logger.debug("Context already '%s', no change", context)
            return  # Already active

        self.controller.set_active_context(context)
        logger.debug("Context switched to '%s'", context)

        self.header.set_context(context)

    @property
    def content_area(self) -> ContentArea:
        """Expose content area for view loaders."""
        return self._content_area

    # -------------------------------------------------------------------------
    # Event handlers - delegate to event_handlers module
    # -------------------------------------------------------------------------

    def on_browser_selection_changed(
        self,
        result_set_id: int,
        category: str,
        result_type: str,
        direction: str,
        element_id: int = 0,
    ):
        """Handle browser selection changes."""
        event_handlers.on_browser_selection_changed(
            self, result_set_id, category, result_type, direction, element_id
        )

    def on_comparison_selected(self, comparison_set_id: int, result_type: str, direction: str):
        """Handle comparison set selection."""
        event_handlers.on_comparison_selected(self, comparison_set_id, result_type, direction)

    def on_comparison_element_selected(
        self, comparison_set_id: int, result_type: str, element_id: int, direction: str
    ):
        """Handle comparison element selection."""
        event_handlers.on_comparison_element_selected(
            self, comparison_set_id, result_type, element_id, direction
        )

    # -------------------------------------------------------------------------
    # View loaders - delegate to view_loaders module
    # -------------------------------------------------------------------------

    def load_standard_dataset(self, result_type: str, direction: str, result_set_id: int) -> None:
        return dataset_loaders.load_standard_dataset(self, result_type, direction, result_set_id)

    def load_element_dataset(
        self, element_id: int, result_type: str, direction: str, result_set_id: int
    ) -> None:
        return dataset_loaders.load_element_dataset(
            self, element_id, result_type, direction, result_set_id
        )

    def load_joint_dataset(self, result_type: str, result_set_id: int) -> None:
        return dataset_loaders.load_joint_dataset(self, result_type, result_set_id)

    def load_maxmin_dataset(self, result_set_id: int, base_result_type: str = "Drifts"):
        return dataset_loaders.load_maxmin_dataset(self, result_set_id, base_result_type)

    def load_element_maxmin_dataset(
        self, element_id: int, result_set_id: int, base_result_type: str = "WallShears"
    ):
        return dataset_loaders.load_element_maxmin_dataset(
            self, element_id, result_set_id, base_result_type
        )

    def load_all_rotations(self, result_set_id: int):
        return dataset_loaders.load_all_rotations(self, result_set_id)

    def load_all_column_rotations(self, result_set_id: int):
        return dataset_loaders.load_all_column_rotations(self, result_set_id)

    def load_all_beam_rotations(self, result_set_id: int):
        return dataset_loaders.load_all_beam_rotations(self, result_set_id)

    def load_all_brace_axials(self, result_set_id: int):
        return dataset_loaders.load_all_brace_axials(self, result_set_id)

    def load_beam_rotations_table(self, result_set_id: int):
        return dataset_loaders.load_beam_rotations_table(self, result_set_id)

    def load_brace_axials_table(self, result_set_id: int):
        return dataset_loaders.load_brace_axials_table(self, result_set_id)

    def load_all_soil_pressures(self, result_set_id: int):
        return dataset_loaders.load_all_soil_pressures(self, result_set_id)

    def load_soil_pressures_table(self, result_set_id: int):
        return dataset_loaders.load_soil_pressures_table(self, result_set_id)

    def load_all_vertical_displacements(self, result_set_id: int):
        return dataset_loaders.load_all_vertical_displacements(self, result_set_id)

    def load_vertical_displacements_table(self, result_set_id: int):
        return dataset_loaders.load_vertical_displacements_table(self, result_set_id)

    def load_pushover_curve(self, case_name: str):
        return dataset_loaders.load_pushover_curve(self, case_name)

    def load_all_pushover_curves(self, direction: str):
        return dataset_loaders.load_all_pushover_curves(self, direction)

    def load_comparison_all_rotations(self, comparison_set):
        return dataset_loaders.load_comparison_all_rotations(self, comparison_set)

    def load_comparison_joint_scatter(self, comparison_set, result_type: str):
        return dataset_loaders.load_comparison_joint_scatter(self, comparison_set, result_type)

    def create_comparison_set(self):
        return dataset_loaders.create_comparison_set(self)

    def open_manage_results(self, initial_tab: int = 0):
        """Open the Manage Results and Comparisons dialog."""
        return management_actions.open_manage_results(self, initial_tab)

    def rename_result_set(self, result_set_id: int, current_name: str = ""):
        return management_actions.rename_result_set(self, result_set_id, current_name)

    def delete_result_set(self, result_set_id: int, name: str = ""):
        return management_actions.delete_result_set(self, result_set_id, name)

    def edit_comparison_set(self, comparison_set_id: int):
        return management_actions.edit_comparison_set(self, comparison_set_id)

    def rename_comparison_set(self, comparison_set_id: int, current_name: str = ""):
        return management_actions.rename_comparison_set(self, comparison_set_id, current_name)

    def delete_comparison_set(self, comparison_set_id: int, name: str = ""):
        return management_actions.delete_comparison_set(self, comparison_set_id, name)

    def _get_available_result_types(self, result_sets):
        """Check which result types have data for each result set."""
        return dataset_loaders.get_available_result_types(self, result_sets)

    def load_project_data(self):
        """Load project data and populate browser."""
        return project_data.load_project_data(self)

    # -------------------------------------------------------------------------
    # Import dialogs
    # -------------------------------------------------------------------------

    def load_data_from_folder(self):
        """Load data from folder into current project."""
        return import_actions.load_data_from_folder(self)

    def load_pushover_curves(self):
        """Load pushover curves from Excel file."""
        return import_actions.load_pushover_curves(self)

    def _on_pushover_import_completed(self, stats: dict):
        """Handle pushover import completion."""
        return import_actions.on_pushover_import_completed(self, stats)

    def load_pushover_results(self):
        """Load pushover global results from folder."""
        return import_actions.load_pushover_results(self)

    def _on_pushover_global_import_completed(self, stats: dict):
        """Handle pushover global results import completion."""
        return import_actions.on_pushover_global_import_completed(self, stats)

    def load_time_series(self):
        """Load time history data for animated visualization."""
        return import_actions.load_time_series(self)

    def _on_time_series_import_completed(self, count: int):
        """Handle time series import completion."""
        return import_actions.on_time_series_import_completed(self, count)

    # -------------------------------------------------------------------------
    # Export methods
    # -------------------------------------------------------------------------

    def export_results(self):
        """Export results to file - contextual based on active mode."""
        return export_actions.export_results(self)

    def export_nltha_results(self):
        """Export NLTHA results."""
        return export_actions.export_nltha_results(self)

    def open_reporting(self):
        """Open the reporting window for generating PDF reports."""
        return export_actions.open_reporting(self)

    def open_pushover_reporting(self):
        """Open the reporting window for generating PDF reports for Pushover results."""
        return export_actions.open_pushover_reporting(self)

    def export_pushover_results(self):
        """Export pushover results."""
        return export_actions.export_pushover_results(self)

    def export_project_excel(self):
        """Export complete project to Excel workbook."""
        return export_actions.export_project_excel(self)

    def _show_settings_popup(self):
        """Show the settings popup below the settings button."""
        popup = SettingsPopup(self)
        popup.show_below(self.header.settings_button)

    def _on_settings_changed(self, key: str, value):
        """Handle global settings changes."""
        if key == "layout_borders_enabled":
            self._apply_layout_borders()

    def _apply_layout_borders(self):
        """Apply or remove layout borders based on settings."""
        border_color = COLORS["border"]
        if settings.layout_borders_enabled:
            # Convert spacer to border line (1px height with border color)
            self._header_spacer.setFixedHeight(1)
            self._header_spacer.setStyleSheet(f"background-color: {border_color};")

            # Header: padding adjustment (no CSS border - using spacer as border)
            self.header.setStyleSheet(f"""
                QWidget#projectHeader {{
                    background-color: {COLORS['background']};
                    border: none;
                    min-height: 44px;
                    max-height: 44px;
                }}
            """)
            self.header.setFixedHeight(44)

            # Use splitter handle as vertical separator (1px to match header border)
            self._main_splitter.setHandleWidth(1)
            self._main_splitter.setStyleSheet(f"""
                QSplitter#mainSplitter::handle {{
                    background-color: {border_color};
                    max-width: 1px;
                    min-width: 1px;
                }}
                QSplitter#mainSplitter::handle:hover {{
                    background-color: {COLORS['accent']};
                }}
            """)

            # Increase left margin on content area for spacing from border
            self._content_widget.layout().setContentsMargins(12, 4, 6, 4)
        else:
            # Restore spacer below header (transparent)
            self._header_spacer.setFixedHeight(8)
            self._header_spacer.setStyleSheet("background-color: transparent;")

            # Remove borders - restore original height
            self.header.setStyleSheet(f"""
                QWidget#projectHeader {{
                    background-color: {COLORS['background']};
                    border: none;
                    min-height: 36px;
                    max-height: 36px;
                }}
            """)
            self.header.setFixedHeight(36)

            # Restore transparent splitter handle
            self._main_splitter.setHandleWidth(1)
            self._main_splitter.setStyleSheet("""
                QSplitter#mainSplitter::handle {
                    background-color: transparent;
                    border: none;
                }
                QSplitter#mainSplitter::handle:hover {
                    background-color: rgba(74, 125, 137, 0.2);
                }
            """)

            # Restore original content margins
            self._content_widget.layout().setContentsMargins(6, 4, 6, 4)

    # -------------------------------------------------------------------------
    # Cleanup
    # -------------------------------------------------------------------------

    def closeEvent(self, event):
        """Handle window close event - clean up all resources."""
        try:
            self._cleanup_resources()
            self._remove_from_parent_tracking()
        finally:
            event.accept()

    def _cleanup_resources(self) -> None:
        """Release DB/session/runtime resources on window close."""
        import gc
        import time

        project_name = getattr(self, "project_name", "Unknown")
        logger.debug("Closing project window: %s", project_name)

        db_path = self.context.db_path if getattr(self, "context", None) else None

        if getattr(self, "session", None):
            try:
                logger.debug("Rolling back and closing session...")
                self.session.rollback()
                self.session.close()
                logger.debug("Session closed successfully")
            except Exception as exc:
                logger.exception("Error closing session: %s", exc)
            finally:
                self.session = None

        if getattr(self, "runtime", None):
            try:
                logger.debug("Disposing runtime...")
                self.runtime.dispose()
                logger.debug("Runtime disposed successfully")
            except Exception as exc:
                logger.exception("Error disposing runtime: %s", exc)
            finally:
                self.runtime = None

        if getattr(self, "context", None):
            self.context = None

        logger.debug("Running garbage collection...")
        gc.collect()

        time.sleep(0.1)

        if db_path:
            logger.debug("Disposing database engine...")
            from services.project_service import dispose_project_engine_for_path

            dispose_project_engine_for_path(db_path)

        logger.debug("Project window closed successfully: %s", project_name)

    def _remove_from_parent_tracking(self) -> None:
        """Remove this window from parent tracking if present."""
        parent = self.parent()
        if not hasattr(parent, "_project_windows"):
            return
        parent_name = getattr(self, "project_name", None)
        if parent_name and parent_name in parent._project_windows:
            logger.debug("Removing %s from parent tracking...", parent_name)
            parent._project_windows.pop(parent_name, None)

    @staticmethod
    def _extract_base_result_type(result_type: str) -> str:
        """Return the base result type name from a MaxMin identifier."""
        if not result_type.startswith("MaxMin"):
            return result_type or "Drifts"
        base = result_type.replace("MaxMin", "", 1)
        return base or "Drifts"
