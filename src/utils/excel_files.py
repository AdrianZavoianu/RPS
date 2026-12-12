"""Which Excel files RPS reads: ``.xlsx`` workbooks only.

Excel 97-2003 ``.xls`` workbooks need the ``xlrd`` engine, which is not part of RPS's locked
dependencies, so a clean install could not read them while a machine with a stray ``xlrd``
could (docs/PLAN-portable-data.md P5). Folder scans skip them; opening one is refused.
"""

from __future__ import annotations

from pathlib import Path
from typing import List

XLSX_PATTERN = "*.xlsx"


def find_excel_files(folder: Path) -> List[Path]:
    """The ``.xlsx`` workbooks directly in `folder`, sorted, without Excel lock files (``~$``)."""
    return sorted(
        path for path in Path(folder).glob(XLSX_PATTERN) if not path.name.startswith("~$")
    )


def require_xlsx(path) -> Path:
    """`path` as a Path, refused with a re-export instruction unless it is a ``.xlsx`` file."""
    path = Path(path)
    if path.suffix.lower() == ".xls":
        raise ValueError(
            f"{path.name} is an Excel 97-2003 workbook (.xls), which RPS does not read. "
            "Export the tables from ETABS/SAP2000 as .xlsx, or open the file in Excel and save "
            "it as an Excel Workbook (.xlsx)."
        )
    return path
