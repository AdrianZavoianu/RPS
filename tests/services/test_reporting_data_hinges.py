"""Report hinge sections keep one table row per hinge.

An element can carry several hinges in one story; the generic element key (story, element,
direction) would let the last hinge overwrite the others, so hinge rows are keyed by the
generated hinge and its relative distance, as beam hinges are.
"""

from __future__ import annotations

import pytest
from sqlalchemy.orm import sessionmaker

from database.models import (
    BraceAxialHinge,
    Element,
    LoadCase,
    ResultCategory,
    ResultSet,
    Story,
    WallShearHinge,
)
from services.reporting_data import ReportingDataService

# (generated hinge, relative distance, displacement by load case, max, min) per hinge
HINGES = [
    ("H1", 0.0, {"TH01": (4.0, 4.0, -1.5), "TH02": (6.0, 2.0, -6.0)}),
    ("H2", 1.0, {"TH01": (9.0, 9.0, -3.0), "TH02": (7.5, 7.5, -0.5)}),
]


@pytest.mark.parametrize(
    "model, element_type, method, element_label",
    [
        (WallShearHinge, "Wall", "get_wall_shear_hinge_data", "Wall"),
        (BraceAxialHinge, "Brace", "get_brace_axial_hinge_data", "Brace"),
    ],
)
def test_hinges_of_one_element_keep_their_own_rows(
    db_session, in_memory_engine, sample_project, model, element_type, method, element_label
):
    story = Story(project_id=sample_project.id, name="L1", sort_order=0)
    element = Element(
        project_id=sample_project.id, element_type=element_type, name="E1", unique_name="E1"
    )
    cases = {name: LoadCase(project_id=sample_project.id, name=name) for name in ("TH01", "TH02")}
    result_set = ResultSet(project_id=sample_project.id, name="DES", analysis_type="NLTHA")
    db_session.add_all([story, element, result_set, *cases.values()])
    db_session.flush()
    category = ResultCategory(
        result_set_id=result_set.id, category_name="Envelopes", category_type="Elements"
    )
    db_session.add(category)
    db_session.flush()
    for generated_hinge, rel_dist, by_case in HINGES:
        for case_name, (displacement, max_disp, min_disp) in by_case.items():
            db_session.add(
                model(
                    element_id=element.id,
                    story_id=story.id,
                    load_case_id=cases[case_name].id,
                    result_category_id=category.id,
                    hinge="HingeProp",
                    generated_hinge=generated_hinge,
                    rel_dist=rel_dist,
                    displacement=displacement,
                    max_displacement=max_disp,
                    min_displacement=min_disp,
                )
            )
    db_session.commit()
    service = ReportingDataService(sessionmaker(bind=in_memory_engine))

    data = getattr(service, method)(sample_project.id, result_set.id, "NLTHA")

    table = data["all_data"].sort_values("Hinge")
    assert list(table.columns) == [
        "Story",
        "StoryOrder",
        element_label,
        "Hinge",
        "TH01",
        "TH02",
        "Avg",
        "Max",
        "Min",
    ]
    # Each load case shows the larger-magnitude envelope of its hinge, signed
    assert table[["Hinge", "TH01", "TH02"]].values.tolist() == [
        ["H1", 4.0, -6.0],
        ["H2", 9.0, 7.5],
    ]
    assert sorted(value for _, _, value in data["plot_data_max"]) == [2.0, 4.0, 7.5, 9.0]
    assert sorted(value for _, _, value in data["plot_data_min"]) == [-6.0, -3.0, -1.5, -0.5]
