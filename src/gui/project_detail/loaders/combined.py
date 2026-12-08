"""Loaders for combined global responses views."""

import logging
from typing import TYPE_CHECKING, Dict

from utils.error_handling import log_exception

if TYPE_CHECKING:
    from gui.project_detail.window import ProjectDetailWindow
    from gui.project_detail.content import ContentArea
    from services.result_service import MaxMinDataset

logger = logging.getLogger(__name__)


def load_combined_responses(
    window: "ProjectDetailWindow", result_set_id: int, area: "ContentArea"
) -> None:
    """Load combined global responses (Displacements, Drifts, Accelerations, Forces).

    A type that fails to load is left out and named in the content title; with nothing loaded the
    content area says why.
    """
    area.content_title.setText("Combined Responses")
    datasets: Dict[str, "MaxMinDataset"] = {}
    failed = []
    for result_type in ["Displacements", "Drifts", "Accelerations", "Forces"]:
        try:
            dataset = window.result_service.get_maxmin_dataset(
                base_result_type=result_type,
                result_set_id=result_set_id,
            )
        except Exception as exc:
            log_exception(exc, f"Error loading {result_type} for combined responses")
            failed.append(f"{result_type}: {exc}")
            continue
        if dataset:
            datasets[result_type] = dataset

    if not datasets:
        if failed:
            lines = ["Error loading combined responses:", *failed]
            area.show_message("\n".join(lines), error=True)
        else:
            area.show_message("No global response data available for combined responses")
        return

    try:
        widget = area.show_combined_responses()
        widget.load_datasets(datasets)
    except Exception as exc:
        log_exception(exc, "Error loading combined responses")
        area.show_message(f"Error loading combined responses: {exc}", error=True)
        return
    if failed:
        missing = ", ".join(item.split(":", 1)[0] for item in failed)
        area.content_title.setText(f"Combined Responses (failed to load: {missing})")
