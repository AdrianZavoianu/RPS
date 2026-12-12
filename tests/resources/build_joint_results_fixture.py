"""Build the trimmed joint-results fixture from the full project workbooks.

The full ETABS exports are real-project results and stay outside the repository,
under RPS_LOCAL_DATA (default C:\\SoftDev\\RPS-reference). This keeps each table's three
header rows and the Max/Min step rows of its first two joints for TH01 and TH02.
Every other sheet is dropped; Program Control carries the ETABS licence number.

    pipenv run python tests/resources/build_joint_results_fixture.py
"""

import os
from pathlib import Path

import openpyxl

DATA = Path(os.environ.get("RPS_LOCAL_DATA", r"C:\SoftDev\RPS-reference"))
OUT = Path(__file__).parent / "nltha" / "joint_results_trimmed.xlsx"
TABLES = {
    "Joint Drifts": DATA / "test_input" / "Joints Drifts" / "40QD_STR_Joint Drifts.xlsx",
    "Joint Accelerations - Absolute": DATA / "test_input" / "DER_FA.xlsx",
}
JOINTS = 2
CASES = ("TH01", "TH02")


def trimmed_rows(path: Path, sheet: str) -> list[tuple]:
    if not path.exists():
        raise SystemExit(f"Missing source workbook: {path}")
    rows = openpyxl.load_workbook(path, read_only=True)[sheet].iter_rows(values_only=True)
    header = [next(rows) for _ in range(3)]
    joints: list[str] = []
    kept = []
    for row in rows:
        name = str(row[2])
        if name not in joints:
            if len(joints) == JOINTS:
                continue
            joints.append(name)
        if row[3] in CASES:
            kept.append(row)
    return header + kept


def main() -> None:
    book = openpyxl.Workbook()
    book.remove(book.active)
    for sheet, path in TABLES.items():
        ws = book.create_sheet(sheet)
        for row in trimmed_rows(path, sheet):
            ws.append(row)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    book.save(OUT)
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    main()
