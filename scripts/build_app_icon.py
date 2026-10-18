"""Package the existing RPS brand mask as a multi-resolution Windows icon.

Run with: pipenv run python scripts/build_app_icon.py
Uses Qt's PNG encoder; Pillow is not a build or runtime requirement.
"""

from pathlib import Path
import struct

from PyQt6.QtCore import QBuffer, QIODevice, Qt
from PyQt6.QtGui import QColor, QImage, QPainter


def build_icon(source: Path, destination: Path) -> None:
    image = QImage(str(source))
    if image.isNull():
        raise ValueError(f"Cannot read brand mask: {source}")
    # The same established teal treatment used in the project header. Preserve
    # the original alpha silhouette; do not invent another packaging logo.
    image = image.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    painter = QPainter(image)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    painter.fillRect(image.rect(), QColor("#5a9daa"))
    painter.end()
    sizes = (16, 24, 32, 48, 64, 128, 256)
    entries, payloads = [], []
    offset = 6 + 16 * len(sizes)
    for size in sizes:
        scaled = image.scaled(
            size,
            size,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        if not scaled.save(buffer, "PNG"):
            raise RuntimeError(f"Could not encode {size}px brand image")
        png = bytes(buffer.data())
        entries.append(
            struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(png), offset)
        )
        payloads.append(png)
        offset += len(png)
    destination.write_bytes(struct.pack("<HHH", 0, 1, len(sizes)) + b"".join(entries + payloads))


if __name__ == "__main__":
    icons = Path(__file__).resolve().parents[1] / "resources" / "icons"
    build_icon(icons / "RPS_icon.png", icons / "RPS.ico")
    print(f"Wrote {icons / 'RPS.ico'} (16–256px)")
