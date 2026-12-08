"""Report drawer contract: the painter calls of the beam and column rotation sections.

Pinned before R18 merges the beam and column drawers within each stack. The preview stack
draws a section through ``ReportPageBuilder`` (table renderer plus plot renderer), the PDF stack
through ``PushoverSectionDrawer``; both are recorded with a fake painter. The drawers place
everything with fixed arithmetic and never ask for font metrics, so the recorded calls do not
depend on the installed fonts. ``python -m tests.gui.test_report_drawers_contract`` regenerates
the golden file; only do so for an intended change. GUI modules are imported inside functions,
after qt_app exists.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pandas as pd

GOLDEN = Path(__file__).with_name("golden") / "report_drawers_contract.json"

# The PDF generator renders at 300 dpi
PDF_MM_TO_PX = 300 / 25.4


class RecordingPainter:
    """Stands in for QPainter and records each call with comparable arguments."""

    def __init__(self) -> None:
        self.calls: list = []

    def record(self, name: str, *args) -> None:
        self.calls.append([name, *[_plain(arg) for arg in args]])

    def __getattr__(self, name: str):
        if name not in _PAINTER_METHODS:
            raise AttributeError(f"RecordingPainter does not implement {name}")
        return lambda *args: self.record(name, *args)


_PAINTER_METHODS = {
    "drawEllipse",
    "drawLine",
    "drawRect",
    "drawText",
    "fillRect",
    "restore",
    "rotate",
    "save",
    "setBrush",
    "setFont",
    "setPen",
    "translate",
}


def _plain(value):
    from PyQt6.QtGui import QColor, QFont, QPen

    if isinstance(value, QPen):
        return ["pen", _plain(value.color()), value.widthF(), value.style().value]
    if isinstance(value, QColor):
        return value.name(QColor.NameFormat.HexArgb)
    if isinstance(value, QFont):
        return ["font", value.family(), value.pointSizeF(), value.weight(), value.italic()]
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return value
    if isinstance(value, int):
        return int(value)
    if isinstance(value, float):
        return round(float(value), 6)
    if hasattr(value, "value"):  # Qt enums and flags
        return value.value
    if hasattr(value, "item"):  # numpy scalars
        return _plain(value.item())
    raise TypeError(f"Unrecorded painter argument {value!r}")


# (story name, story order) from bottom to top
_STORIES = [("Base", 0), ("L01", 1), ("L02", 2), ("Roof", 3)]
_LONG_STORIES = [("Basement Level 2", 0), ("Mezzanine Floor", 1), ("Roof Terrace", 2)]


def _plot_data(stories, values):
    return [(name, order, value) for (name, order), value in zip(stories * 3, values)]


def _top_10(kind: str, load_cases, rows: int, summary=("Avg", "Max", "Min"), long_names=False):
    name_col, tag_col, tags = (
        ("Frame/Wall", "Hinge", ["P1", "P2"]) if kind == "beam" else ("Column", "Dir", ["R2", "R3"])
    )
    records = []
    for i in range(rows):
        base = f"Element-{i:02d}-long-name" if long_names else f"E{i}"
        story = _LONG_STORIES[i % 3][0] if long_names else _STORIES[i % 4][0]
        row = {name_col: base, "Story": story, tag_col: tags[i % 2]}
        for j, lc in enumerate(load_cases):
            row[lc] = None if (i, j) == (2, 1) else round(0.1 * (i + 1) * (-1) ** j + 0.03 * j, 4)
        records.append(row)
    df = pd.DataFrame(records, columns=[name_col, "Story", tag_col, *load_cases])
    numeric = df[list(load_cases)].abs()
    if "Avg" in summary:
        df["Avg"] = numeric.mean(axis=1)
    if "Max" in summary:
        df["Max"] = numeric.max(axis=1)
    if "Min" in summary:
        df["Min"] = numeric.min(axis=1)
    return df


def _cases(kind: str) -> dict:
    lcs = ["TH01", "TH02", "TH03-long-case"]
    values = [0.42, -0.31, 1.25, -2.4, 0.05, -0.6, 0.9, -1.1, 0.0, 0.33, -0.02, 2.75]
    return {
        "typical": {
            "top_10": _top_10(kind, lcs, 12),
            "load_cases": lcs,
            "stories": ["Roof", "L02", "L01", "Base"],
            "plot_data_max": _plot_data(_STORIES, values[:8]),
            "plot_data_min": _plot_data(_STORIES, [-v for v in values[4:]]),
        },
        "single_series": {
            "top_10": _top_10(kind, ["PUSH_X+"], 3, summary=("Max", "Min")),
            "load_cases": ["PUSH_X+"],
            "stories": [],
            "plot_data_max": _plot_data(_STORIES, values[:4]),
            "plot_data_min": [],
        },
        "long_names": {
            "top_10": _top_10(kind, lcs[:2], 5, long_names=True),
            "load_cases": lcs[:2],
            "stories": [],
            "plot_data_max": _plot_data(_LONG_STORIES, values[:6]),
            "plot_data_min": _plot_data(_LONG_STORIES, values[6:9]),
        },
        "stories_without_data": {
            "top_10": _top_10(kind, lcs[:1], 2),
            "load_cases": lcs[:1],
            "stories": ["Other"],
            "plot_data_max": _plot_data(_STORIES, values[:2]),
            "plot_data_min": [],
        },
        "empty": {
            "top_10": _top_10(kind, lcs, 0),
            "load_cases": lcs,
            "stories": [],
            "plot_data_max": [],
            "plot_data_min": [],
        },
    }


def _section(element_data: dict) -> SimpleNamespace:
    return SimpleNamespace(element_data=element_data)


def _record_preview(kind: str, element_data: dict) -> list:
    from gui.reporting.report_header_footer import ReportHeaderFooter
    from gui.reporting.report_page_builder import ReportPageBuilder
    from gui.reporting.report_plot_renderer import ReportPlotRenderer
    from gui.reporting.report_table_renderer import ReportTableRenderer

    builder = ReportPageBuilder(ReportHeaderFooter(), ReportTableRenderer(), ReportPlotRenderer())
    painter = RecordingPainter()
    builder._draw_rotations_section(kind, painter, 20, 40, 485, 330, _section(element_data))
    return painter.calls


def _record_pdf(kind: str, element_data: dict) -> list:
    from gui.reporting.pdf_section_drawers import PushoverSectionDrawer

    painter = RecordingPainter()
    drawer = PushoverSectionDrawer(
        lambda p, x, y, w, h, title: p.record("placeholder", x, y, w, h, title)
    )
    drawer._draw_rotations_section(
        kind, painter, 120, 300, 2200, 1600, _section(element_data), PDF_MM_TO_PX
    )
    return painter.calls


def _record_generic_element_plot(element_data: dict) -> list:
    from gui.reporting.report_plot_renderer import ReportPlotRenderer

    painter = RecordingPainter()
    ReportPlotRenderer().draw_generic_element_plot(
        painter,
        10,
        10,
        400,
        200,
        element_data["plot_data_max"],
        element_data["plot_data_min"],
        element_data["stories"],
        "Axial [kN]",
    )
    return painter.calls


def build_all() -> dict:
    contract = {}
    for kind in ("beam", "column"):
        for case, element_data in _cases(kind).items():
            contract[f"preview/{kind}/{case}"] = _record_preview(kind, element_data)
            contract[f"pdf/{kind}/{case}"] = _record_pdf(kind, element_data)
    contract["preview/generic_element_plot/typical"] = _record_generic_element_plot(
        _cases("beam")["typical"]
    )
    return contract


def test_report_drawers_match_the_contract(qt_app):
    expected = json.loads(GOLDEN.read_text(encoding="utf-8"))
    actual = json.loads(json.dumps(build_all()))
    assert sorted(actual) == sorted(expected)
    for key in expected:
        assert actual[key] == expected[key], key


def test_the_cases_reach_the_drawing_they_name(qt_app):
    """Guards the golden against a degenerate case, such as a plot skipped for lack of room."""
    contract = build_all()
    for stack in ("preview", "pdf"):
        for kind, header in (("beam", "Beam"), ("column", "Column")):
            data = _cases(kind)

            typical = contract[f"{stack}/{kind}/typical"]
            points = len(data["typical"]["plot_data_max"]) + len(data["typical"]["plot_data_min"])
            assert sum(call[0] == "drawEllipse" for call in typical) == points
            assert any(call[0] == "drawText" and call[-1] == header for call in typical)
            assert any(call[-1] == f"{header} Rotation [%]" for call in typical)

            single = contract[f"{stack}/{kind}/single_series"]
            assert sum(call[0] == "drawEllipse" for call in single) == 4

            unmatched = contract[f"{stack}/{kind}/stories_without_data"]
            assert any("No rotation values" in str(call[-1]) for call in unmatched)

            empty = contract[f"{stack}/{kind}/empty"]
            assert any(f"No {kind} data" in str(call[-1]) for call in empty)
            assert not any(call[-1] == header for call in empty)


def _table_texts(calls: list) -> list:
    """(x, y, text) of every table cell: drawText calls with a rectangle and a string."""
    return [(c[1], c[2], c[6]) for c in calls if c[0] == "drawText" and len(c) == 7]


def test_table_headers_sit_over_their_columns(qt_app):
    """Each header label starts where the first row's cell in that column starts."""
    lcs = ["TH01", "TH02", "TH03"]
    for kind in ("beam", "column"):
        element_data = {
            "top_10": _top_10(kind, lcs, 1),
            "load_cases": lcs,
            "stories": [],
            "plot_data_max": [],
            "plot_data_min": [],
        }
        for stack, record in (("preview", _record_preview), ("pdf", _record_pdf)):
            texts = _table_texts(record(kind, element_data))
            header_y = texts[0][1]
            header = [(x, text) for x, y, text in texts if y == header_y]
            row = [(x, text) for x, y, text in texts if y != header_y][: len(header)]
            assert [text for _, text in header][3:] == ["TH01", "TH02", "TH03", "Avg", "Max", "Min"]
            assert [x for x, _ in header] == [x for x, _ in row], f"{stack}/{kind}"


def test_preview_sections_dispatch_by_result_type(qt_app):
    """The page builder sends rotation sections to the beam or column drawing by result type."""
    from gui.reporting.report_header_footer import ReportHeaderFooter
    from gui.reporting.report_page_builder import ReportPageBuilder
    from gui.reporting.report_plot_renderer import ReportPlotRenderer
    from gui.reporting.report_table_renderer import ReportTableRenderer

    builder = ReportPageBuilder(ReportHeaderFooter(), ReportTableRenderer(), ReportPlotRenderer())
    for result_type, header in (("BeamRotations", "Beam"), ("ColumnRotations", "Column")):
        kind = header.lower()
        section = SimpleNamespace(
            title=result_type,
            category="Element",
            result_type=result_type,
            element_data=_cases(kind)["typical"],
        )
        painter = RecordingPainter()
        builder._draw_section(painter, 20, 40, 485, 360, section)
        texts = [call[-1] for call in painter.calls if call[0] == "drawText"]
        assert header in texts
        assert f"{header} Rotation [%]" in texts


if __name__ == "__main__":
    from PyQt6.QtWidgets import QApplication

    _app = QApplication(sys.argv[:1])
    GOLDEN.parent.mkdir(exist_ok=True)
    golden = build_all()
    GOLDEN.write_text(
        "{\n"
        + ",\n".join(
            f" {json.dumps(key)}: [\n"
            + ",\n".join(f"  {json.dumps(call)}" for call in golden[key])
            + "\n ]"
            for key in sorted(golden)
        )
        + "\n}\n",
        encoding="utf-8",
    )
    print(f"wrote {GOLDEN}")
