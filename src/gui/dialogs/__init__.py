"""GUI Dialog package - Organized dialog windows by category."""

from .import_ import (  # Using import_ to avoid Python keyword conflict
    FolderImportDialog,
    ImportProjectDialog,
    PushoverImportDialog,
    PushoverGlobalImportDialog,
    TimeHistoryImportDialog,
)
from .comparison import ComparisonSetDialog
from .load_case import LoadCaseConflictDialog
from .settings import DiagnosticsDialog
from .manage_results_dialog import ManageResultsDialog
from .rename_dialog import RenameDialog

__all__ = [
    # Import dialogs
    "FolderImportDialog",
    "ImportProjectDialog",
    "PushoverImportDialog",
    "PushoverGlobalImportDialog",
    "TimeHistoryImportDialog",
    # Comparison dialogs
    "ComparisonSetDialog",
    # Load case dialogs
    "LoadCaseConflictDialog",
    # Settings dialogs
    "DiagnosticsDialog",
    # Management dialogs
    "ManageResultsDialog",
    "RenameDialog",
]
