"""RPS reads .xlsx only: folder scans skip .xls, and opening one is refused (plan P5)."""

from __future__ import annotations

import pytest

from utils.excel_files import find_excel_files, require_xlsx

REFUSAL = r"\.xls\), which RPS does not read"


def test_folder_scans_list_only_xlsx_workbooks(tmp_path):
    for name in ("b.xlsx", "a.XLSX", "old.xls", "~$b.xlsx", "notes.csv"):
        (tmp_path / name).write_bytes(b"x")

    assert [path.name for path in find_excel_files(tmp_path)] == ["a.XLSX", "b.xlsx"]


@pytest.mark.parametrize("name", ["export.xls", "EXPORT.XLS"])
def test_an_xls_path_is_refused_with_the_re_export_instruction(name):
    with pytest.raises(ValueError, match=REFUSAL):
        require_xlsx(name)
    assert require_xlsx("export.xlsx").name == "export.xlsx"


def _excel_parser(path):
    from processing.excel_parser import ExcelParser

    return ExcelParser(str(path))


def _pushover_curves(path):
    from processing.pushover.pushover_curve_parser import PushoverParser

    return PushoverParser(path)


def _pushover_results(path):
    from processing.pushover.pushover_global_parser import PushoverGlobalParser

    return PushoverGlobalParser(path)


def _time_history(path):
    from processing.time_history_parser import TimeHistoryParser

    return TimeHistoryParser(path)


def _time_history_prescan(path):
    from processing.time_history_parser import prescan_time_history_file

    return prescan_time_history_file(path)


@pytest.mark.parametrize(
    "open_workbook",
    [_excel_parser, _pushover_curves, _pushover_results, _time_history, _time_history_prescan],
)
def test_every_import_refuses_an_xls_workbook(tmp_path, open_workbook):
    workbook = tmp_path / "export.xls"
    workbook.write_bytes(b"\xd0\xcf\x11\xe0" + b"\0" * 508)  # the OLE2 header of .xls files

    with pytest.raises(ValueError, match=REFUSAL):
        open_workbook(workbook)


def test_folder_import_skips_xls_workbooks(tmp_path):
    from processing.base_importer import BaseFolderImporter

    (tmp_path / "global.xlsx").write_bytes(b"x")
    (tmp_path / "legacy.xls").write_bytes(b"x")

    assert [path.name for path in BaseFolderImporter._find_excel_files(_Folder(tmp_path))] == [
        "global.xlsx"
    ]


class _Folder:
    def __init__(self, folder_path):
        self.folder_path = folder_path
