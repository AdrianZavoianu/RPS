"""Non-interactive icon slots painted through QIcon at the widget's actual DPR."""

from PyQt6.QtGui import QIcon, QPainter
from PyQt6.QtWidgets import QWidget


class IconWidget(QWidget):
    """A label-like icon slot; carries no click, inclusion or disclosure behavior."""

    def __init__(self, icon: QIcon, size: int = 20, *, accessible_name: str = "", parent=None):
        super().__init__(parent)
        self._icon = icon
        self.setFixedSize(size, size)
        self.setAccessibleName(accessible_name)
        self.setStyleSheet("border: none; background: transparent;")

    def paintEvent(self, event):
        painter = QPainter(self)
        mode = QIcon.Mode.Normal if self.isEnabled() else QIcon.Mode.Disabled
        self._icon.paint(painter, self.rect(), mode=mode)
        painter.end()
