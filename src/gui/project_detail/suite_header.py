"""SAS suite header (SAS DESIGN.md, "Suite header"): present only in a SAS project launch.

Hub calls run on the global thread pool; results return to the GUI thread by queued signals.
"""

from __future__ import annotations

from typing import Callable
import uuid

from PyQt6.QtCore import QObject, QPointF, QRectF, Qt, QThreadPool, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QColor, QDesktopServices, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PyQt6.QtGui import QPolygonF
from PyQt6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QScrollArea, QToolButton
from PyQt6.QtWidgets import QSizePolicy, QWidget

from gui.styles import COLORS
from rps_sas_hub import UNAVAILABLE

REFRESH_MS = 4000
ENTRIES_MAX_WIDTH = 420  # beyond this the entries scroll instead of crowding the header
WORDS = {
    "running": "Running",
    "stopped": "Stopped",
    "starting": "Starting",
    "needs-input": "Needs input",
    "failed": "Failed",
    "unknown": "Unknown",
}
OUTCOMES = {
    "url": "Opened in the browser",
    "focused": "Focused",
    "attention-requested": "Attention requested",
    "starting": "Starting",
}


def _closed(path: QPainterPath, *points) -> None:
    path.addPolygon(QPolygonF([QPointF(x, y) for x, y in points + points[:1]]))


def state_icon(state: str, color: str) -> QIcon:
    """The SAS application strip's state shapes on its 16-unit grid, 1.4-unit stroke."""
    path = QPainterPath()
    if state == "running":
        _closed(path, (4.5, 3), (12.5, 8), (4.5, 13))
    elif state == "stopped":
        path.addEllipse(QPointF(8, 8), 5, 5)
    elif state == "starting":
        _closed(path, (4, 3), (12, 3), (4, 13), (12, 13))
    elif state == "needs-input":
        _closed(path, (8, 1.5), (14.5, 8), (8, 14.5), (1.5, 8))
        path.moveTo(8, 5)
        path.lineTo(8, 8.5)
        path.addEllipse(QPointF(8, 11), 0.4, 0.4)
    elif state == "failed":
        path.addRect(QRectF(2.5, 2.5, 11, 11))
        path.moveTo(5.5, 5.5)
        path.lineTo(10.5, 10.5)
        path.moveTo(10.5, 5.5)
        path.lineTo(5.5, 10.5)
    else:
        path.moveTo(5.5, 6)
        path.cubicTo(5.5, 2.5, 10.5, 2.5, 10.5, 6)
        path.cubicTo(10.5, 8, 8, 8, 8, 10)
        path.addEllipse(QPointF(8, 12.8), 0.4, 0.4)
    pixmap = QPixmap(32, 32)
    pixmap.setDevicePixelRatio(2)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(color), 1.4)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.drawPath(path)
    painter.end()
    return QIcon(pixmap)


class _Results(QObject):
    members = pyqtSignal(object)
    activated = pyqtSignal(object)
    failed = pyqtSignal(str)


class SuiteHeader(QFrame):
    """The project's loaded apps in roster order; switching is one activation."""

    def __init__(self, client, parent=None):
        super().__init__(parent)
        self.setObjectName("suiteHeader")
        # Never wider than its entries: the project header's stretch takes the rest.
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)
        self.client = client
        self.members: dict | None = None
        self.entries: dict[str, QToolButton] = {}
        self._refreshing = False
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 0, 4, 0)
        layout.setSpacing(6)
        self.status = QLabel("Connecting to SAS")
        self.status.setObjectName("suiteStatus")
        self.status.setStyleSheet(f"color: {COLORS['muted']};")
        layout.addWidget(self.status)
        self.row = QWidget()
        self.row_layout = QHBoxLayout(self.row)
        self.row_layout.setContentsMargins(0, 0, 0, 0)
        self.row_layout.setSpacing(2)
        # Overflow scrolls; keyboard focus reveals the focused entry.
        self.scroll = QScrollArea()
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setWidgetResizable(True)
        self.scroll.setWidget(self.row)
        self.scroll.viewport().setAutoFillBackground(False)
        self.row.setAutoFillBackground(False)
        self.scroll.setStyleSheet("background: transparent;")
        layout.addWidget(self.scroll)
        self.setStyleSheet(f"""
            QToolButton#suiteEntry {{
                color: {COLORS['text']}; background: transparent; border: none;
                border-bottom: 2px solid transparent; padding: 2px 8px;
            }}
            QToolButton#suiteEntry:hover {{ color: {COLORS['accent']}; }}
            QToolButton#suiteEntry:focus {{ border: 1px solid {COLORS['accent']}; }}
            QToolButton#suiteEntry:checked {{
                color: {COLORS['accent']}; border-bottom: 2px solid {COLORS['accent']};
            }}
            QToolButton#suiteEntry:disabled {{ color: {COLORS['muted']}; }}
        """)
        self.results = _Results(self)
        self.results.members.connect(self._show_members)
        self.results.activated.connect(self._activated)
        self.results.failed.connect(self._unavailable)
        app = QApplication.instance()
        app.focusChanged.connect(self._reveal)
        app.applicationStateChanged.connect(self._app_state)
        self.timer = QTimer(self)
        self.timer.setInterval(REFRESH_MS)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        self._flash = QTimer(self)
        self._flash.setSingleShot(True)
        self._flash.setInterval(3000)
        self._flash.timeout.connect(lambda: self._say(""))
        QTimer.singleShot(0, self.refresh)

    def _submit(self, call: Callable[[], object], signal) -> None:
        results = self.results

        def run():
            try:
                value = call()
            except Exception as error:  # any failure means SAS is unavailable to this header
                text = str(error)
                results.failed.emit(
                    text if text.startswith(UNAVAILABLE) else f"{UNAVAILABLE}: {text}"
                )
            else:
                signal.emit(value)

        QThreadPool.globalInstance().start(run)

    def _app_state(self, state):
        if state == Qt.ApplicationState.ApplicationActive:
            self.refresh()

    def refresh(self):
        if self._refreshing:
            return
        self._refreshing = True
        self._submit(self.client.members, self.results.members)

    def _say(self, text: str, detail: str = "") -> None:
        self.status.setText(text)
        self.status.setToolTip(detail)
        self.status.setAccessibleName(f"{text} {detail}".strip())
        self.status.setVisible(bool(text))

    def _show_members(self, members: dict) -> None:
        self._refreshing = False
        self.members = members
        ids = [member["member_id"] for member in members["members"]]
        if ids != list(self.entries):
            for entry in self.entries.values():
                entry.deleteLater()
            self.entries = {}
            for member_id in ids:
                entry = QToolButton(self.row)
                entry.setObjectName("suiteEntry")
                entry.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
                entry.setCursor(Qt.CursorShape.PointingHandCursor)
                entry.clicked.connect(lambda _=False, m=member_id: self.activate(m))
                self.row_layout.addWidget(entry)
                self.entries[member_id] = entry
        for member in members["members"]:
            entry, word = self.entries[member["member_id"]], WORDS[member["state"]]
            current = member["current"]
            entry.setText(f"{member['app'].upper()}  {word}")
            entry.setIcon(state_icon(member["state"], COLORS["muted"]))
            entry.setToolTip(member["reason"] or "")
            entry.setAccessibleName(
                f"{member['app'].upper()}, {word}" + (", current application" if current else "")
            )
            entry.setAccessibleDescription(member["reason"] or "")
            # The current app is marked and is not a link.
            entry.setCheckable(current)
            entry.setChecked(current)
            entry.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, current)
            entry.setFocusPolicy(Qt.FocusPolicy.NoFocus if current else Qt.FocusPolicy.StrongFocus)
            entry.setEnabled(True)
        width = self.row.sizeHint().width()
        self.scroll.setMaximumWidth(width)
        self.scroll.setMinimumWidth(min(width, ENTRIES_MAX_WIDTH))
        if not self._flash.isActive():
            self._say("")

    def _unavailable(self, reason: str) -> None:
        self._refreshing = False
        for entry in self.entries.values():
            entry.setEnabled(False)
        self._say(UNAVAILABLE, reason)

    def activate(self, member_id: str) -> None:
        if self.members is None:
            return
        client, revision = self.client, self.members["roster_revision"]
        command = uuid.uuid4().hex
        self._submit(lambda: client.activate(member_id, revision, command), self.results.activated)

    def _activated(self, activation: dict) -> None:
        if activation["outcome"] == "url":
            QDesktopServices.openUrl(QUrl(activation["url"]))
        self._say(OUTCOMES[activation["outcome"]], activation["reason"] or "")
        self._flash.start()
        self.refresh()

    def _reveal(self, _old, now):
        if now is not None and self.row.isAncestorOf(now):
            self.scroll.ensureWidgetVisible(now, 8, 0)
