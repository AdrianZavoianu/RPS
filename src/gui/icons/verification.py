"""Database-free rendering diagnostic, also executable inside a frozen build."""

from __future__ import annotations

import json
import math
from pathlib import Path
import sys

from PyQt6.QtCore import PYQT_VERSION_STR, QT_VERSION_STR, QSize, Qt
from PyQt6.QtGui import QColor, QFont, QIcon, QImage, QPainter
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .qt_adapter import get_icon
from .registry import default_registry, resource_directory


def _save(image: QImage, path: Path) -> None:
    if not image.save(str(path)):
        raise OSError(f"Could not save icon verification image: {path}")


def verify_runtime(output: Path) -> dict:
    """Render every asset and native mark; never open or initialize a database.

    Requested DPR renders exercise the engine, not physical monitor transfers.
    The output describes these limits so a source run cannot masquerade as a
    packaged Windows or interactive application check.
    """
    from gui.icon_utils import get_app_icon
    from gui.styles import get_stylesheet

    app = QApplication.instance()
    if app is None:
        raise RuntimeError("Icon verification needs a QApplication")
    output.mkdir(parents=True, exist_ok=True)
    app.setStyleSheet(get_stylesheet())
    registry = default_registry()
    names = list(registry)
    report = {
        "frozen": bool(getattr(sys, "frozen", False)),
        "resource_directory": str(resource_directory()),
        "pyqt": PYQT_VERSION_STR,
        "qt": QT_VERSION_STR,
        "platform": app.platformName(),
        "screen_dpr": app.primaryScreen().devicePixelRatio(),
        "assets": len(names),
        "renders": 0,
        "failures": [],
        "limits": "Requested DPR renders and widget fixtures; no physical monitor transfer or engineering data validation.",
    }
    modes = (QIcon.Mode.Normal, QIcon.Mode.Active, QIcon.Mode.Selected, QIcon.Mode.Disabled)
    states = (QIcon.State.Off, QIcon.State.On)
    for dpr in (1, 1.25, 1.5, 2):
        for page, start in enumerate(range(0, len(names), 6), 1):
            rows = [
                (name, mode, state)
                for name in names[start : start + 6]
                for state in states
                for mode in modes
            ]
            sheet = QImage(860, 64 + 30 * len(rows), QImage.Format.Format_ARGB32_Premultiplied)
            sheet.fill(QColor("#0a0c10"))
            painter = QPainter(sheet)
            painter.setFont(QFont("Segoe UI", 9))
            painter.setPen(QColor("#d1d5db"))
            painter.drawText(
                16, 28, f"RPS icons / requested DPR {dpr} / page {page} / 16, 18, 20, 24 logical px"
            )
            for index, (name, mode, state) in enumerate(rows):
                icon = get_icon(name, strict=True)
                y = 48 + 30 * index
                painter.drawText(16, y + 20, f"{name}  {mode.name}/{state.name}")
                for column, size in enumerate((16, 18, 20, 24)):
                    pixmap = icon.pixmap(QSize(size, size), dpr, mode, state)
                    image = pixmap.toImage()
                    if (
                        pixmap.isNull()
                        or pixmap.width() != math.ceil(size * dpr)
                        or pixmap.height() != math.ceil(size * dpr)
                        or not any(
                            image.pixelColor(x, y).alpha()
                            for y in range(image.height())
                            for x in range(image.width())
                        )
                    ):
                        report["failures"].append(f"{name}/{size}/{dpr}/{mode.name}/{state.name}")
                    report["renders"] += 1
                    painter.drawPixmap(510 + column * 80, y, pixmap)
            painter.end()
            _save(sheet, output / f"states-dpr-{dpr}-page-{page}.png")

    overview = QImage(
        1230, 80 + math.ceil(len(names) / 3) * 65, QImage.Format.Format_ARGB32_Premultiplied
    )
    overview.fill(QColor("#0a0c10"))
    painter = QPainter(overview)
    painter.setPen(QColor("#d1d5db"))
    painter.setFont(QFont("Segoe UI", 10))
    painter.drawText(20, 30, "RPS native SVG catalogue — 16px / 24px / 2× display scale")
    for index, name in enumerate(names):
        x, y = 20 + index % 3 * 410, 65 + index // 3 * 65
        icon = get_icon(name, strict=True)
        painter.drawPixmap(x, y, icon.pixmap(QSize(16, 16), 1.0))
        painter.drawPixmap(x + 30, y - 4, icon.pixmap(QSize(24, 24), 1.0))
        painter.drawPixmap(x + 66, y - 4, icon.pixmap(QSize(24, 24), 2.0))
        painter.drawText(x, y + 38, name)
    painter.end()
    _save(overview, output / "catalogue.png")

    fixture = QWidget()
    fixture.setWindowIcon(get_app_icon())
    layout = QVBoxLayout(fixture)
    layout.addWidget(QLabel("Native Qt marks / semantic icons / isolated rendering fixture"))
    tree = QTreeWidget()
    tree.setHeaderHidden(True)
    tree.setIconSize(QSize(16, 16))
    for name in ("result.story-drift", "result.soil-pressure", "result.joint-reaction"):
        parent = QTreeWidgetItem(tree, [name])
        parent.setIcon(0, get_icon(name))
        QTreeWidgetItem(parent, ["Quantity label retained separately from disclosure"])
    tree.topLevelItem(0).setExpanded(True)
    layout.addWidget(tree)
    row = QHBoxLayout()
    for state in (Qt.CheckState.Unchecked, Qt.CheckState.Checked, Qt.CheckState.PartiallyChecked):
        checkbox = QCheckBox(state.name)
        checkbox.setTristate(True)
        checkbox.setCheckState(state)
        row.addWidget(checkbox)
    layout.addLayout(row)
    combo = QComboBox()
    combo.addItems(["Native SVG dropdown", "Second option"])
    layout.addWidget(combo)
    row = QHBoxLayout()
    for name, text in (
        ("core.play", "Play"),
        ("core.pause", "Pause"),
        ("core.rate-slower", "Slower"),
        ("core.rate-faster", "Faster"),
    ):
        button = QPushButton(text)
        button.setIcon(get_icon(name))
        row.addWidget(button)
    layout.addLayout(row)
    fixture.resize(760, 420)
    fixture.show()
    app.processEvents()
    _save(fixture.grab().toImage(), output / "native-marks.png")
    brand = get_app_icon()
    report["brand_sizes"] = sorted(size.width() for size in brand.availableSizes())
    if report["brand_sizes"] != [16, 24, 32, 48, 64, 128, 256]:
        report["failures"].append("Application ICO resolution inventory")
    _save(brand.pixmap(64, 64).toImage(), output / "brand.png")
    fixture.close()
    (output / "verification.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if report["failures"]:
        raise RuntimeError(f"Icon verification failed; see {output / 'verification.json'}")
    return report
