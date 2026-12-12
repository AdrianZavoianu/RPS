"""Read-only import history of a result set (docs/PLAN-portable-data.md P6)."""

from __future__ import annotations

from datetime import timezone
from typing import List

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog,
    QHeaderView,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from gui.design_tokens import FormStyles, PALETTE
from gui.ui_helpers import create_styled_button
from services.data_access import ImportEventInfo, ResultSetHistory

OPERATION_LABELS = {
    "nltha_import": "NLTHA import",
    "time_history_import": "Time history import",
    "pushover_curve_import": "Pushover curves",
    "pushover_global_import": "Pushover global results",
    "pushover_element_import": "Pushover element results",
    "pushover_joint_import": "Pushover joint results",
    "package_restore": "Restored from result package",
}
COLUMNS = ("Recorded (local time)", "Import", "Outcome", "Source files", "Code", "Environment")


def summary_lines(history: ResultSetHistory) -> List[str]:
    """What the history does and does not say, in plain sentences."""
    if not history.events:
        lines = [
            "Not recorded. These results were imported before RPS recorded import "
            "provenance, so their source files and code version are unknown."
        ]
    else:
        count = len(history.events)
        lines = [
            f"{count} recorded import{'s' if count != 1 else ''}. Results imported before RPS "
            "recorded provenance, if any, are not listed."
        ]
        if history.mixed_code:
            lines.append("Mixed: these imports were written by different code or dependencies.")
        unverifiable = sum(1 for event in history.events if not event.verified_owner)
        if unverifiable:
            lines.append(
                f"{unverifiable} import{'s' if unverifiable != 1 else ''} could not be tied to "
                "this set's creation time."
            )
    if history.orphaned:
        lines.append(
            f"{history.orphaned} recorded import{'s' if history.orphaned != 1 else ''} under "
            f"this set's id {'belong' if history.orphaned != 1 else 'belongs'} to a deleted "
            "result set and "
            f"{'are' if history.orphaned != 1 else 'is'} not shown."
        )
    return lines


def code_text(event: ImportEventInfo) -> str:
    text = f"RPS {event.rps_version}"
    if event.code_commit is None:
        return text + ", commit unknown"
    text += f" @ {event.code_commit[:10]}"
    if event.code_dirty is None:
        return text + ", changes unknown"
    return text + (" + uncommitted changes" if event.code_dirty else "")


def environment_text(event: ImportEventInfo) -> str:
    if event.environment_verified is None:
        return f"Python {event.python_version}, not checked"
    if event.environment_verified:
        return f"Python {event.python_version}, matches lock"
    return f"Python {event.python_version}, differs from lock"


def event_row(event: ImportEventInfo) -> List[str]:
    recorded = event.recorded_at.replace(tzinfo=timezone.utc).astimezone()
    return [
        recorded.strftime("%Y-%m-%d %H:%M"),
        OPERATION_LABELS.get(event.operation, event.operation),
        event.outcome.capitalize(),
        ", ".join(source["name"] for source in event.sources) or "None",
        code_text(event),
        environment_text(event),
    ]


class ResultSetHistoryDialog(QDialog):
    def __init__(self, name: str, history: ResultSetHistory, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Import History: {name}")
        self.setModal(True)
        # Wide enough for a row of the table; one explanation needs less
        self.setMinimumSize(1200 if history.events else 560, 360 if history.events else 0)
        self.setStyleSheet(FormStyles.dialog() + FormStyles.table())

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(10)

        for line in summary_lines(history):
            label = QLabel(line)
            label.setObjectName("historySummary")
            label.setWordWrap(True)
            label.setStyleSheet(f"color: {PALETTE['text_secondary']};")
            layout.addWidget(label)

        self.table = QTableWidget(len(history.events), len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.table.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # read-only: no current-cell frame
        header = self.table.horizontalHeader()
        for column in range(len(COLUMNS)):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        header.setStretchLastSection(True)
        for row, event in enumerate(history.events):
            for column, text in enumerate(event_row(event)):
                item = QTableWidgetItem(text)
                item.setFlags(Qt.ItemFlag.ItemIsEnabled)
                if column == 3:
                    item.setToolTip(
                        "\n".join(f"{s['name']}  sha256 {s['sha256']}" for s in event.sources)
                    )
                if column == 4 and event.lock_sha256:
                    item.setToolTip(f"Pipfile.lock sha256 {event.lock_sha256}")
                self.table.setItem(row, column, item)
        self.table.setVisible(bool(history.events))
        layout.addWidget(self.table, 1)
        if not history.events:
            layout.addStretch()

        close = create_styled_button("Close", "secondary")
        close.clicked.connect(self.accept)
        layout.addWidget(close, 0, Qt.AlignmentFlag.AlignRight)
