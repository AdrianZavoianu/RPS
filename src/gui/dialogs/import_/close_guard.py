"""Keeps an import dialog open while one of its workers runs."""

from __future__ import annotations

from PyQt6.QtWidgets import QMessageBox


class CloseGuard:
    """QDialog mixin: Esc, Cancel and the title-bar close wait for a running worker.

    Each of them ends in ``reject()`` (QDialog.closeEvent calls it); closing then would destroy
    the dialog under a running QThread. List the dialog's worker attributes in
    ``worker_attributes``; an attribute that is None or a finished thread does not block.
    """

    worker_attributes: tuple[str, ...] = ()

    def reject(self) -> None:
        for name in self.worker_attributes:
            worker = getattr(self, name, None)
            if worker is not None and worker.isRunning():
                QMessageBox.information(
                    self,
                    "Still working",
                    "Wait for the scan or import to finish before closing this window.",
                )
                return
        super().reject()
