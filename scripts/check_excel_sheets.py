"""Check what sheets are in sample Excel files (private workbooks under RPS_LOCAL_DATA)."""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from processing.excel_parser import ExcelParser

LOCAL_DATA = Path(os.environ.get("RPS_LOCAL_DATA", r"C:\SoftDev\RPS-reference"))
files = [
    LOCAL_DATA / "test_input" / "Typical NLTHA DES" / "160" / "160Wil_DES_Global.xlsx",
    LOCAL_DATA / "test_input" / "Typical NLTHA DES" / "160" / "160Wil_DES_Elem.xlsx",
]

for file_path in files:
    print(f"\n{'='*60}")
    print(f"File: {file_path}")
    print('='*60)

    try:
        parser = ExcelParser(str(file_path))
        sheets = parser.get_available_sheets()
        print(f"Found {len(sheets)} sheets:")
        for sheet in sorted(sheets):
            print(f"  - {sheet}")
    except Exception as e:
        print(f"ERROR: {e}")
