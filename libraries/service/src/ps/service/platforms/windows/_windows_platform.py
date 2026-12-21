from pathlib import Path

from ..._definition import ServiceDefinition, ServiceError, ServiceStatus
from ._process_group import ProcessGroup
from ._scheduled_task import ScheduledTask
from ._task_definition import TaskDefinition


class WindowsPlatform:
    def __init__(self, definition: ServiceDefinition, python: Path) -> None:
        self._definition = TaskDefinition(definition, python)
        self._task = ScheduledTask(self._definition)
        self._processes = ProcessGroup(definition.name)

    def status(self) -> ServiceStatus:
        return self._task.status()

    def install(self) -> None:
        if not self._definition.python.is_file():
            raise ServiceError("Services need pythonw.exe beside the Python program")
        self.stop()
        self._task.install()
        self.start()

    def start(self) -> None:
        self._task.start()

    def stop(self) -> None:
        self._processes.end()
        self._task.stop()
        # A supervisor that started during the first pass could have joined its job since then.
        self._processes.end()

    def remove(self) -> None:
        self.stop()
        self._task.remove()
