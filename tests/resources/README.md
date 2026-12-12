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
workspace `RPS_LOCAL_DATA` (default `C:\SoftDev\RPS-reference`) under `test_input/`, and
`tests/conftest.py` records their sha256 fingerprints. Tests that need a full workbook
take the `project_workbook` fixture: it skips with the missing path when the file is
absent and fails when its bytes no longer match the fingerprint.

Committed CI fixtures are trimmed from those workbooks: each keeps a table's three header
rows and the rows of a few load cases and of its first stories, elements or joints, and
drops every other sheet (Program Control carries the ETABS licence number).

| Fixture | Source | Builder |
|---|---|---|
| `nltha/joint_results_trimmed.xlsx` | Joint Drifts (40QD), Joint Accelerations (DER_FA): two joints, TH01-TH02 | `build_joint_results_fixture.py` |
| `nltha/global_trimmed.xlsx` | 160Wil Story Drifts: four stories, TH01-TH02 | `build_trimmed_fixtures.py` |
| `nltha/joint_displacements_trimmed.xlsx` | 711Vic DES180 Joint Displacements: six joints, TH01-TH02 | `build_trimmed_fixtures.py` |
| `nltha/braces_trimmed.xlsx` | 7Bryce brace forces: first three story/brace groups, all cases | `build_trimmed_fixtures.py` |
| `pushover/push_trimmed.xlsx` | 711Vic pushover Story Drifts/Forces (four stories), Fiber Hinge States and column forces (three elements): Push Modal X, Push Uniform X, Push Modal Y | `build_trimmed_fixtures.py` |

Rebuild with `pipenv run python tests/resources/<builder>`. `nltha/sample_des.xlsx` and
`pushover/sample_push.xlsx` are synthetic and not in the ETABS table layout (read with
pandas only).
