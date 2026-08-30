from __future__ import annotations

import traceback
from typing import Any, Callable

from PyQt6.QtCore import QObject, pyqtSignal, pyqtSlot


class FunctionWorker(QObject):
    result = pyqtSignal(object)
    error = pyqtSignal(str)
    finished = pyqtSignal()

    def __init__(self, function: Callable[..., Any], *args: Any, **kwargs: Any) -> None:
        super().__init__()
        self.function = function
        self.args = args
        self.kwargs = kwargs

    @pyqtSlot()
    def run(self) -> None:
        try:
            self.result.emit(self.function(*self.args, **self.kwargs))
        except Exception:
            self.error.emit(traceback.format_exc())
        finally:
            self.finished.emit()


class PipelineWorker(QObject):
    event = pyqtSignal(object)
    result = pyqtSignal(object)
    error = pyqtSignal(str)
    finished = pyqtSignal()

    def __init__(self, pipeline, candidate_id: int) -> None:
        super().__init__()
        self.pipeline = pipeline
        self.candidate_id = candidate_id

    @pyqtSlot()
    def run(self) -> None:
        try:
            report = self.pipeline.run(candidate_id=self.candidate_id, on_event=self.event.emit)
            self.result.emit(report)
        except Exception:
            self.error.emit(traceback.format_exc())
        finally:
            self.finished.emit()
