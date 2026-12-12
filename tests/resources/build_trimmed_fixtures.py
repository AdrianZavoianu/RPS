"""Build the trimmed CI fixtures from the full project workbooks.

The full ETABS exports are real-project results and stay outside the repository, under
RPS_LOCAL_DATA (default C:\\SoftDev\\RPS-reference). Each fixture keeps a table's three header
rows (title, column names, units) and only the rows of a few load cases and of the first
row groups (stories, elements or joints) in sheet order. Every other sheet is dropped;
Program Control carries the ETABS licence number.

    pipenv run python tests/resources/build_trimmed_fixtures.py
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import openpyxl

DATA = Path(os.environ.get("RPS_LOCAL_DATA", r"C:\SoftDev\RPS-reference")) / "test_input"
RESOURCES = Path(__file__).parent

PUSHOVER = DATA / "Typical Pushover Results" / "711Vic_Push_DES_All.xlsx"
PUSHOVER_CASES = ("Push Modal X", "Push Uniform X", "Push Modal Y")
NLTHA_CASES = ("TH01", "TH02")

PUSH_OUT = RESOURCES / "pushover" / "push_trimmed.xlsx"
GLOBAL_OUT = RESOURCES / "nltha" / "global_trimmed.xlsx"
JOINT_DISP_OUT = RESOURCES / "nltha" / "joint_displacements_trimmed.xlsx"
BRACES_OUT = RESOURCES / "nltha" / "braces_trimmed.xlsx"


@dataclass(frozen=True)
class Table:
    source: Path
    sheet: str
    group_by: tuple[str, ...]  # columns naming a row group (story, element or joint)
    groups: int  # row groups kept, in order of first appearance
    cases: tuple[str, ...] | None  # load cases kept; None keeps every case


FIXTURES: dict[Path, list[Table]] = {
    PUSH_OUT: [
        Table(PUSHOVER, "Story Drifts", ("Story",), 4, PUSHOVER_CASES),
        Table(PUSHOVER, "Story Forces", ("Story",), 4, PUSHOVER_CASES),
        Table(PUSHOVER, "Fiber Hinge States", ("Unique Name",), 3, PUSHOVER_CASES),
        Table(PUSHOVER, "Element Forces - Columns", ("Unique Name",), 3, PUSHOVER_CASES),
    ],
    GLOBAL_OUT: [
        Table(
            DATA / "Typical NLTHA DES" / "160" / "160Wil_DES_Global.xlsx",
            "Story Drifts",
            ("Story",),
            4,
            NLTHA_CASES,
        ),
    ],
    JOINT_DISP_OUT: [
        Table(
            DATA / "Typical NLTHA DES" / "711Vic_DES180_all.xlsx",
            "Joint Displacements",
            ("Unique Name",),
            6,
            NLTHA_CASES,
        ),
    ],
    BRACES_OUT: [
        Table(
            DATA / "7Bryce_DES_Braces_it3.xlsx",
            "Element Forces - Braces",
            ("Story", "Brace"),
            3,
            None,
        ),
    ],
}


def trimmed_rows(table: Table) -> list[tuple]:
    if not table.source.is_file():
        raise SystemExit(f"Missing source workbook: {table.source} (set RPS_LOCAL_DATA)")
    book = openpyxl.load_workbook(table.source, read_only=True, data_only=True)
    try:
        rows = book[table.sheet].iter_rows(values_only=True)
        header = [next(rows) for _ in range(3)]
        names = header[1]
        group_columns = [names.index(column) for column in table.group_by]
        case_column = names.index("Output Case")
        groups: list[tuple] = []
        kept = []
        for row in rows:
            if all(value is None for value in row):
                continue
            group = tuple(row[i] for i in group_columns)
            if group not in groups:
                if len(groups) == table.groups:
                    continue
                groups.append(group)
            if table.cases is None or row[case_column] in table.cases:
                kept.append(row)
    finally:
        book.close()
    if len(groups) < table.groups or not kept:
        raise SystemExit(f"{table.source.name} '{table.sheet}' has too few rows to trim")
    return header + kept


def main() -> None:
    for out, tables in FIXTURES.items():
        book = openpyxl.Workbook()
        book.remove(book.active)
        for table in tables:
            sheet = book.create_sheet(table.sheet)
            for row in trimmed_rows(table):
                sheet.append(row)
        out.parent.mkdir(parents=True, exist_ok=True)
        book.save(out)
        print(f"Wrote {out}")


if __name__ == "__main__":
    main()
