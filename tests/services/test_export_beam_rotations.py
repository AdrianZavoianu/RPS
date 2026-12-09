"""Both beam rotation exports write one table (plan R17).

The per-type export sorted the load-case columns while the project workbook kept import order;
pushover sets import X cases before Y cases, so the two disagreed. Both now use import order,
like every other exported table.
"""

from contextlib import contextmanager

import pandas as pd

from database.models import BeamRotation, Element, LoadCase, ResultSet, Story
from processing.pushover.pushover_base_importer import pushover_category_id
from services.export.discovery import ExportDiscovery
from services.export.service import ExportService

CASES = ["Push Uniform X", "Push Modal Y"]  # import order; sorted order is the reverse


def _seed(session, project_id, analysis_type):
    result_set = ResultSet(project_id=project_id, name=analysis_type, analysis_type=analysis_type)
    beam = Element(project_id=project_id, name="B1", element_type="Beam")
    stories = [Story(project_id=project_id, name=name, sort_order=i) for i, name in enumerate("LR")]
    cases = [LoadCase(project_id=project_id, name=name) for name in CASES]
    session.add_all([result_set, beam, *stories, *cases])
    session.flush()
    category = pushover_category_id(session, result_set.id, "Elements")
    for story in reversed(stories):  # source order differs from story order
        for step, sign in (("Max", 1), ("Min", -1)):
            for i, case in enumerate(cases):
                session.add(
                    BeamRotation(
                        element_id=beam.id,
                        story_id=story.id,
                        load_case_id=case.id,
                        result_category_id=category,
                        frame_unique_name="101",
                        step_type=step,
                        hinge="H1",
                        generated_hinge="G1",
                        rel_dist=0.0,
                        r3_plastic=sign * (i + 1) * 0.01,
                        story_sort_order=story.sort_order,
                    )
                )
    session.flush()
    return result_set.id


def _exports(session, result_set_id):
    class Context:
        @contextmanager
        def session(self):
            yield session

    per_type = ExportService(Context(), None).get_element_export_dataframe(
        "BeamRotations_R3Plastic", result_set_id
    )
    written = {}
    discovery = ExportDiscovery(None, Context())
    discovery._write_dataframe = lambda writer, df, name: written.setdefault(name, df) is None
    assert discovery._export_beam_rotations_wide(
        session, None, result_set_id, {"element": []}, False, None
    )
    [workbook] = written.values()
    return per_type, workbook


def test_pushover_beam_exports_agree_and_keep_import_order(db_session, sample_project):
    per_type, workbook = _exports(db_session, _seed(db_session, sample_project.id, "Pushover"))

    pd.testing.assert_frame_equal(per_type, workbook)
    assert per_type.columns[7:].tolist() == CASES
    assert per_type[["Story", "Step Type"]].values.tolist() == [
        ["L", "Max"],
        ["L", "Min"],
        ["R", "Max"],
        ["R", "Min"],
    ]
    assert per_type[CASES].values.tolist()[1] == [-0.01, -0.02]


def test_nltha_beam_exports_add_the_summary(db_session, sample_project):
    per_type, workbook = _exports(db_session, _seed(db_session, sample_project.id, "NLTHA"))

    pd.testing.assert_frame_equal(per_type, workbook)
    assert per_type.columns[7:].tolist() == [*CASES, "Avg", "Max", "Min"]
    assert per_type.iloc[0][["Avg", "Max", "Min"]].tolist() == [0.015, 0.02, 0.01]
