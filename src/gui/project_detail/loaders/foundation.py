"""Joint view loaders: foundation results, joint reactions and story-scoped joint results."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from gui.controllers.table_builder import apply_headers, populate_foundation_table
from utils.error_handling import log_exception
from .common import _is_pushover_context, set_empty_table

if TYPE_CHECKING:
    from ..window import ProjectDetailWindow
    from ..content import ContentArea


@dataclass(frozen=True)
class JointView:
    """A joint result shown for every joint at once, as a plot or a wide table."""

    title: str
    noun: str  # "No {noun} data available"
    plural: str  # "Error loading {plural}"
    plot_options: dict = field(default_factory=dict)  # extra load_dataset() arguments


# Keyed by the joint cache result type.
JOINT_VIEWS = {
    "SoilPressures_Min": JointView("Soil Pressures (Min)", "soil pressure", "soil pressures"),
    "VerticalDisplacements_Min": JointView(
        "Vertical Displacements (Min)",
        "vertical displacement",
        "vertical displacements",
        {"result_type": "VerticalDisplacements"},
    ),
    "JointReactions_Max": JointView(
        "Joint Reactions - Compression (Max FZ)",
        "joint reaction",
        "joint reactions",
        {"value_label": "Reaction FZ - Compression (kN)"},
    ),
    "JointReactions_Min": JointView(
        "Joint Reactions - Tension (Min FZ)",
        "joint reaction",
        "joint reactions",
        {"value_label": "Reaction FZ - Tension (kN)"},
    ),
}


def _joint_dataset(window: "ProjectDetailWindow", result_type: str, result_set_id: int):
    return window.result_service.get_joint_dataset(
        result_type, result_set_id, is_pushover=_is_pushover_context(window)
    )


def _fill_joint_table(
    window: "ProjectDetailWindow",
    area: "ContentArea",
    result_set_id: int,
    dataset,
    df,
    title: str,
    rename: dict | None = None,
) -> None:
    """Wide joint table: mapped headers, load cases and summary colour-graded, values shown
    with the result type's configured decimal places."""
    table = area.beam_rotations_table
    table.clear()
    area.content_title.setText(title)
    table.setRowCount(len(df))
    table.setColumnCount(len(df.columns))

    display_names = window.view_controller.apply_mapping_to_headers(
        df.columns.tolist(), result_set_id
    )
    apply_headers(table, [(rename or {}).get(name, name) for name in display_names])

    populate_foundation_table(
        table=table,
        df=df,
        load_case_cols=list(dataset.load_case_columns),
        summary_cols=dataset.summary_columns,
        color_scheme=dataset.config.color_scheme,
        decimals=dataset.config.decimal_places,
    )


def load_joint_plot(
    window: "ProjectDetailWindow", result_set_id: int, area: "ContentArea", result_type: str
) -> None:
    """Every joint's values by load case, as a scatter/histogram plot."""
    view = JOINT_VIEWS[result_type]
    widget = area.soil_pressure_plot_widget
    try:
        dataset = _joint_dataset(window, result_type, result_set_id)

        if not dataset or dataset.data.empty:
            widget.clear_data()
            area.content_title.setText(view.title)
            area.show_message(f"No {view.noun} data available")
            return

        widget.load_dataset(dataset.data, dataset.load_case_columns, **view.plot_options)
        area.content_title.setText(f"{view.title} - Distribution by Load Case")

    except Exception as exc:
        widget.clear_data()
        area.show_message(f"Error loading {view.plural}: {exc}", error=True)
        log_exception(exc, "Error loading data")


def load_joint_table(
    window: "ProjectDetailWindow", result_set_id: int, area: "ContentArea", result_type: str
) -> None:
    """Every joint's values by load case, as a wide table."""
    view = JOINT_VIEWS[result_type]
    try:
        dataset = _joint_dataset(window, result_type, result_set_id)

        if not dataset or dataset.data.empty:
            message = f"No {view.noun} data available"
            set_empty_table(area, view.title, message)
            area.show_message(message)
            return

        _fill_joint_table(
            window, area, result_set_id, dataset, dataset.data, dataset.meta.display_name
        )

    except Exception as exc:
        area.beam_rotations_table.clear()
        area.show_message(f"Error loading {view.plural} table: {exc}", error=True)
        log_exception(exc, "Error loading data")


# ---------------------------------------------------------------------------
# Story-scoped joint results (drifts, accelerations)
# ---------------------------------------------------------------------------

# Joint result types whose plot and table are scoped to one story at a time.
# The story selector in the content header drives the filtering and is shared
# between the plot and the table.
STORY_JOINT_VIEWS = {
    "JointDrifts_X": {
        "title": "Joint Drifts - X Direction",
        "value_label": "Joint Drift X [%]",
        "noun": "joint drifts",
    },
    "JointDrifts_Y": {
        "title": "Joint Drifts - Y Direction",
        "value_label": "Joint Drift Y [%]",
        "noun": "joint drifts",
    },
    "JointDisplacements_X": {
        "title": "Joint Displacements - X Direction",
        "value_label": "Joint Displacement UX (mm)",
        "noun": "joint displacements",
    },
    "JointDisplacements_Y": {
        "title": "Joint Displacements - Y Direction",
        "value_label": "Joint Displacement UY (mm)",
        "noun": "joint displacements",
    },
    # Pushover joint displacements are cached per component (pushover_joint_importer)
    **{
        f"JointDisplacements_{component}": {
            "title": f"Joint Displacements - {component}",
            "value_label": f"Joint Displacement {component} (mm)",
            "noun": "joint displacements",
        }
        for component in ("Ux", "Uy", "Uz")
    },
    "JointAccelerations_X": {
        "title": "Joint Accelerations - X Direction",
        "value_label": "Joint Acceleration UX (g)",
        "noun": "joint accelerations",
    },
    "JointAccelerations_Y": {
        "title": "Joint Accelerations - Y Direction",
        "value_label": "Joint Acceleration UY (g)",
        "noun": "joint accelerations",
    },
}


def _story_options(df) -> list:
    """Ordered, de-duplicated story names present in a joint dataset.

    The dataset is already sorted by story sort order, so insertion order is
    the building order.
    """
    if df is None or df.empty or "Story" not in df.columns:
        return []
    return list(dict.fromkeys(df["Story"].astype(str).tolist()))


def _resolve_story(window: "ProjectDetailWindow", stories: list) -> str:
    """Current story if it still exists in this dataset, else the first one.

    The selection is shared between the plot and the table so that changing the
    story on the plot carries over as the default for the table (and back).
    """
    current = getattr(window, "current_joint_story", None)
    if current in stories:
        return current
    return stories[0] if stories else ""


def load_story_joint_plot(
    window: "ProjectDetailWindow",
    result_set_id: int,
    area: "ContentArea",
    result_type: str,
) -> None:
    """Scatter/histogram of a story-scoped joint result for a single story."""
    view = STORY_JOINT_VIEWS[result_type]
    title = view["title"]
    noun = view["noun"]
    try:
        window.story_joint_view = {
            "kind": "plot",
            "result_type": result_type,
            "result_set_id": result_set_id,
        }

        dataset = _joint_dataset(window, result_type, result_set_id)

        if not dataset or dataset.data.empty:
            area.hide_story_selector()
            area.soil_pressure_plot_widget.clear_data()
            area.content_title.setText(f"{title}")
            area.show_message(f"No {noun} data available")
            return

        stories = _story_options(dataset.data)
        story = _resolve_story(window, stories)
        window.current_joint_story = story
        area.set_story_options(stories, story)

        df = dataset.data[dataset.data["Story"].astype(str) == story]
        load_cases = dataset.load_case_columns

        area.soil_pressure_plot_widget.load_dataset(
            df, load_cases, result_type=result_type, value_label=view["value_label"]
        )
        area.content_title.setText(f"{title} - {story}")

    except Exception as exc:
        area.soil_pressure_plot_widget.clear_data()
        area.show_message(f"Error loading {noun}: {str(exc)}", error=True)
        log_exception(exc, "Error loading data")


def load_story_joint_table(
    window: "ProjectDetailWindow",
    result_set_id: int,
    area: "ContentArea",
    result_type: str,
) -> None:
    """Wide-format table of a story-scoped joint result for a single story."""
    view = STORY_JOINT_VIEWS[result_type]
    title = view["title"]
    noun = view["noun"]
    try:
        window.story_joint_view = {
            "kind": "table",
            "result_type": result_type,
            "result_set_id": result_set_id,
        }

        dataset = _joint_dataset(window, result_type, result_set_id)

        if not dataset or dataset.data.empty:
            area.hide_story_selector()
            set_empty_table(area, title, f"No {noun} data available")
            area.show_message(f"No {noun} data available")
            return

        stories = _story_options(dataset.data)
        story = _resolve_story(window, stories)
        window.current_joint_story = story
        area.set_story_options(stories, story)

        # Story is fixed by the selector, so drop it from the displayed columns
        df = dataset.data[dataset.data["Story"].astype(str) == story].drop(columns=["Story"])

        _fill_joint_table(
            window,
            area,
            result_set_id,
            dataset,
            df,
            f"{dataset.meta.display_name} - {story}",
            rename={"Label": "Joint"},
        )

    except Exception as exc:
        area.beam_rotations_table.clear()
        area.show_message(f"Error loading {noun} table: {str(exc)}", error=True)
        log_exception(exc, "Error loading data")


def reload_story_joint_view(window: "ProjectDetailWindow", area: "ContentArea") -> None:
    """Re-render the active story-scoped joint view after the story changed."""
    view = getattr(window, "story_joint_view", None)
    if not view:
        return

    if view["kind"] == "plot":
        area.show_soil_pressure()
        load_story_joint_plot(window, view["result_set_id"], area, view["result_type"])
    else:
        area.show_beam_table()
        load_story_joint_table(window, view["result_set_id"], area, view["result_type"])
