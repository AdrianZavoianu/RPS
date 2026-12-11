"""Service helpers for report data queries."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Callable, Optional

from sqlalchemy.orm import Session


def _scoped_rotation_records(session: Session, model, project_id: int, result_set_id: int):
    """Rotation rows of one result set, with the scope rule the views and exports use.

    Rows without a category (pushover imports before plan R9) count only while the result set
    has no scoped rows of this type.
    """
    from database.models import Element, LoadCase, ResultCategory, Story
    from services.result_service.rotation_builder import result_set_scope

    return (
        session.query(model, LoadCase, Story, Element)
        .join(LoadCase, model.load_case_id == LoadCase.id)
        .join(Story, model.story_id == Story.id)
        .join(Element, model.element_id == Element.id)
        .outerjoin(ResultCategory, model.result_category_id == ResultCategory.id)
        .filter(Story.project_id == project_id, result_set_scope(model, result_set_id))
        .order_by(Story.sort_order, Element.name, LoadCase.name)
        .all()
    )


class ReportingDataService:
    """Provide report-focused data retrieval using short-lived sessions."""

    def __init__(self, session_factory: Callable[[], Session]):
        self._session_factory = session_factory

    @contextmanager
    def _session_scope(self):
        session = self._session_factory()
        try:
            yield session
        finally:
            session.close()

    def get_beam_rotation_data(
        self,
        project_id: int,
        result_set_id: int,
        analysis_context: str,
    ) -> Optional[dict]:
        """Fetch beam rotation data for reporting."""
        import pandas as pd
        from database.models import BeamRotation

        with self._session_scope() as session:
            records = _scoped_rotation_records(session, BeamRotation, project_id, result_set_id)

        if not records:
            return None

        data_dict = {}
        plot_data_max = []
        plot_data_min = []

        for rotation, load_case, story, element in records:
            step_type = getattr(rotation, "step_type", None)
            rotation_value = rotation.r3_plastic * 100.0

            if step_type == "Max":
                plot_data_max.append((story.name, story.sort_order or 0, rotation_value))
            elif step_type == "Min":
                plot_data_min.append((story.name, story.sort_order or 0, rotation_value))
            else:
                plot_data_max.append((story.name, story.sort_order or 0, rotation_value))
                plot_data_min.append((story.name, story.sort_order or 0, rotation_value))

            key = (
                story.name,
                element.name,
                rotation.generated_hinge or "",
                rotation.rel_dist or 0.0,
                step_type or "",
            )
            entry = data_dict.setdefault(
                key,
                {
                    "Story": story.name,
                    "StoryOrder": story.sort_order or 0,
                    "Frame/Wall": element.name,
                    "Hinge": rotation.hinge or "",
                },
            )
            entry[load_case.name] = rotation_value

        df = pd.DataFrame(list(data_dict.values()))
        if df.empty:
            return None

        meta_cols = ["Story", "StoryOrder", "Frame/Wall", "Hinge"]
        load_case_cols = [c for c in df.columns if c not in meta_cols]

        if not load_case_cols:
            return None

        numeric_df = df[load_case_cols].apply(pd.to_numeric, errors="coerce")
        if analysis_context != "Pushover":
            df["Avg"] = numeric_df.mean(axis=1)
        df["Max"] = numeric_df.max(axis=1)
        df["Min"] = numeric_df.min(axis=1)

        df["_abs_avg"] = numeric_df.abs().mean(axis=1)
        top_10_df = df.nlargest(10, "_abs_avg").copy()

        df = df.drop(columns=["_abs_avg"])
        top_10_df = top_10_df.drop(columns=["_abs_avg"])

        stories_df = df[["Story", "StoryOrder"]].drop_duplicates().sort_values("StoryOrder")
        story_names = list(reversed(stories_df["Story"].tolist()))

        return {
            "all_data": df,
            "top_10": top_10_df,
            "load_cases": load_case_cols,
            "stories": story_names,
            "plot_data_max": plot_data_max,
            "plot_data_min": plot_data_min,
        }

    def get_column_rotation_data(
        self,
        project_id: int,
        result_set_id: int,
        analysis_context: str,
    ) -> Optional[dict]:
        """Fetch column rotation data for reporting."""
        import pandas as pd
        from database.models import ColumnRotation

        with self._session_scope() as session:
            records = _scoped_rotation_records(session, ColumnRotation, project_id, result_set_id)

        if not records:
            return None

        data_dict = {}
        plot_data_max = []
        plot_data_min = []

        for rotation, load_case, story, element in records:
            if rotation.max_rotation is not None:
                rotation_value_max = rotation.max_rotation * 100.0
                plot_data_max.append((story.name, story.sort_order or 0, rotation_value_max))
            if rotation.min_rotation is not None:
                rotation_value_min = rotation.min_rotation * 100.0
                plot_data_min.append((story.name, story.sort_order or 0, rotation_value_min))

            if (
                rotation.max_rotation is None
                and rotation.min_rotation is None
                and rotation.rotation is not None
            ):
                rotation_value = rotation.rotation * 100.0
                plot_data_max.append((story.name, story.sort_order or 0, rotation_value))
                plot_data_min.append((story.name, story.sort_order or 0, rotation_value))

            table_value = None
            if rotation.max_rotation is not None and rotation.min_rotation is not None:
                if abs(rotation.max_rotation) >= abs(rotation.min_rotation):
                    table_value = rotation.max_rotation * 100.0
                else:
                    table_value = rotation.min_rotation * 100.0
            elif rotation.max_rotation is not None:
                table_value = rotation.max_rotation * 100.0
            elif rotation.min_rotation is not None:
                table_value = rotation.min_rotation * 100.0
            elif rotation.rotation is not None:
                table_value = rotation.rotation * 100.0

            key = (story.name, element.name, rotation.direction or "R3")
            entry = data_dict.setdefault(
                key,
                {
                    "Story": story.name,
                    "StoryOrder": story.sort_order or 0,
                    "Column": element.name,
                    "Dir": rotation.direction or "R3",
                },
            )
            entry[load_case.name] = table_value

        df = pd.DataFrame(list(data_dict.values()))
        if df.empty:
            return None

        meta_cols = ["Story", "StoryOrder", "Column", "Dir"]
        load_case_cols = [c for c in df.columns if c not in meta_cols]

        if not load_case_cols:
            return None

        numeric_df = df[load_case_cols].apply(pd.to_numeric, errors="coerce")
        if analysis_context != "Pushover":
            df["Avg"] = numeric_df.mean(axis=1)
        df["Max"] = numeric_df.max(axis=1)
        df["Min"] = numeric_df.min(axis=1)

        df["_abs_avg"] = numeric_df.abs().mean(axis=1)
        top_10_df = df.nlargest(10, "_abs_avg").copy()

        df = df.drop(columns=["_abs_avg"])
        top_10_df = top_10_df.drop(columns=["_abs_avg"])

        stories_df = df[["Story", "StoryOrder"]].drop_duplicates().sort_values("StoryOrder")
        story_names = list(reversed(stories_df["Story"].tolist()))

        return {
            "all_data": df,
            "top_10": top_10_df,
            "load_cases": load_case_cols,
            "stories": story_names,
            "plot_data_max": plot_data_max,
            "plot_data_min": plot_data_min,
        }

    def _get_generic_element_data(
        self,
        project_id: int,
        result_set_id: int,
        analysis_context: str,
        model_cls,
        value_field: str,
        max_field: str,
        min_field: str,
        element_label: str,
        dir_field: Optional[str] = None,
        multiplier: float = 1.0,
        hinges: bool = False,
    ) -> Optional[dict]:
        """Top 10 table and story scatter of an element result.

        One table row per story, element and direction; with `hinges`, per story, element and
        generated hinge (an element can carry several hinges, told apart by the generated hinge
        and its relative distance, as beam hinges are), shown in a "Hinge" column.
        """
        import pandas as pd
        from database.models import LoadCase, Story, Element, ResultCategory
        from services.result_service.rotation_builder import result_set_scope

        with self._session_scope() as session:
            base_query = (
                session.query(model_cls, LoadCase, Story, Element)
                .join(LoadCase, getattr(model_cls, "load_case_id") == LoadCase.id)
                .join(Story, getattr(model_cls, "story_id") == Story.id)
                .join(Element, getattr(model_cls, "element_id") == Element.id)
            )

            if analysis_context == "Pushover":
                records = (
                    base_query.outerjoin(
                        ResultCategory,
                        getattr(model_cls, "result_category_id") == ResultCategory.id,
                    )
                    .filter(
                        Story.project_id == project_id, result_set_scope(model_cls, result_set_id)
                    )
                    .order_by(Story.sort_order, Element.name, LoadCase.name)
                    .all()
                )
            else:
                records = (
                    base_query.join(
                        ResultCategory,
                        getattr(model_cls, "result_category_id") == ResultCategory.id,
                    )
                    .filter(
                        Story.project_id == project_id,
                        ResultCategory.result_set_id == result_set_id,
                    )
                    .order_by(Story.sort_order, Element.name, LoadCase.name)
                    .all()
                )

        if not records:
            return None

        tag_column = "Hinge" if hinges else "Dir"
        data_dict = {}
        plot_data_max = []
        plot_data_min = []

        for record_tuple in records:
            record_obj, load_case, story, element = record_tuple
            val = getattr(record_obj, value_field, None)
            max_val = getattr(record_obj, max_field, None)
            min_val = getattr(record_obj, min_field, None)

            if max_val is not None:
                max_v = max_val * multiplier
                plot_data_max.append((story.name, story.sort_order or 0, max_v))
            if min_val is not None:
                min_v = min_val * multiplier
                plot_data_min.append((story.name, story.sort_order or 0, min_v))

            if max_val is None and min_val is None and val is not None:
                v = val * multiplier
                plot_data_max.append((story.name, story.sort_order or 0, v))
                plot_data_min.append((story.name, story.sort_order or 0, v))

            table_value = None
            if max_val is not None and min_val is not None:
                if abs(max_val) >= abs(min_val):
                    table_value = max_val * multiplier
                else:
                    table_value = min_val * multiplier
            elif max_val is not None:
                table_value = max_val * multiplier
            elif min_val is not None:
                table_value = min_val * multiplier
            elif val is not None:
                table_value = val * multiplier

            if hinges:
                tag = record_obj.generated_hinge
                key = (story.name, element.name, tag, record_obj.rel_dist)
            else:
                tag = getattr(record_obj, dir_field, "") if dir_field else ""
                key = (story.name, element.name, tag)

            entry = data_dict.setdefault(
                key,
                {
                    "Story": story.name,
                    "StoryOrder": story.sort_order or 0,
                    element_label: element.name,
                    tag_column: tag,
                },
            )
            entry[load_case.name] = table_value

        df = pd.DataFrame(list(data_dict.values()))
        if df.empty:
            return None

        meta_cols = ["Story", "StoryOrder", element_label, tag_column]
        load_case_cols = [c for c in df.columns if c not in meta_cols]

        if not load_case_cols:
            return None

        numeric_df = df[load_case_cols].apply(pd.to_numeric, errors="coerce")
        if analysis_context != "Pushover":
            df["Avg"] = numeric_df.mean(axis=1)
        df["Max"] = numeric_df.max(axis=1)
        df["Min"] = numeric_df.min(axis=1)

        df["_abs_avg"] = numeric_df.abs().mean(axis=1)
        top_10_df = df.nlargest(10, "_abs_avg").copy()

        df = df.drop(columns=["_abs_avg"])
        top_10_df = top_10_df.drop(columns=["_abs_avg"])

        stories_df = df[["Story", "StoryOrder"]].drop_duplicates().sort_values("StoryOrder")
        story_names = list(reversed(stories_df["Story"].tolist()))

        return {
            "all_data": df,
            "top_10": top_10_df,
            "load_cases": load_case_cols,
            "stories": story_names,
            "plot_data_max": plot_data_max,
            "plot_data_min": plot_data_min,
        }

    def get_wall_shear_hinge_data(
        self, project_id: int, result_set_id: int, analysis_context: str
    ) -> Optional[dict]:
        """Wall U2 plastic shear-hinge displacements, mm."""
        from database.models import WallShearHinge

        return self._get_generic_element_data(
            project_id,
            result_set_id,
            analysis_context,
            WallShearHinge,
            "displacement",
            "max_displacement",
            "min_displacement",
            "Wall",
            hinges=True,
        )

    def get_brace_axial_hinge_data(
        self, project_id: int, result_set_id: int, analysis_context: str
    ) -> Optional[dict]:
        """Brace U1 plastic axial-hinge displacements, mm."""
        from database.models import BraceAxialHinge

        return self._get_generic_element_data(
            project_id,
            result_set_id,
            analysis_context,
            BraceAxialHinge,
            "displacement",
            "max_displacement",
            "min_displacement",
            "Brace",
            hinges=True,
        )

    def get_wall_shear_data(
        self, project_id: int, result_set_id: int, analysis_context: str
    ) -> Optional[dict]:
        from database.models import WallShear

        return self._get_generic_element_data(
            project_id,
            result_set_id,
            analysis_context,
            WallShear,
            "force",
            "max_force",
            "min_force",
            "Wall",
            "direction",
            1.0,
        )

    def get_quad_rotation_data(
        self, project_id: int, result_set_id: int, analysis_context: str
    ) -> Optional[dict]:
        from database.models import QuadRotation

        return self._get_generic_element_data(
            project_id,
            result_set_id,
            analysis_context,
            QuadRotation,
            "rotation",
            "max_rotation",
            "min_rotation",
            "Quad",
            "direction",
            100.0,
        )

    def get_column_shear_data(
        self, project_id: int, result_set_id: int, analysis_context: str
    ) -> Optional[dict]:
        from database.models import ColumnShear

        return self._get_generic_element_data(
            project_id,
            result_set_id,
            analysis_context,
            ColumnShear,
            "force",
            "max_force",
            "min_force",
            "Column",
            "direction",
            1.0,
        )

    def get_column_axial_data(
        self, project_id: int, result_set_id: int, analysis_context: str
    ) -> Optional[dict]:
        from database.models import ColumnAxial

        # ColumnAxial doesn't have direction, it has location but we can leave it empty or map it. There is no 'axial' field, just min/max.
        # It's better to just pass max_axial and min_axial. We can pass "min_axial" as the value field fallback.
        return self._get_generic_element_data(
            project_id,
            result_set_id,
            analysis_context,
            ColumnAxial,
            "max_axial",
            "max_axial",
            "min_axial",
            "Column",
            None,
            1.0,
        )

    def get_brace_axial_data(
        self, project_id: int, result_set_id: int, analysis_context: str
    ) -> Optional[dict]:
        from database.models import BraceAxial

        return self._get_generic_element_data(
            project_id,
            result_set_id,
            analysis_context,
            BraceAxial,
            "max_axial",
            "max_axial",
            "min_axial",
            "Brace",
            None,
            1.0,
        )
