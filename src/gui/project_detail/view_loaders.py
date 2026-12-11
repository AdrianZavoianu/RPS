"""View loader facade for ProjectDetailWindow, and the view each tree selection shows."""

from functools import partial

from .loaders.standard import (
    load_standard_dataset,
    load_element_dataset,
    load_maxmin_dataset,
    load_element_maxmin_dataset,
)
from .loaders.rotations import (
    POINT_VIEWS,
    load_point_view,
    load_beam_rotations_table,
    load_brace_axials_table,
)
from .loaders.comparisons import (
    COMPARISON_POINT_VIEWS,
    load_comparison_point_view,
    load_comparison_joint_scatter,
)
from .loaders.foundation import (
    STORY_JOINT_VIEWS,
    load_joint_plot,
    load_joint_table,
    load_story_joint_plot,
    load_story_joint_table,
    reload_story_joint_view,
)
from .loaders.pushover import (
    load_pushover_curve,
    load_all_pushover_curves,
)
from .loaders.time_series import load_time_series_global
from .loaders.combined import load_combined_responses
from .loaders.summary import load_result_set_summary

__all__ = [
    "load_standard_dataset",
    "load_element_dataset",
    "load_maxmin_dataset",
    "load_element_maxmin_dataset",
    "load_point_view",
    "load_beam_rotations_table",
    "load_brace_axials_table",
    "COMPARISON_POINT_VIEWS",
    "load_comparison_point_view",
    "load_comparison_joint_scatter",
    "load_joint_plot",
    "load_joint_table",
    "load_story_joint_plot",
    "load_story_joint_table",
    "reload_story_joint_view",
    "load_pushover_curve",
    "load_all_pushover_curves",
    "load_time_series_global",
    "load_combined_responses",
    "load_result_set_summary",
    "SELECTION_VIEWS",
]


def _selection_views() -> dict:
    """Tree result type -> (content-area view to show, loader(window, result_set_id, area))."""
    views = {
        **{
            tree_type: ("show_all_rotations", partial(load_point_view, tree_type=tree_type))
            for tree_type in POINT_VIEWS
        },
        "BeamRotationsTable": ("show_beam_table", load_beam_rotations_table),
        "BraceAxialsTable": ("show_beam_table", load_brace_axials_table),
        "CombinedResponses": ("show_combined_responses", load_combined_responses),
        "ResultSetSummary": ("show_beam_table", load_result_set_summary),
    }
    joint_views = {
        "SoilPressures": "SoilPressures_Min",
        "VerticalDisplacements": "VerticalDisplacements_Min",
        "JointReactionsMax": "JointReactions_Max",
        "JointReactionsMin": "JointReactions_Min",
    }
    for name, result_type in joint_views.items():
        views[f"All{name}"] = (
            "show_soil_pressure",
            partial(load_joint_plot, result_type=result_type),
        )
        views[f"{name}Table"] = (
            "show_beam_table",
            partial(load_joint_table, result_type=result_type),
        )
    for result_type in STORY_JOINT_VIEWS:
        name, axis = result_type.split("_")
        views[f"All{name}{axis}"] = (
            "show_soil_pressure",
            partial(load_story_joint_plot, result_type=result_type),
        )
        views[f"{name}{axis}Table"] = (
            "show_beam_table",
            partial(load_story_joint_table, result_type=result_type),
        )
    return views


SELECTION_VIEWS = _selection_views()
