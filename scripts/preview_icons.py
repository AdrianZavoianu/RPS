"""Render registered runtime icons and isolated RPS widgets without opening a DB.

Usage: pipenv run python scripts/preview_icons.py --out ../RPS_Data/input/icon-review/runtime
These are Qt widget fixtures, not a packaged-application or physical-monitor test.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from PyQt6.QtCore import PYQT_VERSION_STR, QT_VERSION_STR
from PyQt6.QtGui import QFont, QFontDatabase, QImage
from PyQt6.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget

from gui.icons.verification import verify_runtime
from gui.maxmin_drifts_widget import MaxMinDriftsWidget
from gui.project_grid_widget import ProjectGridWidget
from gui.styles import DARK_THEME_STYLESHEET


def save_image(image: QImage, path: Path) -> None:
    if not image.save(str(path)):
        raise RuntimeError(f"Could not save {path}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    app = QApplication([])
    # Windows' offscreen Qt platform may not enumerate system fonts. Register
    # the existing font for this preview process only; never alter system fonts.
    font_path = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / "segoeui.ttf"
    if font_path.exists():
        if QFontDatabase.addApplicationFont(str(font_path)) < 0:
            raise RuntimeError("Could not load Segoe UI for offscreen previews")
        app.setFont(QFont("Segoe UI", 10))
    app.setStyleSheet(DARK_THEME_STYLESHEET)
    verify_runtime(args.out)

    widget = QWidget()
    layout = QVBoxLayout(widget)
    layout.addWidget(QLabel("RPS widget fixtures — synthetic project card; empty result tabs"))
    grid = ProjectGridWidget(lambda name: None, lambda name: None)
    grid.set_projects([{"name": "Icon verification fixture", "created_at": None}])
    layout.addWidget(grid)
    result = MaxMinDriftsWidget()
    layout.addWidget(result)
    widget.resize(900, 560)
    widget.show()
    app.processEvents()
    save_image(widget.grab().toImage(), args.out / "widgets-plots.png")
    result.tabs.setCurrentIndex(1)
    app.processEvents()
    save_image(widget.grab().toImage(), args.out / "widgets-tables.png")
    widget.close()
    print(
        f"PyQt {PYQT_VERSION_STR}; Qt {QT_VERSION_STR}; offscreen matrix and widget fixtures: {args.out}"
    )


if __name__ == "__main__":
    main()
