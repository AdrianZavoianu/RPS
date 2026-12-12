"""Excel file parser for ETABS/SAP2000 results.

Refactored from ETDB_Functions.py to be more modular and database-oriented.
"""

import logging
from typing import List, Tuple, Optional, Dict, Any, Sequence

import pandas as pd

from utils.timing import timed
from utils.excel_files import require_xlsx

logger = logging.getLogger(__name__)

# Lateral displacement tolerance (mm) for identifying fully-restrained
# foundation joints.  ETABS may report small solver-noise values
# (~1e-5 mm) even on restrained DOFs, so we use 0.001 mm.
FOUNDATION_LATERAL_TOLERANCE_MM = 1e-3

# Excel row of the first data row of an ETABS sheet: the table title, header and units rows
# come first (read_sheet's default skiprows=[0, 2] drops the title and units)
FIRST_DATA_ROW = 4


def normalize_joint_names(values: pd.Series) -> pd.Series:
    """Normalize Excel joint identifiers without truncating named joints."""
    return values.astype("string").str.strip().str.replace(r"\.0+$", "", regex=True)


def read_foundation_joint_list(excel_file: pd.ExcelFile) -> List[str]:
    """Read a case-insensitive Fou sheet in plain-list or ETABS format."""
    sheet = next((s for s in excel_file.sheet_names if s.strip().lower() == "fou"), None)
    if sheet is None:
        return []

    raw = excel_file.parse(sheet_name=sheet, header=None).dropna(how="all")
    if raw.empty:
        return []

    # Locate the header so plain lists and ETABS layouts retain every joint.
    values = raw.iloc[1:, 0]
    for column in raw.columns:
        headers = raw[column].astype("string").str.strip().str.lower().eq("unique name")
        if headers.any():
            values = raw.loc[headers[headers].index[0] + 1 :, column]
            break

    names = normalize_joint_names(values).dropna()
    return names[names.ne("")].drop_duplicates().tolist()


def detect_foundation_joints(df: pd.DataFrame) -> List[str]:
    """Detect foundation spring joints from displacement envelopes in mm.

    Prefer Base (case-insensitive) if present. Otherwise use candidate stories
    containing laterally restrained, vertically deforming joints; story names
    alone cannot establish elevation order. Every case/step must have numeric
    data, max(abs(Ux/Uy)) <= 0.001 mm, and max(abs(Uz)) > 0.
    Return unique names in first-appearance order without modifying the input.
    """
    required = ["Story", "Unique Name", "Ux", "Uy", "Uz"]
    if df.empty or not set(required).issubset(df.columns):
        return []

    data = df[required].dropna(subset=["Story", "Unique Name"]).copy()
    data["Unique Name"] = normalize_joint_names(data["Unique Name"])
    data["Story"] = data["Story"].astype("string").str.strip().str.lower()
    data = data[data["Story"].ne("") & data["Unique Name"].ne("")]
    for col in ("Ux", "Uy", "Uz"):
        data[col] = pd.to_numeric(data[col], errors="coerce").replace(
            [float("inf"), -float("inf")], float("nan")
        )

    base_rows = data["Story"].eq("base")
    if base_rows.any():
        data = data[base_rows].copy()

    # Missing/invalid numbers cannot establish restraint, even when other
    # cases for the same joint contain valid values.
    displacement_columns = ["Ux", "Uy", "Uz"]
    data[displacement_columns] = data[displacement_columns].abs()
    grouped = data.groupby("Unique Name", sort=False)
    maxima = grouped[displacement_columns].max()
    complete = grouped[displacement_columns].count().eq(grouped.size(), axis=0).all(axis=1)
    valid = (
        complete
        & maxima["Ux"].le(FOUNDATION_LATERAL_TOLERANCE_MM)
        & maxima["Uy"].le(FOUNDATION_LATERAL_TOLERANCE_MM)
        & maxima["Uz"].gt(0)
    )
    result = maxima.index[valid].tolist()
    if result:
        logger.info(
            "Auto-detected %d foundation joints from Joint Displacements",
            len(result),
        )
    return result


class ExcelParser:
    """Parser for ETABS/SAP2000 Excel result files."""

    def __init__(self, file_path: str):
        """Initialize parser with Excel file path.

        Args:
            file_path: Path to Excel file
        """
        self.file_path = require_xlsx(file_path)
        if not self.file_path.exists():
            raise FileNotFoundError(f"Excel file not found: {file_path}")
        self._excel_file: Optional[pd.ExcelFile] = None
        self._joint_displacements_df: Optional[pd.DataFrame] = None
        self._available_sheets: Optional[List[str]] = None
        self._column_forces_df: Optional[pd.DataFrame] = None
        self._brace_forces_df: Optional[pd.DataFrame] = None
        self._load_cases_only: Dict[str, Optional[List[str]]] = {}

    def _get_excel_file(self) -> pd.ExcelFile:
        if self._excel_file is None:
            self._excel_file = pd.ExcelFile(self.file_path)
        return self._excel_file

    def close(self) -> None:
        excel_file = getattr(self, "_excel_file", None)
        if excel_file is not None:
            try:
                excel_file.close()
            except Exception:
                pass
            self._excel_file = None

    def __del__(self) -> None:
        self.close()

    @staticmethod
    def _normalize_header_name(name: object) -> str:
        return "".join(ch for ch in str(name).lower() if ch.isalnum())

    def _find_output_case_column(self, columns: List[object]) -> Optional[object]:
        target = "outputcase"
        for col in columns:
            if self._normalize_header_name(col) == target:
                return col
        return None

    @timed
    def read_sheet(
        self,
        sheet_name: str,
        columns: List[int],
        skiprows: Optional[List[int]] = None,
    ) -> pd.DataFrame:
        """Read a specific sheet from the Excel file.

        Args:
            sheet_name: Name of the sheet to read
            columns: List of column indices to read
            skiprows: List of row indices to skip (default: [0, 2] for ETABS format)

        Returns:
            DataFrame containing the sheet data
        """
        if skiprows is None:
            skiprows = [0, 2]  # Standard ETABS format

        try:
            # Only an empty cell is missing: text such as "n/a" or "NA" is kept as written
            # (pandas' default would read it as blank), so a numeric field can reject it
            df = self._get_excel_file().parse(
                sheet_name=sheet_name,
                skiprows=skiprows,
                usecols=columns,
                keep_default_na=False,
                na_values=[""],
            )
            return df
        except Exception as e:
            raise ValueError(f"Error reading sheet '{sheet_name}': {e}")

    @staticmethod
    def _field_key(name: object) -> str:
        # Punctuation counts: Story Drifts has both `Drift` and `Drift/` (the "1/424" text)
        return "".join(str(name).lower().split())

    def read_fields(
        self, sheet_name: str, fields: List[str], numeric: Sequence[str] = ()
    ) -> pd.DataFrame:
        """Read the named fields of a present ETABS sheet, located by header.

        Headers match ignoring case and spaces (ETABS writes `Ux` and `UX`, `Step Type` and
        `StepType`, and `Drift  X` with two spaces), so extra columns such as `Step Number`
        cannot shift values. The result has one column per field, named as in `fields`, in
        that order. The `numeric` fields are converted to numbers: a blank cell stays
        missing, any other cell that is not a number raises.

        Raises:
            ValueError: naming the workbook, sheet and field, if a field has no column or more
                than one column matches it, or (with the Excel row) if a numeric field holds
                text.
        """
        try:
            header_row = self._get_excel_file().parse(
                sheet_name=sheet_name, skiprows=[0], header=None, nrows=1
            )
        except Exception as e:
            raise ValueError(f"Error reading sheet '{sheet_name}': {e}") from e
        headers = [self._field_key(value) for value in header_row.iloc[0].tolist()]

        where = f"{self.file_path.name}, sheet '{sheet_name}'"
        position_of: Dict[str, int] = {}
        for field in fields:
            matches = [i for i, header in enumerate(headers) if header == self._field_key(field)]
            if not matches:
                raise ValueError(f"{where} has no '{field}' column")
            if len(matches) > 1:
                raise ValueError(f"{where}: '{field}' matches more than one column")
            position_of[field] = matches[0]

        positions = sorted(position_of.values())
        df = self.read_sheet(sheet_name, positions, skiprows=[0, 2])
        # usecols returns sheet order; name each column by its field, then reorder
        field_at = {position: field for field, position in position_of.items()}
        df.columns = [field_at[position] for position in positions]
        df = df[list(fields)].copy()
        for field in numeric:
            df[field] = self._to_numbers(
                df[field], sheet_name, position_of[field], f"{where}, column '{field}'"
            )
        return df

    def _to_numbers(
        self, values: pd.Series, sheet_name: str, position: int, where: str
    ) -> pd.Series:
        """Convert one column read by `read_fields`; an empty cell stays missing.

        Any other cell that is not a number raises, with its Excel row (the index is the data
        row position). pandas reads an Excel error cell such as `#VALUE!` as missing, so the
        missing cells of the column are looked up in the workbook itself.
        """
        numbers = pd.to_numeric(values, errors="coerce")
        text = values.astype("string").str.strip()
        invalid = (numbers.isna() & text.ne("")).fillna(False).astype(bool)
        if invalid.any():
            at = invalid.idxmax()
            raise ValueError(
                f"{where}, row {at + FIRST_DATA_ROW}: '{values[at]}' is not a number"
                f" ({int(invalid.sum())} such cell(s) in the column)"
            )
        missing_rows = values.index[values.isna()] + FIRST_DATA_ROW
        if len(missing_rows):
            sheet = self._get_excel_file().book[sheet_name]
            column = position + 1
            rows = sheet.iter_rows(
                min_row=int(missing_rows.min()),
                max_row=int(missing_rows.max()),
                min_col=column,
                max_col=column,
            )
            for row in rows:
                for cell in row:
                    if getattr(cell, "data_type", None) == "e":
                        raise ValueError(
                            f"{where}, row {cell.row}: Excel error '{cell.value}' is not a number"
                        )
        return numbers

    def get_unique_values(self, df: pd.DataFrame, column_names: List[str]) -> Dict[str, List[Any]]:
        """Get unique values for specified columns.

        Args:
            df: DataFrame to process
            column_names: List of column names to extract unique values from

        Returns:
            Dictionary mapping column names to lists of unique values
        """
        result = {}
        for col_name in column_names:
            if col_name in df.columns:
                unique_vals = df[col_name].unique().tolist()
                result[col_name] = unique_vals
            else:
                raise ValueError(f"Column '{col_name}' not found in DataFrame")
        return result

    def get_story_drifts(self) -> Tuple[pd.DataFrame, List[str], List[str]]:
        """Parse story drift data from Excel file.

        Returns:
            Tuple of (DataFrame, load_cases, stories)

        Note:
            Stories list preserves exact order from Excel (typically bottom to top from ETABS).
            sort_order = index in this list (0=first story in Excel, typically ground floor).
            For plotting: higher sort_order = higher in building.
        """
        df = self.read_fields(
            "Story Drifts", ["Story", "Output Case", "Direction", "Drift"], numeric=["Drift"]
        )

        # Get unique load cases and stories
        unique_vals = self.get_unique_values(df, ["Output Case", "Story"])
        load_cases = unique_vals["Output Case"]
        stories = unique_vals["Story"]

        # Keep stories in Excel order (no reversal - maintain source order)
        # ETABS typically exports bottom-to-top (Ground, 1st, 2nd, ..., Roof)

        return df, load_cases, stories

    def get_story_accelerations(self) -> Tuple[pd.DataFrame, List[str], List[str]]:
        """Parse story acceleration data from 'Diaphragm Accelerations' sheet.

        Returns:
            Tuple of (DataFrame, load_cases, stories)

        Note:
            Stories list preserves exact order from Excel (typically bottom to top from ETABS).
            Format has separate Max/Min rows with Max UX/UY and Min UX/UY columns.
            Columns: [Story, Output Case, Step Type, Max UX, Max UY, Min UX, Min UY]
        """
        df = self.read_fields(
            "Diaphragm Accelerations",
            ["Story", "Output Case", "Step Type", "Max UX", "Max UY", "Min UX", "Min UY"],
            numeric=["Max UX", "Max UY", "Min UX", "Min UY"],
        )

        # Get unique load cases and stories
        unique_vals = self.get_unique_values(df, ["Output Case", "Story"])
        load_cases = unique_vals["Output Case"]
        stories = unique_vals["Story"]

        # Keep stories in Excel order (no reversal - maintain source order)

        return df, load_cases, stories

    def get_story_forces(self) -> Tuple[pd.DataFrame, List[str], List[str]]:
        """Parse story force data from Excel file.

        Returns:
            Tuple of (DataFrame, load_cases, stories)

        Note:
            Stories list preserves exact order from Excel (typically bottom to top from ETABS).
        """
        df = self.read_fields(
            "Story Forces",
            ["Story", "Output Case", "Location", "VX", "VY"],
            numeric=["VX", "VY"],
        )

        # Get unique load cases and stories
        unique_vals = self.get_unique_values(df, ["Output Case", "Story"])
        load_cases = unique_vals["Output Case"]
        stories = unique_vals["Story"]

        # Keep stories in Excel order (no reversal - maintain source order)

        return df, load_cases, stories

    def get_pier_forces(self) -> Tuple[pd.DataFrame, List[str], List[str], List[str]]:
        """Parse pier force data from Excel file.

        Returns:
            Tuple of (DataFrame, load_cases, stories, piers)

        Note:
            Stories list preserves exact order from Excel (typically bottom to top from ETABS).
            Returns raw row-based data: each row contains Story, Pier, Output Case, Location, V2, V3, etc.
        """
        df = self.read_fields(
            "Pier Forces",
            ["Story", "Pier", "Output Case", "Location", "V2", "V3"],
            numeric=["V2", "V3"],
        )

        # Get unique values
        unique_vals = self.get_unique_values(df, ["Output Case", "Story", "Pier"])
        load_cases = unique_vals["Output Case"]
        stories = unique_vals["Story"]
        piers = unique_vals["Pier"]

        # Keep stories in Excel order (no reversal - maintain source order)

        return df, load_cases, stories, piers

    def get_floor_displacements(self) -> Tuple[pd.DataFrame, List[str], List[str]]:
        """Parse floor (story-level) displacements from the 'Joint Displacements' sheet.

        Feeds the "Floors Displacements" import task. See
        :meth:`get_joint_displacements` for the per-joint view of the same sheet.

        Returns:
            Tuple of (DataFrame, load_cases, stories)
        """
        sheet = "Joint Displacements"

        if not self.validate_sheet_exists(sheet):
            return pd.DataFrame(), [], []

        df_full = self._load_joint_displacements_full()
        df = df_full[["Story", "Output Case", "Ux", "Uy"]].dropna(subset=["Story", "Output Case"])

        load_cases = df["Output Case"].unique().tolist()
        stories = df["Story"].unique().tolist()

        return df, load_cases, stories

    def get_available_sheets(self) -> List[str]:
        """Get list of available sheets in the Excel file.

        Returns:
            List of sheet names
        """
        try:
            if self._available_sheets is None:
                self._available_sheets = list(self._get_excel_file().sheet_names)
            return list(self._available_sheets)
        except Exception as e:
            raise ValueError(f"Error reading Excel file: {e}")

    def validate_sheet_exists(self, sheet_name: str) -> bool:
        """Check if a sheet exists in the Excel file.

        Args:
            sheet_name: Name of sheet to check

        Returns:
            True if sheet exists, False otherwise
        """
        available_sheets = self.get_available_sheets()
        return sheet_name in available_sheets

    def _load_joint_displacements_full(self) -> pd.DataFrame:
        """Load the Joint Displacements sheet (all needed columns) with simple caching."""
        if self._joint_displacements_df is None:
            self._joint_displacements_df = self.read_fields(
                "Joint Displacements",
                ["Story", "Label", "Unique Name", "Output Case", "Step Type", "Ux", "Uy", "Uz"],
                numeric=["Ux", "Uy", "Uz"],
            )
        return self._joint_displacements_df.copy()

    def get_load_cases_only(self, sheet_name: str) -> Optional[List[str]]:
        """Return load cases from a sheet using a lightweight single-column read.

        Read once per sheet: the prescan asks for "Joint Displacements" twice (its own
        target and Vertical Displacements), and each read parses the whole sheet (plan E3).
        """
        if sheet_name not in self._load_cases_only:
            self._load_cases_only[sheet_name] = self._read_load_cases_only(sheet_name)
        cases = self._load_cases_only[sheet_name]
        return None if cases is None else list(cases)

    def _read_load_cases_only(self, sheet_name: str) -> Optional[List[str]]:
        if not self.validate_sheet_exists(sheet_name):
            return []

        try:
            header_df = self._get_excel_file().parse(
                sheet_name=sheet_name,
                skiprows=[0, 2],
                nrows=0,
            )
        except Exception:
            return None

        output_case_col = self._find_output_case_column(list(header_df.columns))
        if output_case_col is None:
            return None

        try:
            df = self._get_excel_file().parse(
                sheet_name=sheet_name,
                skiprows=[0, 2],
                usecols=[output_case_col],
            )
        except Exception:
            return None
        if df.empty:
            return []
        series = df.iloc[:, 0].dropna()
        if series.empty:
            return []
        return pd.unique(series.astype(str)).tolist()

    def get_column_forces(self) -> Tuple[pd.DataFrame, List[str], List[str], List[str]]:
        """Parse column force data from Excel file.

        Returns:
            Tuple of (DataFrame, load_cases, stories, columns)

        Note:
            Stories list preserves exact order from Excel (typically bottom to top from ETABS).
            Returns raw row-based data: each row contains Story, Column, Unique Name, Output Case, Location, V2, V3, etc.
        """
        # The sheet's `Location` column is not read: column shears and axials are stored
        # without a location (the position-based read never picked it up either)
        if self._column_forces_df is None:
            self._column_forces_df = self.read_fields(
                "Element Forces - Columns",
                ["Story", "Column", "Unique Name", "Output Case", "P", "V2", "V3"],
                numeric=["P", "V2", "V3"],
            )
        df = self._column_forces_df.copy()

        # Get unique values
        unique_vals = self.get_unique_values(df, ["Output Case", "Story", "Column"])
        load_cases = unique_vals["Output Case"]
        stories = unique_vals["Story"]
        columns_list = unique_vals["Column"]

        # Keep stories in Excel order (no reversal - maintain source order)

        return df, load_cases, stories, columns_list

    def get_brace_forces(self) -> Tuple[pd.DataFrame, List[str], List[str], List[str]]:
        """Parse brace force data from Excel file.

        Returns:
            Tuple of (DataFrame, load_cases, stories, braces)

        Note:
            Stories list preserves exact order from Excel. The raw sheet includes
            multiple stations/elements per brace; downstream processing envelopes
            axial P values per story, brace, and load case.
        """
        if self._brace_forces_df is None:
            self._brace_forces_df = self.read_fields(
                "Element Forces - Braces",
                ["Story", "Brace", "Unique Name", "Output Case", "P"],
                numeric=["P"],
            )
        df = self._brace_forces_df.copy()

        unique_vals = self.get_unique_values(df, ["Output Case", "Story", "Brace"])
        load_cases = unique_vals["Output Case"]
        stories = unique_vals["Story"]
        braces = unique_vals["Brace"]

        return df, load_cases, stories, braces

    def get_quad_rotations(self) -> Tuple[pd.DataFrame, List[str], List[str], List[str]]:
        """Parse quad strain gauge rotation data from Excel file.

        Returns:
            Tuple of (DataFrame, load_cases, stories, piers)

        Note:
            Stories list preserves exact order from Excel (typically bottom to top from ETABS).
            Returns raw row-based data: each row contains Story, quad Name, PropertyName (pier), Output Case, etc.
            PropertyName column contains the pier/wall identifier.
        """
        df = self.read_fields(
            "Quad Strain Gauge - Rotation",
            ["Story", "Name", "PropertyName", "Output Case", "StepType", "Rotation"],
            numeric=["Rotation"],
        )

        # Get unique values
        unique_vals = self.get_unique_values(df, ["Output Case", "Story", "PropertyName"])
        load_cases = unique_vals["Output Case"]
        stories = unique_vals["Story"]
        piers = unique_vals["PropertyName"]  # PropertyName contains pier identifiers like "B-B"

        # Keep stories in Excel order (no reversal - maintain source order)

        return df, load_cases, stories, piers

    def get_fiber_hinge_states(self) -> Tuple[pd.DataFrame, List[str], List[str], List[str]]:
        """Parse fiber hinge state data for columns from Excel file.

        Returns:
            Tuple of (DataFrame, load_cases, stories, columns)

        Note:
            Only processes columns where Frame/Wall starts with 'C' (e.g., C2, C10).
            Stories list preserves exact order from Excel (typically bottom to top from ETABS).
            Returns raw row-based data with R2 and R3 rotation values.
        """
        df = self.read_fields(
            "Fiber Hinge States",
            ["Story", "Frame/Wall", "Unique Name", "Output Case", "R2", "R3"],
            numeric=["R2", "R3"],
        )

        # Filter only columns (Frame/Wall starts with 'C')
        df = df[df["Frame/Wall"].astype(str).str.startswith("C", na=False)].copy()

        # Get unique values
        unique_vals = self.get_unique_values(df, ["Output Case", "Story", "Frame/Wall"])
        load_cases = unique_vals["Output Case"]
        stories = unique_vals["Story"]
        columns_list = unique_vals["Frame/Wall"]  # Column identifiers like "C2", "C10"

        # Keep stories in Excel order (no reversal - maintain source order)

        return df, load_cases, stories, columns_list

    @staticmethod
    def _hinge_fields(value_field: str) -> List[str]:
        """Hinge States fields of one hinge family: the hinge identity plus its value column."""
        return [
            "Story",
            "Frame/Wall",
            "Unique Name",
            "Output Case",
            "Step Type",
            "Hinge",
            "Generated Hinge",
            "Rel Dist",
            value_field,
        ]

    def get_hinge_states(self) -> Tuple[pd.DataFrame, List[str], List[str], List[str]]:
        """Parse hinge state data for beams from Excel file.

        Returns:
            Tuple of (DataFrame, load_cases, stories, beams)

        Note:
            Only processes beams where Frame/Wall starts with 'B' (e.g., B19, B20).
            Stories list preserves exact order from Excel (typically bottom to top from ETABS).
            Returns raw row-based data with R3 Plastic rotation values.
        """
        df = self.read_fields(
            "Hinge States", self._hinge_fields("R3 Plastic"), numeric=["Rel Dist", "R3 Plastic"]
        )

        # Filter only beams (Frame/Wall starts with 'B')
        df = df[df["Frame/Wall"].astype(str).str.startswith("B", na=False)].copy()

        # Get unique values
        unique_vals = self.get_unique_values(df, ["Output Case", "Story", "Frame/Wall"])
        load_cases = unique_vals["Output Case"]
        stories = unique_vals["Story"]
        beams_list = unique_vals["Frame/Wall"]  # Beam identifiers like "B19", "B20"

        return df, load_cases, stories, beams_list

    def get_wall_shear_hinge_states(
        self,
    ) -> Tuple[pd.DataFrame, List[str], List[str], List[str]]:
        """Parse wall U2 plastic shear-hinge displacements from Hinge States.

        This path is deliberately separate from :meth:`get_hinge_states`, which
        remains beam-only and reads R3 Plastic rotations. Wall rows are selected
        by their ``W`` Frame/Wall prefix and retain hinge identity metadata.
        """
        df = self.read_fields(
            "Hinge States", self._hinge_fields("U2 Plastic"), numeric=["Rel Dist", "U2 Plastic"]
        )

        wall_names = df["Frame/Wall"].astype(str).str.upper()
        df = df[wall_names.str.startswith("W", na=False)].copy()

        unique_vals = self.get_unique_values(df, ["Output Case", "Story", "Frame/Wall"])
        return (
            df,
            unique_vals["Output Case"],
            unique_vals["Story"],
            unique_vals["Frame/Wall"],
        )

    def get_brace_axial_hinge_states(
        self,
    ) -> Tuple[pd.DataFrame, List[str], List[str], List[str]]:
        """Parse brace U1 plastic axial-hinge displacements from Hinge States.

        Brace rows are selected by their ``D`` Frame/Wall prefix.  This keeps
        them separate from wall U2 shear hinges and beam R3 rotation hinges,
        even though ETABS exports all three families on the same sheet.
        """
        df = self.read_fields(
            "Hinge States", self._hinge_fields("U1 Plastic"), numeric=["Rel Dist", "U1 Plastic"]
        )

        brace_names = df["Frame/Wall"].astype(str).str.upper()
        df = df[brace_names.str.startswith("D", na=False)].copy()

        unique_vals = self.get_unique_values(df, ["Output Case", "Story", "Frame/Wall"])
        return (
            df,
            unique_vals["Output Case"],
            unique_vals["Story"],
            unique_vals["Frame/Wall"],
        )

    def get_joint_reactions(self) -> Tuple[pd.DataFrame, List[str], List[str]]:
        """Parse joint FZ reaction Max/Min envelopes from Joint Reactions.

        Dedicated pile/spring reaction exports do not necessarily include a
        ``Fou`` sheet, so every joint present on this sheet is retained.
        """
        sheet = "Joint Reactions"
        if not self.validate_sheet_exists(sheet):
            return pd.DataFrame(), [], []

        df = self.read_fields(
            sheet,
            ["Story", "Label", "Unique Name", "Output Case", "Step Type", "FZ"],
            numeric=["FZ"],
        )
        if df.empty:
            return pd.DataFrame(), [], []

        df = df.dropna(subset=["Story", "Unique Name", "Output Case", "Step Type", "FZ"]).copy()
        for column in ("Story", "Label", "Unique Name", "Output Case", "Step Type"):
            df[column] = df[column].astype(str).str.strip()
        for column in ("Label", "Unique Name"):
            df[column] = df[column].str.replace(r"\.0$", "", regex=True)

        df = df[(df["Story"] != "") & (df["Unique Name"] != "") & (df["Output Case"] != "")]
        df = df[df["Step Type"].isin(["Max", "Min"])].copy()
        if df.empty:
            return pd.DataFrame(), [], []

        keys = ["Unique Name", "Output Case"]
        metadata = df.groupby(keys, sort=False, as_index=False).agg(
            {"Story": "first", "Label": "first"}
        )
        max_values = (
            df[df["Step Type"] == "Max"]
            .groupby(keys, sort=False, as_index=False)["FZ"]
            .max()
            .rename(columns={"FZ": "Max FZ"})
        )
        min_values = (
            df[df["Step Type"] == "Min"]
            .groupby(keys, sort=False, as_index=False)["FZ"]
            .min()
            .rename(columns={"FZ": "Min FZ"})
        )

        result = metadata.merge(max_values, on=keys, how="left").merge(
            min_values, on=keys, how="left"
        )
        result = result[
            [
                "Story",
                "Label",
                "Unique Name",
                "Output Case",
                "Max FZ",
                "Min FZ",
            ]
        ]
        load_cases = result["Output Case"].dropna().unique().tolist()
        unique_joints = result["Unique Name"].dropna().unique().tolist()
        return result, load_cases, unique_joints

    def get_soil_pressures(self) -> Tuple[pd.DataFrame, List[str], List[str]]:
        """Parse soil pressure data from 'Soil Pressures' sheet.

        Returns:
            Tuple of (DataFrame, load_cases, unique_elements)

        Note:
            Computes minimum soil pressure per (Unique Name, Output Case).
            Each unique name represents a foundation shell element with multiple joints.
            Returns aggregated data: one row per (Shell Object, Unique Name, Output Case) with minimum pressure.
        """
        df = self.read_fields(
            "Soil Pressures",
            ["Shell Object", "Unique Name", "Output Case", "Step Type", "Soil Pressure"],
            numeric=["Soil Pressure"],
        )

        # Filter to only Min step type (discard Max entries with value 1)
        df = df[df["Step Type"] == "Min"].copy()

        # Min soil pressure per (Shell Object, Unique Name, Output Case)
        grp = df.groupby(["Shell Object", "Unique Name", "Output Case"], as_index=False)[
            "Soil Pressure"
        ].min()
        self._require_minimum(grp, "Soil Pressures", "Soil Pressure")

        # Get unique values
        load_cases = grp["Output Case"].unique().tolist()
        unique_elements = grp["Unique Name"].unique().tolist()

        return grp, load_cases, unique_elements

    def _require_minimum(self, grp: pd.DataFrame, sheet_name: str, field: str) -> None:
        """Raise when an element's Min rows all leave `field` blank: the minimum is stored."""
        blank = grp[grp[field].isna()]
        if not blank.empty:
            first = blank.iloc[0]
            raise ValueError(
                f"{self.file_path.name}, sheet '{sheet_name}', column '{field}': every Min row of"
                f" '{first['Unique Name']}' in '{first['Output Case']}' is blank"
                f" ({len(blank)} such element/case pair(s))"
            )

    def get_explicit_foundation_joints(self) -> List[str]:
        """Return the workbook's manual Fou list, if populated."""
        return read_foundation_joint_list(self._get_excel_file())

    def get_foundation_joints(self) -> List[str]:
        """Identify foundation joints for vertical displacement analysis.

        Resolution order:
        1. If a ``Fou`` / ``FOU`` sheet exists and is non-empty, use it
           (backwards-compatible).
        2. Otherwise, auto-detect from the ``Joint Displacements`` sheet
           using :func:`detect_foundation_joints`.

        Returns:
            List of unique joint names (strings) to monitor for vertical
            displacements.
        """
        joint_names = self.get_explicit_foundation_joints()
        if joint_names:
            return joint_names

        # --- Priority 2: auto-detect from Joint Displacements ------------
        if self.validate_sheet_exists("Joint Displacements"):
            try:
                jd_df = self._load_joint_displacements_full()
                return detect_foundation_joints(jd_df)
            except Exception:
                logger.debug(
                    "Auto-detection of foundation joints failed",
                    exc_info=True,
                )

        return []

    def get_vertical_displacements(
        self, foundation_joints: Optional[List[str]] = None
    ) -> Tuple[pd.DataFrame, List[str], List[str]]:
        """Parse vertical displacement data from 'Joint Displacements' sheet.

        Filters to supplied joints, a populated Fou list, or auto-detected joints.

        Args:
            foundation_joints: Optional list of joint names to filter. If None, resolve from the workbook.

        Returns:
            Tuple of (DataFrame, load_cases, unique_joints)

        Note:
            Computes minimum vertical displacement (Uz) per (Unique Name, Output Case).
            Each unique name represents a specific joint at a foundation location.
            Returns aggregated data: one row per (Story, Label, Unique Name, Output Case) with minimum Uz.
        """
        # Resolve workbook joints unless a shared list was supplied.
        if foundation_joints is None:
            foundation_joints = self.get_foundation_joints()

        if not foundation_joints:
            return pd.DataFrame(), [], []

        df = self._load_joint_displacements_full()

        # Convert Unique Name to string and filter to foundation joints only
        df["Unique Name"] = normalize_joint_names(df["Unique Name"])
        df = df[df["Unique Name"].isin(foundation_joints)].copy()

        if df.empty:
            return pd.DataFrame(), [], []

        # Filter to only Min step type (get minimum vertical displacement)
        df = df[df["Step Type"] == "Min"].copy()

        # Min Uz per (Unique Name, Output Case) ONLY
        # The database unique constraint is on (project_id, result_set_id, unique_name, load_case_id)
        # so we must not include Story/Label in groupby to avoid duplicate key errors
        # Keep first Story and Label for reference (they should be consistent per joint)
        grp = df.groupby(["Unique Name", "Output Case"], as_index=False).agg(
            {
                "Uz": "min",
                "Story": "first",  # Keep first Story for reference
                "Label": "first",  # Keep first Label for reference
            }
        )

        self._require_minimum(grp, "Joint Displacements", "Uz")

        # Rename Uz column to match expected format
        grp = grp.rename(columns={"Uz": "Min Uz"})

        # Get unique values
        load_cases = grp["Output Case"].unique().tolist()
        unique_joints = grp["Unique Name"].unique().tolist()

        return grp, load_cases, unique_joints

    def get_joint_displacements(self) -> Tuple[pd.DataFrame, List[str], List[str]]:
        """Parse per-joint displacements from the 'Joint Displacements' sheet.

        Returns:
            Tuple of (DataFrame, load_cases, unique_joints)

        Note:
            ETABS writes separate Max/Min step rows; the larger magnitude per
            (Unique Name, Output Case) is kept for each direction, in mm.
            Covers every joint on the sheet - :meth:`get_vertical_displacements`
            is the foundation-only Uz view, :meth:`get_floor_displacements` the
            story-level one.
        """
        if not self.validate_sheet_exists("Joint Displacements"):
            return pd.DataFrame(), [], []

        df = self._load_joint_displacements_full()
        if df.empty:
            return pd.DataFrame(), [], []

        df["Unique Name"] = df["Unique Name"].astype(str)
        df["Story"] = df["Story"].astype(str)
        df["Label"] = df["Label"].astype(str)
        df["Output Case"] = df["Output Case"].astype(str)

        # Magnitude only - Min rows carry the negative peak of the same envelope
        df["Ux"] = df["Ux"].abs()
        df["Uy"] = df["Uy"].abs()

        grp = (
            df.groupby(["Unique Name", "Output Case"], as_index=False)
            .agg(
                {
                    "Ux": "max",
                    "Uy": "max",
                    "Story": "first",
                    "Label": "first",
                }
            )
            .rename(columns={"Ux": "Max Disp X", "Uy": "Max Disp Y"})
        )

        grp = grp.dropna(subset=["Max Disp X", "Max Disp Y"])
        if grp.empty:
            return pd.DataFrame(), [], []

        load_cases = grp["Output Case"].unique().tolist()
        unique_joints = grp["Unique Name"].unique().tolist()

        return grp, load_cases, unique_joints

    # Sheet names ETABS uses for absolute joint accelerations, in preference order
    JOINT_ACCELERATION_SHEETS = ("Joint Accelerations - Absolute", "Joint Accelerations")

    # mm/sec2 -> g (same conversion used for the global diaphragm accelerations)
    GRAVITY_MM_S2 = 9810

    def get_joint_accelerations(self) -> Tuple[pd.DataFrame, List[str], List[str]]:
        """Parse joint acceleration data from the 'Joint Accelerations - Absolute' sheet.

        Returns:
            Tuple of (DataFrame, load_cases, unique_joints)

        Note:
            ETABS writes separate Max/Min step rows in mm/sec2. The larger
            magnitude per (Unique Name, Output Case) is kept for each direction
            and converted to g, matching the global acceleration handling.
            Returns one row per (Story, Label, Unique Name, Output Case).
        """
        sheet = next(
            (name for name in self.JOINT_ACCELERATION_SHEETS if self.validate_sheet_exists(name)),
            None,
        )
        if sheet is None:
            return pd.DataFrame(), [], []

        df = self.read_fields(
            sheet,
            ["Story", "Label", "Unique Name", "Output Case", "Step Type", "UX", "UY"],
            numeric=["UX", "UY"],
        )

        df["Unique Name"] = df["Unique Name"].astype(str)
        df["Story"] = df["Story"].astype(str)
        df["Label"] = df["Label"].astype(str)
        df["Output Case"] = df["Output Case"].astype(str)

        # Magnitude only - Min rows carry the negative peak of the same envelope
        df["UX"] = df["UX"].abs()
        df["UY"] = df["UY"].abs()

        grp = (
            df.groupby(["Unique Name", "Output Case"], as_index=False)
            .agg(
                {
                    "UX": "max",
                    "UY": "max",
                    "Story": "first",
                    "Label": "first",
                }
            )
            .rename(columns={"UX": "Max Accel X", "UY": "Max Accel Y"})
        )

        for column in ("Max Accel X", "Max Accel Y"):
            grp[column] = (grp[column] / self.GRAVITY_MM_S2).round(3)

        load_cases = grp["Output Case"].unique().tolist()
        unique_joints = grp["Unique Name"].unique().tolist()

        return grp, load_cases, unique_joints

    def get_joint_drifts(self) -> Tuple[pd.DataFrame, List[str], List[str]]:
        """Parse joint drift data from 'Joint Drifts' sheet.

        Returns:
            Tuple of (DataFrame, load_cases, unique_joints)

        Note:
            Computes maximum Drift X, Drift Y, and combined Max Drift per (Unique Name, Output Case).
            Each unique name represents a specific joint.
            Returns aggregated data: one row per (Story, Label, Unique Name, Output Case) with maximum drift.
        """
        sheet = "Joint Drifts"

        if not self.validate_sheet_exists(sheet):
            return pd.DataFrame(), [], []

        df = self.read_fields(
            sheet,
            [
                "Story",
                "Label",
                "Unique Name",
                "Output Case",
                "Step Type",
                "Disp X",
                "Disp Y",
                "Drift X",
                "Drift Y",
            ],
            numeric=["Disp X", "Disp Y", "Drift X", "Drift Y"],
        )

        df["Unique Name"] = df["Unique Name"].astype(str)
        df["Story"] = df["Story"].astype(str)
        df["Label"] = df["Label"].astype(str)
        df["Output Case"] = df["Output Case"].astype(str)

        df["Drift X"] = df["Drift X"].abs()
        df["Drift Y"] = df["Drift Y"].abs()

        grp = (
            df.groupby(["Unique Name", "Output Case"], as_index=False)
            .agg(
                {
                    "Drift X": "max",
                    "Drift Y": "max",
                    "Story": "first",
                    "Label": "first",
                    "Disp X": "first",
                    "Disp Y": "first",
                }
            )
            .rename(columns={"Drift X": "Max Drift X", "Drift Y": "Max Drift Y"})
        )

        grp["Max Drift"] = grp[["Max Drift X", "Max Drift Y"]].max(axis=1)

        load_cases = grp["Output Case"].unique().tolist()
        unique_joints = grp["Unique Name"].unique().tolist()

        return grp, load_cases, unique_joints
