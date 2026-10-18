# Test Resources (Golden Fixtures)

This directory contains golden data fixtures for integration and regression testing.

## Purpose

Golden fixtures provide known-good data for:
- Import/export regression tests
- Parser validation
- Cache verification
- End-to-end workflows

## Structure

```
tests/resources/
├── README.md           # This file
├── nltha/              # NLTHA analysis fixtures
│   ├── sample_des.xlsx # Sample DES result file
│   └── expected/       # Expected parsed outputs
├── pushover/           # Pushover analysis fixtures
│   ├── sample_push.xlsx
│   └── expected/
└── projects/           # Sample project databases
    └── test_project.db
```

## Creating Fixtures

### Excel Fixtures

Minimal Excel files with representative data:
- Include header row and units row
- Include at least 2 stories, 2 load cases
- Include at least 2 elements per type

### Expected Output Fixtures

JSON files with expected parsed results:
- Use `json.dumps(df.to_dict(), indent=2)` for DataFrames
- Include metadata (row counts, column names)

## Usage in Tests

```python
import pytest
from pathlib import Path

RESOURCES = Path(__file__).parent / "resources"

@pytest.fixture
def sample_nltha_file():
    return RESOURCES / "nltha" / "sample_des.xlsx"

def test_parser_produces_expected_output(sample_nltha_file):
    parser = ExcelParser(sample_nltha_file)
    result = parser.parse_story_drifts()

    # Compare against expected
    expected = load_expected("nltha/expected/story_drifts.json")
    assert result.shape == expected["shape"]
```

## Maintenance

- Update fixtures when data format changes
- Keep fixtures minimal (few rows) for fast tests
- Document any special cases in fixture comments

## Project Workbooks

Full ETABS exports from real projects are not committed. They live in the data
workspace `RPS_DATA_DIR` (default `C:\SoftDev\RPS_Data`) under `test_input/`, and
`tests/conftest.py` records their sha256 fingerprints. Tests that need a full workbook
take the `project_workbook` fixture: it skips with the missing path when the file is
absent and fails when its bytes no longer match the fingerprint.

`nltha/joint_results_trimmed.xlsx` is the committed CI fixture for joint drifts and
joint accelerations: the three header rows plus the Max/Min rows of two joints for
TH01 and TH02 from each workbook, without the Program Control sheet. Rebuild it with
`pipenv run python tests/resources/build_joint_results_fixture.py`.
