"""The prescan parses each sheet's Output Case column once per workbook (plan E3).

"Joint Displacements" feeds two prescan entries, its own and Vertical Displacements, and was
read in full for each. (Without a Fou sheet, foundation-joint detection reads the sheet's
displacement fields once more; that read is a different one and is not counted.) Synthetic
fixture.
"""

from __future__ import annotations

import pandas as pd
from openpyxl import Workbook

from processing.folder_importer import TARGET_SHEETS
from processing.import_preparation import ImportPreparationService


def _write_joint_displacements(path):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Joint Displacements"
    headers = ["Story", "Label", "Unique Name", "Output Case", "Case Type", "Step Type"]
    headers += ["Ux", "Uy", "Uz"]
    sheet.append(["TABLE: Joint Displacements"])
    sheet.append(headers)
    sheet.append([None] * len(headers))
    sheet.append(["L1", 1, 1, "TH01", "NonStatic", "Max", 1.0, 2.0, -3.0])
    sheet.append(["L1", 1, 1, "TH02", "NonStatic", "Max", 1.5, 2.5, -3.5])
    workbook.save(path)
    workbook.close()


def test_joint_displacements_column_is_read_once(tmp_path, monkeypatch):
    _write_joint_displacements(tmp_path / "jd.xlsx")
    output_case_reads = []
    original = pd.ExcelFile.parse

    def counting(self, sheet_name=0, *args, **kwargs):
        if kwargs.get("nrows") is None and kwargs.get("usecols") == ["Output Case"]:
            output_case_reads.append(sheet_name)
        return original(self, sheet_name, *args, **kwargs)

    monkeypatch.setattr(pd.ExcelFile, "parse", counting)

    result = ImportPreparationService(TARGET_SHEETS).prescan_folder(tmp_path)

    cases = result.file_load_cases["jd.xlsx"]
    assert cases["Joint Displacements"] == ["TH01", "TH02"]
    assert cases["Vertical Displacements"] == ["TH01", "TH02"]
    assert output_case_reads == ["Joint Displacements"]
