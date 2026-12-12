"""Main application window."""

from typing import Dict

from PyQt6.QtWidgets import (
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QStackedWidget,
    QScrollArea,
    QFrame,
    QSizePolicy,
    QDialog,
    QFormLayout,
    QLineEdit,
    QTextEdit,
    QApplication,
    QComboBox,
)
from PyQt6.QtCore import QEvent, Qt, QSize
from PyQt6.QtGui import QAction, QKeySequence, QPixmap, QShortcut
from PyQt6.QtWidgets import QMessageBox
from datetime import datetime

from .window_utils import enable_dark_title_bar
from .window_chrome import install_window_chrome
from .project_detail import ProjectDetailWindow
from .project_grid_widget import (
    CARD_CANDIDATE,
    CARD_PROJECT,
    CARD_UNREADABLE,
    SORT_OPTIONS,
    ProjectGridWidget,
)
from .design_tokens import FormStyles
from .icons.qt_adapter import IconColors, get_icon
from .styles import COLORS
from .ui_helpers import create_styled_button, create_styled_label
from .icon_utils import colored_logo_image
from .dialogs.settings.diagnostics_dialog import DiagnosticsDialog
from .controllers.project_controller import ProjectController
from utils.env import is_dev_mode


class MainWindow(QMainWindow):
    """Main application window with menu, results browser, and visualization area."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Results Processing System")
        self.setMinimumSize(QSize(1200, 800))

        # Apply primary background to main window
        self.setStyleSheet(f"QMainWindow {{ background-color: {COLORS['background']}; }}")

        # Store current project
        self.current_project = None

        # Track open project detail windows {project_name: window}
        self._project_windows: Dict[str, ProjectDetailWindow] = {}

        # Controller orchestrating project CRUD ops
        self.project_controller = ProjectController()

        # Initialize UI components
        self._create_central_widget()
        self._create_status_bar()

        # Apply object names for styling
        self.setObjectName("mainWindow")

        # Default to Projects page on launch
        self._show_projects()

    def showEvent(self, event):
        """Override showEvent to apply dark title bar after window is shown."""
        super().showEvent(event)
        # Enable dark title bar on Windows
        enable_dark_title_bar(self)

    def _create_central_widget(self):
        """Create central widget with header navigation and stacked pages."""
        central_widget = QWidget()
        self.setCentralWidget(central_widget)

        layout = QVBoxLayout(central_widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._create_header(layout)
        self._create_content_area(layout)

    def _create_status_bar(self):
        """Create status bar - hidden for cleaner UI."""
        self.statusBar().hide()

    def _show_diagnostics(self):
        """Open diagnostics dialog showing log output."""
        dialog = DiagnosticsDialog(self)
        dialog.exec()

    def _create_header(self, container_layout: QVBoxLayout):
        """Create top header bar with logo and navigation."""
        header = QFrame()
        header.setObjectName("topHeader")
        header.setFrameShape(QFrame.Shape.NoFrame)
        header.setFixedHeight(80)  # Compact header
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(24, 8, 12, 8)
        header_layout.setSpacing(16)

        # Branded logo on the left (colorized mask)
        logo_label = QLabel()
        logo_label.setObjectName("headerLogo")
        logo_label.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        # Scale logo based on header height and keep aspect ratio (HiDPI safe)
        target_logo_height = 56  # Larger logo

        # The mask in a lighter teal; a frozen build without the asset falls back to text
        image = colored_logo_image("#6b9dad")
        if not image.isNull():
            pixmap = QPixmap.fromImage(image)

            # HiDPI-aware scaling: scale in device pixels and set DPR on pixmap
            app = QApplication.instance()
            screen = app.primaryScreen() if app else None
            dpr = float(screen.devicePixelRatio()) if screen else 1.0

            target_h_px = max(1, int(target_logo_height * dpr))
            scaled = pixmap.scaledToHeight(
                target_h_px,
                Qt.TransformationMode.SmoothTransformation,
            )
            scaled.setDevicePixelRatio(dpr)

            logo_label.setPixmap(scaled)
            # Prevent stretching; size label to pixmap logical size and keep as minimum
            logo_label.setScaledContents(False)
            logo_label.setMinimumSize(int(scaled.width() / dpr), int(scaled.height() / dpr))
            logo_label.adjustSize()
            logo_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        else:
            logo_label.setText("RPS")
            logo_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            logo_label.setStyleSheet(
                f"font-size: 24px; font-weight: bold; color: {COLORS['accent']};"
            )
        header_layout.addWidget(logo_label)

        header_layout.addStretch()

        self.nav_buttons = {}
        nav_items = [
            ("Home", self._show_home),
            ("Projects", self._show_projects),
            ("Doc", self._show_docs),
        ]

        for title, handler in nav_items:
            button = QPushButton(title)
            button.setObjectName("navButton")
            button.setCheckable(True)
            button.setAutoExclusive(True)
            button.clicked.connect(handler)
            header_layout.addWidget(button)
            self.nav_buttons[title] = button

        header_layout.addSpacing(8)
        header_layout.addWidget(install_window_chrome(self, header))

        container_layout.addWidget(header, stretch=0)

    def _create_content_area(self, container_layout: QVBoxLayout):
        """Create stacked pages for navigation targets."""
        self.stack = QStackedWidget()
        self.home_page = self._build_home_page()
        self.projects_page = self._build_projects_page()
        self.docs_page = self._build_docs_page()

        self.stack.addWidget(self.home_page)
        self.stack.addWidget(self.projects_page)
        self.stack.addWidget(self.docs_page)

        container_layout.addWidget(self.stack, stretch=1)

        # Default to Projects page
        self._set_active_nav("Projects")
        self.stack.setCurrentWidget(self.projects_page)
        self._refresh_projects()

    def _build_home_page(self) -> QWidget:
        """Create the home/landing page."""
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(48, 48, 48, 48)
        layout.setSpacing(24)

        headline = QLabel("Results Processing System")
        headline.setObjectName("pageHeadline")
        headline.setWordWrap(True)

        subheading = QLabel(
            "Process structural engineering output from ETABS/SAP2000 with a clean, web-inspired desktop experience."
        )
        subheading.setObjectName("pageSubheadline")
        subheading.setWordWrap(True)

        description = QLabel(
            "RPS imports multi-sheet Excel exports, persists them to a local SQLite database, "
            "and gives engineers a fast way to browse load cases, story metrics, and time-history plots. "
            "Use the importer to bring in fresh models, then explore projects from the Projects view."
        )
        description.setWordWrap(True)
        description.setObjectName("pageBodyText")

        # Import buttons
        import_layout = QHBoxLayout()
        import_layout.setSpacing(12)

        folder_import_button = QPushButton("Import from Folder")
        folder_import_button.setObjectName("primaryAction")
        folder_import_button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        folder_import_button.clicked.connect(self._on_folder_import)
        import_layout.addWidget(folder_import_button)

        import_layout.addStretch()

        layout.addWidget(headline)
        layout.addWidget(subheading)
        layout.addWidget(description)
        layout.addLayout(import_layout)
        layout.addStretch()

        return page

    def _build_projects_page(self) -> QWidget:
        """Create projects page container."""
        page = QWidget()
        outer_layout = QVBoxLayout(page)
        outer_layout.setContentsMargins(24, 4, 24, 24)  # Minimal top margin
        outer_layout.setSpacing(12)

        title = QLabel("My Projects")
        title.setObjectName("pageHeadline")
        outer_layout.addWidget(title)

        controls = QHBoxLayout()
        controls.setSpacing(12)

        create_button = QPushButton("Create New Project")
        create_button.setObjectName("primaryAction")
        create_button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        create_button.clicked.connect(self._on_create_project)
        controls.addWidget(create_button)

        import_project_button = QPushButton("Import Project")
        import_project_button.setObjectName("secondaryAction")
        import_project_button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        import_project_button.setToolTip("Import complete project from Excel file")
        import_project_button.clicked.connect(self._on_import_project)
        controls.addWidget(import_project_button)

        # Shown only while copied project folders can be registered (_refresh_projects)
        self.register_all_button = QPushButton("Register all")
        self.register_all_button.setObjectName("secondaryAction")
        self.register_all_button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.register_all_button.setToolTip(
            "Add every copied project folder that can be registered to the project list"
        )
        self.register_all_button.clicked.connect(self._register_all_projects)
        self.register_all_button.hide()
        controls.addWidget(self.register_all_button)

        controls.addStretch()

        # Filter: Ctrl+F focuses it; Esc clears it and moves to the first card; Enter or
        # Down moves to the first card (the results tree's filter behaves the same way).
        self.project_filter_edit = QLineEdit()
        self.project_filter_edit.setPlaceholderText("Filter projects (Ctrl+F)")
        self.project_filter_edit.setAccessibleName("Filter projects")
        self.project_filter_edit.setToolTip(
            "Show only projects whose name or description contains this text (Esc clears)"
        )
        self.project_filter_edit.setClearButtonEnabled(True)
        clear_action = self.project_filter_edit.findChild(QAction)
        clear_action.setIcon(get_icon("core.close", colors=IconColors.secondary()))
        self.project_filter_edit.setStyleSheet(FormStyles.line_edit())
        self.project_filter_edit.setMinimumWidth(280)
        self.project_filter_edit.installEventFilter(self)
        self.project_filter_edit.returnPressed.connect(self._focus_first_project)
        controls.addWidget(self.project_filter_edit)

        controls.addWidget(create_styled_label("Sort", "muted"))
        self.project_sort_combo = QComboBox()
        self.project_sort_combo.setAccessibleName("Sort projects")
        for label, key in SORT_OPTIONS:
            self.project_sort_combo.addItem(label, key)
        controls.addWidget(self.project_sort_combo)

        self._find_shortcut = QShortcut(QKeySequence(QKeySequence.StandardKey.Find), self)
        # Window scope: project windows and dialogs keep their own Ctrl+F.
        self._find_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        self._find_shortcut.activated.connect(self._focus_project_filter)

        outer_layout.addLayout(controls)

        self.projects_scroll = QScrollArea()
        self.projects_scroll.setWidgetResizable(True)
        self.projects_scroll.setFrameShape(QFrame.Shape.NoFrame)  # Remove scroll area border
        self.projects_scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self.project_grid = ProjectGridWidget(
            on_open=self._open_project_detail,
            on_delete=self._delete_project,
            on_register=self._register_project,
            on_remove_registration=self._remove_registration,
        )
        self.projects_scroll.setWidget(self.project_grid)
        outer_layout.addWidget(self.projects_scroll)

        self.project_filter_edit.textChanged.connect(self.project_grid.set_filter_text)
        self.project_sort_combo.currentIndexChanged.connect(
            lambda _: self.project_grid.set_sort_key(self.project_sort_combo.currentData())
        )

        return page

    def _focus_project_filter(self) -> None:
        if self.stack.currentWidget() is not self.projects_page:
            self._show_projects()
        self.project_filter_edit.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self.project_filter_edit.selectAll()

    def _focus_first_project(self) -> None:
        self.project_grid.focus_first_card()

    def eventFilter(self, watched, event):
        if watched is self.project_filter_edit and event.type() == QEvent.Type.KeyPress:
            if event.key() == Qt.Key.Key_Escape:
                self.project_filter_edit.clear()
                self._focus_first_project()
                return True
            if event.key() == Qt.Key.Key_Down:
                self._focus_first_project()
                return True
        return super().eventFilter(watched, event)

    def _build_docs_page(self) -> QWidget:
        """Create documentation placeholder page."""
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(48, 48, 48, 48)
        layout.setSpacing(16)

        title = QLabel("Documentation")
        title.setObjectName("pageHeadline")
        layout.addWidget(title)

        body = QLabel(
            "Refer to the internal knowledge base and PRD for implementation details. "
            "A dedicated documentation view will live here soon."
        )
        body.setObjectName("pageBodyText")
        body.setWordWrap(True)
        layout.addWidget(body)

        layout.addSpacing(16)
        troubleshooting = QLabel("Troubleshooting")
        troubleshooting.setObjectName("pageSubheadline")
        layout.addWidget(troubleshooting)

        self.diagnostics_button = create_styled_button("Diagnostics && Logs", "secondary")
        self.diagnostics_button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.diagnostics_button.clicked.connect(self._show_diagnostics)
        layout.addWidget(self.diagnostics_button)
        layout.addStretch()

        return page

    def _set_active_nav(self, name: str):
        """Toggle nav button state and set stacked widget page."""
        for title, button in self.nav_buttons.items():
            button.setChecked(title == name)

        if name == "Home":
            self.stack.setCurrentWidget(self.home_page)
        elif name == "Projects":
            self.stack.setCurrentWidget(self.projects_page)
            self._refresh_projects()
        elif name == "Doc":
            self.stack.setCurrentWidget(self.docs_page)

    def _show_home(self):
        """Navigate to home page."""
        self._set_active_nav("Home")

    def _show_projects(self):
        """Navigate to projects page."""
        self._set_active_nav("Projects")

    def _show_docs(self):
        """Navigate to docs page."""
        self._set_active_nav("Doc")

    def _refresh_projects(self):
        """Load registered projects and copied project folders, and render their cards."""
        project_rows = []
        summaries = self.project_controller.list_summaries()

        for summary in summaries:
            context = summary.context
            row = {
                "kind": CARD_UNREADABLE if summary.error else CARD_PROJECT,
                "name": context.name,
                "description": context.description,
                "load_cases": summary.load_cases,
                "stories": summary.stories,
                "error": summary.error,
                "created_at": context.created_at,
                "_formatted_created": self._format_date(context.created_at),
            }
            project_rows.append(row)

        candidates = self.project_controller.discover_folders()
        for candidate in candidates:
            project_rows.append(
                {
                    "kind": CARD_CANDIDATE,
                    "slug": candidate.slug,
                    "name": candidate.name or candidate.slug,
                    "description": candidate.description,
                    "error": candidate.reason,
                    "created_at": candidate.created_at,
                    "_formatted_created": self._format_date(candidate.created_at),
                }
            )
        registrable = sum(1 for candidate in candidates if candidate.registrable)
        self.register_all_button.setText(f"Register all ({registrable})")
        self.register_all_button.setVisible(registrable > 0)

        self.project_grid.set_projects(project_rows)

    def _register_project(self, slug: str) -> None:
        """Add one copied project folder to the list; its card becomes a project card."""
        try:
            self.project_controller.register(slug)
        except ValueError as exc:
            QMessageBox.warning(self, "Project Not Registered", str(exc))
        self._refresh_projects()

    def _register_all_projects(self) -> None:
        result = self.project_controller.register_all()
        if result.refused:
            details = "\n".join(f"• {slug}: {reason}" for slug, reason in result.refused.items())
            QMessageBox.warning(
                self,
                "Some Projects Not Registered",
                f"Registered {len(result.registered)} project folder(s). "
                f"These were not registered:\n\n{details}",
            )
        self._refresh_projects()

    def _remove_registration(self, project_name: str) -> None:
        """Drop an unreadable project from the list after confirmation; files are kept."""
        reply = QMessageBox.question(
            self,
            "Remove Registration",
            f"Remove '{project_name}' from the project list?\n\n"
            "Only the list entry is removed. The project folder and its files are not "
            "deleted; if the folder is restored, it shows again as a project to register.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        try:
            self.project_controller.remove_registration(project_name)
        except Exception as exc:
            QMessageBox.critical(self, "Registration Not Removed", str(exc))
        self._refresh_projects()

    def _open_project_detail(self, project_name: str):
        """Open project detail window (the window itself is the feedback)."""
        # If window already exists, bring it to front
        if project_name in self._project_windows:
            existing_window = self._project_windows[project_name]
            existing_window.raise_()
            existing_window.activateWindow()
            return

        context = self.project_controller.get_context(project_name)
        if not context:
            QMessageBox.warning(
                self, "Project Not Found", f"Could not find project: {project_name}"
            )
            return

        try:
            runtime = self.project_controller.build_runtime(context)
        except ValueError as exc:
            QMessageBox.critical(
                self,
                "Project Error",
                str(exc),
            )
            return

        detail_window = ProjectDetailWindow(runtime, self)
        self._project_windows[project_name] = detail_window

        # Remove from tracking when window closes
        detail_window.destroyed.connect(lambda: self._project_windows.pop(project_name, None))

        if is_dev_mode():
            detail_window.showMaximized()
        else:
            detail_window.show()

    def _delete_project(self, project_name: str):
        """Delete a project after confirmation."""
        # Show confirmation dialog
        reply = QMessageBox.question(
            self,
            "Delete Project",
            f"Are you sure you want to delete project '{project_name}'?\n\n"
            f"This will permanently delete all associated data including:\n"
            f"• Load cases\n"
            f"• Stories\n"
            f"• Drift data\n"
            f"• Acceleration data\n"
            f"• Force data\n"
            f"• Result sets and caches\n\n"
            f"This action cannot be undone.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )

        if reply != QMessageBox.StandardButton.Yes:
            return

        # Close project detail window if open to release database connection
        if project_name in self._project_windows:
            detail_window = self._project_windows[project_name]
            detail_window.close()
            # Remove from tracking immediately (don't wait for destroyed signal)
            self._project_windows.pop(project_name, None)

        # Delete the project
        try:
            success = self.project_controller.delete_project(project_name)
            if success:
                QMessageBox.information(
                    self,
                    "Project Deleted",
                    f"Project '{project_name}' has been successfully deleted.",
                )
                self._refresh_projects()
            else:
                QMessageBox.warning(
                    self, "Project Not Found", f"Could not find project: {project_name}"
                )
        except Exception as e:
            QMessageBox.critical(
                self,
                "Error Deleting Project",
                f"An error occurred while deleting the project:\n\n{str(e)}",
            )

    @staticmethod
    def _format_date(date_value) -> str:
        """Format datetime for display."""
        if isinstance(date_value, datetime):
            return date_value.strftime("%b %d, %Y")
        return "—"

    def _on_create_project(self):
        """Launch dialog to create a new project entry."""
        dialog = CreateProjectDialog(self)
        if not dialog.exec():
            return

        name, description = dialog.get_project_data()
        if not name:
            return

        # ensure_context returns an existing project of that name unchanged, so check first:
        # otherwise a taken name looks like a successful creation.
        if self.project_controller.get_context(name) is not None:
            QMessageBox.warning(
                self,
                "Project Exists",
                f"A project named '{name}' already exists. Nothing was created.",
            )
            return

        try:
            context = self.project_controller.ensure_context(name, description)
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Project Error",
                f"Could not create project:\n\n{exc}",
            )
            return

        self._refresh_projects()
        QMessageBox.information(self, "Project Created", f"Project '{context.name}' was created.")

    def _on_folder_import(self):
        """Handle folder import action."""
        from .dialogs.import_.folder_import_dialog import FolderImportDialog, show_import_outcome
        from .ui_helpers import show_dialog_with_blur

        dialog = FolderImportDialog(self)
        if show_dialog_with_blur(dialog, self) == QDialog.DialogCode.Accepted:
            project_name = dialog.get_project_name() or "Project"
            show_import_outcome(
                self,
                dialog.get_import_result(),
                dialog.get_result_set_name(),
                "Review the Projects page to explore the new results.",
            )

            self.current_project = project_name

            # Refresh projects view
            self._refresh_projects()

    def _on_import_project(self):
        """Handle project import from Excel file."""
        from PyQt6.QtWidgets import QFileDialog
        from pathlib import Path

        # Open file dialog to select Excel file
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Select Project Excel File", str(Path.home()), "Excel Files (*.xlsx)"
        )

        if not file_path:
            return

        # Show import dialog with preview
        from .dialogs.import_.import_project_dialog import ImportProjectDialog

        # The dialog confirms success ("Import Complete") or shows the failure itself
        dialog = ImportProjectDialog(Path(file_path), self)
        if dialog.exec():
            self._refresh_projects()


class CreateProjectDialog(QDialog):
    """Dialog for capturing new project details."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Create Project")
        self.setMinimumWidth(420)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)

        form_layout = QFormLayout()
        form_layout.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        form_layout.setFormAlignment(Qt.AlignmentFlag.AlignTop)

        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("e.g., Tower A Retrofit")
        form_layout.addRow("Project Name", self.name_edit)

        self.description_edit = QTextEdit()
        self.description_edit.setPlaceholderText("Optional description or notes")
        self.description_edit.setFixedHeight(120)
        form_layout.addRow("Description", self.description_edit)

        layout.addLayout(form_layout)

        # Footer convention: Cancel (secondary), then the primary action on the right
        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel_btn = create_styled_button("Cancel", "secondary")
        cancel_btn.clicked.connect(self.reject)
        buttons.addWidget(cancel_btn)
        create_btn = create_styled_button("Create Project", "primary")
        create_btn.setDefault(True)
        create_btn.clicked.connect(self._accept_if_valid)
        buttons.addWidget(create_btn)
        layout.addLayout(buttons)

    def _accept_if_valid(self):
        if not self.name_edit.text().strip():
            QMessageBox.warning(
                self,
                "Missing Name",
                "Enter a project name before continuing.",
            )
            return
        self.accept()

    def get_project_data(self):
        """Return (name, description) tuple."""
        name = self.name_edit.text().strip()
        description = self.description_edit.toPlainText().strip() or None
        return name, description
