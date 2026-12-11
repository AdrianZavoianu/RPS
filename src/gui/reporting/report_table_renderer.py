"""Table rendering logic for report preview pages."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPainter, QColor, QFont, QPen

from .constants import PRINT_COLORS, ROTATION_KINDS

# Width and character limit of the hinge (beam) or direction (column) column
_PREVIEW_TAG_LAYOUT = {"beam": (28, 4), "column": (22, 3)}

# A global table prints at most this many stories and load cases; its plot shows every story
MAX_TABLE_STORIES = 20
MAX_TABLE_LOAD_CASES = 11
TABLE_NOTE_H = 12  # preview height of the line that says what a table leaves out
_NOT_LOAD_CASES = {"Story", "Avg", "Max", "Min", "Average", "Maximum", "Minimum"}


@dataclass(frozen=True)
class GlobalTableLayout:
    """What a global table prints, in the preview and the PDF alike."""

    rows: list[int]  # row positions in the dataset, in its (building) order
    load_cases: list[str]
    summary: list[str]
    note: str  # what the table leaves out; empty when it prints everything


def global_table_layout(df: pd.DataFrame, is_pushover: bool) -> GlobalTableLayout:
    """The rows and columns a global table prints, and a note on what it leaves out.

    A table that cannot print every story keeps those with the largest absolute value in any
    load case, so the governing stories stay in the table wherever they are in the building
    (the base for story shears, the roof for displacements); the plot still shows every story.
    Load cases past the limit are left out in column order; the summary columns are computed
    from all of them.
    """
    summary_names = {"Max", "Min"} if is_pushover else {"Avg", "Max", "Min"}
    summary = [c for c in df.columns if c in summary_names]
    load_cases = [c for c in df.columns if c not in _NOT_LOAD_CASES]

    rows = list(range(len(df)))
    notes = []
    if len(rows) > MAX_TABLE_STORIES:
        peaks = df[load_cases].apply(pd.to_numeric, errors="coerce").abs().max(axis=1)
        peaks = peaks.reset_index(drop=True).fillna(float("-inf"))
        kept = set(peaks.sort_values(ascending=False, kind="stable").index[:MAX_TABLE_STORIES])
        rows = [row for row in rows if row in kept]
        notes.append(f"{MAX_TABLE_STORIES} of {len(df)} stories shown (largest values)")
    if len(load_cases) > MAX_TABLE_LOAD_CASES:
        cover = f" ({'/'.join(summary)} cover all)" if summary else ""
        notes.append(f"{MAX_TABLE_LOAD_CASES} of {len(load_cases)} load cases shown{cover}")
    return GlobalTableLayout(rows, load_cases[:MAX_TABLE_LOAD_CASES], summary, "; ".join(notes))


def joint_row_label(df, row_i: int, max_chars: int = 8) -> str:
    """Row label for joint tables: shell object, or "<story>-<label>" for story-scoped joints."""
    if "Shell Object" in df.columns:
        return str(df["Shell Object"].iloc[row_i])[:max_chars]
    if "Label" in df.columns:
        label = str(df["Label"].iloc[row_i])
        story = str(df["Story"].iloc[row_i]) if "Story" in df.columns else ""
        return (f"{story}-{label}" if story else label)[:max_chars]
    return ""


class ReportTableRenderer:
    """Renders tables for report preview sections."""

    def draw_table(
        self, painter: QPainter, x: int, y: int, width: int, dataset, is_pushover: bool = False
    ) -> int:
        """Draw table, return height used."""
        df = dataset.data
        decimals = dataset.config.decimal_places

        row_h = 14
        header_h = 16
        layout = global_table_layout(df, is_pushover)
        max_rows = len(layout.rows)
        data_cols = layout.load_cases + layout.summary

        if not data_cols:
            return 0

        # Column widths
        story_w = 45
        col_w = (width - story_w) // len(data_cols)

        # Header
        painter.fillRect(x, y, width, header_h, QColor(PRINT_COLORS["header_bg"]))
        painter.setPen(QColor(PRINT_COLORS["text"]))
        painter.setFont(QFont("Segoe UI", 6, QFont.Weight.DemiBold))

        painter.drawText(x, y, story_w, header_h, Qt.AlignmentFlag.AlignCenter, "Story")
        for i, col in enumerate(data_cols):
            cx = x + story_w + i * col_w
            label = str(col)[:6]
            painter.drawText(cx, y, col_w, header_h, Qt.AlignmentFlag.AlignCenter, label)

        # Rows
        painter.setFont(QFont("Segoe UI", 6))
        for row_i, df_row in enumerate(layout.rows):
            ry = y + header_h + row_i * row_h

            if row_i % 2 == 1:
                painter.fillRect(x, ry, width, row_h, QColor(PRINT_COLORS["row_alt"]))

            # Story
            story = (
                str(df["Story"].iloc[df_row])[:8]
                if "Story" in df.columns
                else str(df.index[df_row])[:8]
            )
            painter.setPen(QColor(PRINT_COLORS["text"]))
            painter.drawText(x, ry, story_w, row_h, Qt.AlignmentFlag.AlignCenter, story)

            # Values
            for col_i, col in enumerate(data_cols):
                cx = x + story_w + col_i * col_w
                val = df[col].iloc[df_row]
                if pd.isna(val):
                    txt = "-"
                elif isinstance(val, (int, float)):
                    txt = f"{val:.{decimals}f}"
                else:
                    txt = str(val)[:6]
                painter.drawText(cx, ry, col_w, row_h, Qt.AlignmentFlag.AlignCenter, txt)

        # Border and grid
        total_h = header_h + max_rows * row_h
        painter.setPen(QPen(QColor(PRINT_COLORS["border"]), 1))
        painter.drawRect(x, y, width, total_h)
        painter.drawLine(x + story_w, y, x + story_w, y + total_h)
        for i in range(1, len(data_cols)):
            lx = x + story_w + i * col_w
            painter.drawLine(lx, y, lx, y + total_h)
        for i in range(max_rows + 1):
            ly = y + header_h + i * row_h
            painter.drawLine(x, ly, x + width, ly)

        if layout.note:
            painter.setPen(QColor(PRINT_COLORS["text_muted"]))
            painter.setFont(QFont("Segoe UI", 5))
            painter.drawText(
                x,
                y + total_h + 2,
                width,
                TABLE_NOTE_H - 2,
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                layout.note,
            )
            total_h += TABLE_NOTE_H

        return total_h

    def draw_rotations_table(
        self,
        kind: str,
        painter: QPainter,
        x: int,
        y: int,
        width: int,
        df,
        load_cases: list,
        decimals: int,
    ) -> int:
        """Draw a beam or column rotations table: the top 10 elements by absolute average.

        Returns height used.
        """
        row_h = 14
        header_h = 16
        max_rows = min(len(df), 10)

        if max_rows == 0:
            return 0

        # Columns: element | Story | hinge or direction | ALL Load Cases | Avg | Max | Min
        spec = ROTATION_KINDS[kind]
        displayed_load_cases = load_cases
        num_load_cases = len(displayed_load_cases)

        # Determine which summary columns are present
        summary_cols = [c for c in ["Avg", "Max", "Min"] if c in df.columns]
        num_summary = len(summary_cols)

        # Calculate column widths to fit within available width
        name_w = 36
        story_w = 36
        tag_w, tag_chars = _PREVIEW_TAG_LAYOUT[kind]
        summary_w = 30  # For Avg, Max, Min columns

        # Calculate load case column width - ensure everything fits within width
        fixed_cols_w = name_w + story_w + tag_w + (summary_w * num_summary)
        remaining_w = width - fixed_cols_w
        lc_w = max(24, remaining_w // num_load_cases) if num_load_cases > 0 else 24

        # Recalculate actual table width used
        actual_table_w = fixed_cols_w + (lc_w * num_load_cases)

        # Header
        painter.fillRect(x, y, width, header_h, QColor(PRINT_COLORS["header_bg"]))
        painter.setPen(QColor(PRINT_COLORS["text"]))
        painter.setFont(QFont("Segoe UI", 5, QFont.Weight.DemiBold))

        cx = x
        painter.drawText(cx, y, name_w, header_h, Qt.AlignmentFlag.AlignCenter, spec.header)
        cx += name_w
        painter.drawText(cx, y, story_w, header_h, Qt.AlignmentFlag.AlignCenter, "Story")
        cx += story_w
        painter.drawText(cx, y, tag_w, header_h, Qt.AlignmentFlag.AlignCenter, spec.tag_column)
        cx += tag_w
        for lc in displayed_load_cases:
            label = str(lc)[:4]  # Truncate to 4 chars
            painter.drawText(cx, y, lc_w, header_h, Qt.AlignmentFlag.AlignCenter, label)
            cx += lc_w

        # Draw dynamic summary columns
        for col in summary_cols:
            painter.drawText(cx, y, summary_w, header_h, Qt.AlignmentFlag.AlignCenter, col)
            cx += summary_w

        # Rows
        painter.setFont(QFont("Segoe UI", 5))
        for row_i in range(max_rows):
            ry = y + header_h + row_i * row_h

            if row_i % 2 == 1:
                painter.fillRect(x, ry, width, row_h, QColor(PRINT_COLORS["row_alt"]))

            painter.setPen(QColor(PRINT_COLORS["text"]))
            cx = x

            # Element name
            name = (
                str(df[spec.name_column].iloc[row_i])[:5] if spec.name_column in df.columns else ""
            )
            painter.drawText(cx, ry, name_w, row_h, Qt.AlignmentFlag.AlignCenter, name)
            cx += name_w

            # Story
            story = str(df["Story"].iloc[row_i])[:5] if "Story" in df.columns else ""
            painter.drawText(cx, ry, story_w, row_h, Qt.AlignmentFlag.AlignCenter, story)
            cx += story_w

            # Hinge or direction
            tag = (
                str(df[spec.tag_column].iloc[row_i])[:tag_chars]
                if spec.tag_column in df.columns
                else ""
            )
            painter.drawText(cx, ry, tag_w, row_h, Qt.AlignmentFlag.AlignCenter, tag)
            cx += tag_w

            # Load case values
            for lc in displayed_load_cases:
                val = df[lc].iloc[row_i] if lc in df.columns else 0
                if pd.isna(val):
                    txt = "-"
                else:
                    txt = f"{val:.{decimals}f}"
                painter.drawText(cx, ry, lc_w, row_h, Qt.AlignmentFlag.AlignCenter, txt)
                cx += lc_w

            # Summary columns
            for col in summary_cols:
                val = df[col].iloc[row_i] if col in df.columns else 0
                if pd.isna(val):
                    txt = "-"
                else:
                    txt = f"{val:.{decimals}f}"
                painter.drawText(cx, ry, summary_w, row_h, Qt.AlignmentFlag.AlignCenter, txt)
                cx += summary_w

        # Border and grid - use actual_table_w to stay within bounds
        total_h = header_h + max_rows * row_h
        painter.setPen(QPen(QColor(PRINT_COLORS["border"]), 1))
        painter.drawRect(x, y, actual_table_w, total_h)

        # Vertical lines
        cx = x + name_w
        painter.drawLine(cx, y, cx, y + total_h)
        cx += story_w
        painter.drawLine(cx, y, cx, y + total_h)
        cx += tag_w
        painter.drawLine(cx, y, cx, y + total_h)
        for _ in displayed_load_cases:
            cx += lc_w
            painter.drawLine(cx, y, cx, y + total_h)
        # Summary column separators
        for _ in range(num_summary - 1):  # -1 because last line is the border
            cx += summary_w
            painter.drawLine(cx, y, cx, y + total_h)

        # Horizontal lines
        for i in range(max_rows + 1):
            ly = y + header_h + i * row_h
            painter.drawLine(x, ly, x + actual_table_w, ly)

        return total_h

    def draw_soil_pressures_table(
        self, painter: QPainter, x: int, y: int, width: int, df, load_cases: list, decimals: int
    ) -> int:
        """Draw soil pressures table showing top 10 elements by absolute average.

        Returns height used.
        """
        row_h = 14
        header_h = 16
        max_rows = min(len(df), 10)

        if max_rows == 0:
            return 0

        # Columns: Shell Object | Unique Name | Load Cases | Avg | Max | Min
        displayed_load_cases = load_cases
        num_load_cases = len(displayed_load_cases)

        # Determine which summary columns are present
        summary_cols = [c for c in ["Avg", "Max", "Min"] if c in df.columns]
        num_summary = len(summary_cols)

        # Calculate column widths
        shell_w = 42
        name_w = 42
        summary_w = 32  # For Avg, Max, Min columns

        # Calculate load case column width
        fixed_cols_w = shell_w + name_w + (summary_w * num_summary)
        remaining_w = width - fixed_cols_w
        lc_w = max(26, remaining_w // num_load_cases) if num_load_cases > 0 else 26

        # Recalculate actual table width used
        actual_table_w = fixed_cols_w + (lc_w * num_load_cases)

        # Header
        painter.fillRect(x, y, width, header_h, QColor(PRINT_COLORS["header_bg"]))
        painter.setPen(QColor(PRINT_COLORS["text"]))
        painter.setFont(QFont("Segoe UI", 5, QFont.Weight.DemiBold))

        cx = x
        painter.drawText(cx, y, shell_w, header_h, Qt.AlignmentFlag.AlignCenter, "Shell")
        cx += shell_w
        painter.drawText(cx, y, name_w, header_h, Qt.AlignmentFlag.AlignCenter, "Name")
        cx += name_w
        for lc in displayed_load_cases:
            label = str(lc)[:4]  # Truncate to 4 chars
            painter.drawText(cx, y, lc_w, header_h, Qt.AlignmentFlag.AlignCenter, label)
            cx += lc_w

        # Draw dynamic summary columns
        for col in summary_cols:
            painter.drawText(cx, y, summary_w, header_h, Qt.AlignmentFlag.AlignCenter, col)
            cx += summary_w

        # Rows
        painter.setFont(QFont("Segoe UI", 5))
        for row_i in range(max_rows):
            ry = y + header_h + row_i * row_h

            if row_i % 2 == 1:
                painter.fillRect(x, ry, width, row_h, QColor(PRINT_COLORS["row_alt"]))

            painter.setPen(QColor(PRINT_COLORS["text"]))
            cx = x

            # Shell Object (or story-scoped joint label)
            shell_obj = joint_row_label(df, row_i)
            painter.drawText(cx, ry, shell_w, row_h, Qt.AlignmentFlag.AlignCenter, shell_obj)
            cx += shell_w

            # Unique Name
            unique_name = (
                str(df["Unique Name"].iloc[row_i])[:6] if "Unique Name" in df.columns else ""
            )
            painter.drawText(cx, ry, name_w, row_h, Qt.AlignmentFlag.AlignCenter, unique_name)
            cx += name_w

            # Load case values (display absolute values)
            for lc in displayed_load_cases:
                val = df[lc].iloc[row_i] if lc in df.columns else 0
                if pd.isna(val):
                    txt = "-"
                else:
                    txt = f"{abs(val):.{decimals}f}"  # magnitudes
                painter.drawText(cx, ry, lc_w, row_h, Qt.AlignmentFlag.AlignCenter, txt)
                cx += lc_w

            # Summary columns
            for col in summary_cols:
                val = df[col].iloc[row_i] if col in df.columns else 0
                if pd.isna(val):
                    txt = "-"
                else:
                    txt = f"{abs(val):.{decimals}f}"
                painter.drawText(cx, ry, summary_w, row_h, Qt.AlignmentFlag.AlignCenter, txt)
                cx += summary_w

        # Border and grid
        total_h = header_h + max_rows * row_h
        painter.setPen(QPen(QColor(PRINT_COLORS["border"]), 1))
        painter.drawRect(x, y, actual_table_w, total_h)

        # Vertical lines
        cx = x + shell_w
        painter.drawLine(cx, y, cx, y + total_h)
        cx += name_w
        painter.drawLine(cx, y, cx, y + total_h)
        for _ in displayed_load_cases:
            cx += lc_w
            painter.drawLine(cx, y, cx, y + total_h)
        cx = x + shell_w + name_w + (lc_w * num_load_cases)
        for _ in range(num_summary):
            cx += summary_w
            if cx < x + actual_table_w:
                painter.drawLine(cx, y, cx, y + total_h)

        # Horizontal lines
        for i in range(max_rows + 1):
            ly = y + header_h + i * row_h
            painter.drawLine(x, ly, x + actual_table_w, ly)

        return total_h

    def draw_generic_element_table(
        self, painter: QPainter, x: int, y: int, width: int, df, load_cases: list, decimals: int
    ) -> int:
        """Draw generic element table showing top 10 elements."""
        row_h = 14
        header_h = 16
        max_rows = min(len(df), 10)

        if max_rows == 0:
            return 0

        displayed_load_cases = load_cases
        num_load_cases = len(displayed_load_cases)

        summary_cols = [c for c in ["Avg", "Max", "Min"] if c in df.columns]
        num_summary = len(summary_cols)

        meta_cols = [
            c
            for c in df.columns
            if c not in load_cases and c not in ["Avg", "Max", "Min", "StoryOrder", "_abs_avg"]
        ]
        meta_cols = meta_cols[:4]

        meta_w = 36
        summary_w = 30

        fixed_cols_w = (meta_w * len(meta_cols)) + (summary_w * num_summary)
        remaining_w = width - fixed_cols_w
        lc_w = max(24, remaining_w // num_load_cases) if num_load_cases > 0 else 24
        actual_table_w = fixed_cols_w + (lc_w * num_load_cases)

        painter.fillRect(x, y, width, header_h, QColor(PRINT_COLORS["header_bg"]))
        painter.setPen(QColor(PRINT_COLORS["text"]))
        painter.setFont(QFont("Segoe UI", 5, QFont.Weight.DemiBold))

        cx = x
        for col in meta_cols:
            painter.drawText(cx, y, meta_w, header_h, Qt.AlignmentFlag.AlignCenter, str(col)[:6])
            cx += meta_w

        for lc in displayed_load_cases:
            painter.drawText(cx, y, lc_w, header_h, Qt.AlignmentFlag.AlignCenter, str(lc)[:4])
            cx += lc_w

        for col in summary_cols:
            painter.drawText(cx, y, summary_w, header_h, Qt.AlignmentFlag.AlignCenter, col)
            cx += summary_w

        painter.setFont(QFont("Segoe UI", 5))
        for row_i in range(max_rows):
            ry = y + header_h + row_i * row_h
            if row_i % 2 == 1:
                painter.fillRect(x, ry, width, row_h, QColor(PRINT_COLORS["row_alt"]))

            painter.setPen(QColor(PRINT_COLORS["text"]))
            cx = x

            for col in meta_cols:
                val = str(df[col].iloc[row_i])[:6]
                painter.drawText(cx, ry, meta_w, row_h, Qt.AlignmentFlag.AlignCenter, val)
                cx += meta_w

            for lc in displayed_load_cases:
                val = df[lc].iloc[row_i] if lc in df.columns else 0
                txt = "-" if pd.isna(val) else f"{val:.{decimals}f}"
                painter.drawText(cx, ry, lc_w, row_h, Qt.AlignmentFlag.AlignCenter, txt)
                cx += lc_w

            for col in summary_cols:
                val = df[col].iloc[row_i] if col in df.columns else 0
                txt = "-" if pd.isna(val) else f"{val:.{decimals}f}"
                painter.drawText(cx, ry, summary_w, row_h, Qt.AlignmentFlag.AlignCenter, txt)
                cx += summary_w

        total_h = header_h + max_rows * row_h
        painter.setPen(QPen(QColor(PRINT_COLORS["border"]), 1))
        painter.drawRect(x, y, actual_table_w, total_h)

        cx = x
        for _ in meta_cols:
            cx += meta_w
            painter.drawLine(cx, y, cx, y + total_h)
        for _ in displayed_load_cases:
            cx += lc_w
            painter.drawLine(cx, y, cx, y + total_h)
        for _ in range(num_summary - 1):
            cx += summary_w
            painter.drawLine(cx, y, cx, y + total_h)

        for i in range(max_rows + 1):
            ly = y + header_h + i * row_h
            painter.drawLine(x, ly, x + actual_table_w, ly)

        return total_h

    def draw_generic_joint_table(
        self, painter: QPainter, x: int, y: int, width: int, df, load_cases: list, decimals: int
    ) -> int:
        """Draw generic joint table showing top 10 joints."""
        return self.draw_generic_element_table(painter, x, y, width, df, load_cases, decimals)
