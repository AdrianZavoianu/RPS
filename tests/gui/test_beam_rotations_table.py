"""Beam metadata stays textual ahead of numeric pushover values."""

import pandas as pd
from PyQt6.QtWidgets import QTableWidget

from gui.controllers.table_builder import apply_headers, populate_beam_rotations_table


def test_beam_metadata_and_missing_distance_render(qt_app):
    frame = pd.DataFrame(
        [
            {
                "Story": "L1",
                "Frame/Wall": "B1",
                "Unique Name": "101",
                "Step Type": "Min",
                "Hinge": "H1",
                "Generated Hinge": "G1",
                "Rel Dist": float("nan"),
                "Push_X": -2.0,
            }
        ]
    )
    table = QTableWidget()
    apply_headers(table, frame.columns)
    populate_beam_rotations_table(table, frame, "blue_orange")
    assert [table.item(0, column).text() for column in range(8)] == [
        "L1",
        "B1",
        "101",
        "Min",
        "H1",
        "G1",
        "",
        "-2.00",
    ]
    assert table.horizontalHeaderItem(3).text() == "Step Type"
    table.close()
