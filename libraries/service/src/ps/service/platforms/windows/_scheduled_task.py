from collections.abc import Iterator
from contextlib import contextmanager
from functools import cached_property
from time import monotonic, sleep
from typing import Any

import pythoncom
import pywintypes
import winerror
from win32com import client

from ..._definition import ServiceError, ServiceStatus
from ._task_definition import TaskDefinition
from ._user import process_sid

TASK_CREATE_OR_UPDATE = 6
TASK_LOGON_INTERACTIVE_TOKEN = 3
TASK_NOT_FOUND = 0x80070002
STOP_SECONDS = 5


class ScheduledTask:
    def __init__(self, definition: TaskDefinition) -> None:
        self._definition = definition

    @cached_property
    def _sid(self) -> str:
        return process_sid()

    @property
    def _name(self) -> str:
        return f"{self._definition.name}.{self._sid}"

    def status(self) -> ServiceStatus:
        with self._folder("read") as folder:
            task = self._find(folder)
            if task is None:
                return ServiceStatus.NOT_REGISTERED
            if task.Enabled and self._definition.matches(task.Definition.RegistrationInfo.Description):
                return ServiceStatus.REGISTERED
            return ServiceStatus.OUTDATED

    def install(self) -> None:
        with self._folder("register") as folder:
            sid = self._sid
            folder.RegisterTask(self._name, self._definition.xml(sid), TASK_CREATE_OR_UPDATE, sid, None, TASK_LOGON_INTERACTIVE_TOKEN, None)

    def start(self) -> None:
        with self._folder("start") as folder:
            task = self._find(folder)
            if task is None:
                raise self._error("start", TASK_NOT_FOUND)
            if task.GetInstances(0).Count == 0:
                task.Run(None)

    def stop(self) -> None:
        with self._folder("stop") as folder:
            task = self._find(folder)
            if task is None:
                return
            try:
                task.Stop(0)
            except pywintypes.com_error as error:
                if self._code(error) != winerror.SCHED_E_TASK_NOT_RUNNING:
                    raise
            deadline = monotonic() + STOP_SECONDS
            while task.GetInstances(0).Count > 0:
                if monotonic() >= deadline:
                    raise self._error("stop", winerror.ERROR_TIMEOUT)
                sleep(0.05)

    def remove(self) -> None:
        with self._folder("remove") as folder:
            if self._find(folder) is not None:
                folder.DeleteTask(self._name, 0)

    @contextmanager
    def _folder(self, action: str) -> Iterator[Any]:
        try:
            # Reuse the caller's apartment or initialize STA and leave it open for this thread.
            try:
                pythoncom.CoGetObjectContext(pythoncom.IID_IContext)
            except pywintypes.com_error as error:
                if self._code(error) != winerror.CO_E_NOTINITIALIZED:
                    raise
                pythoncom.CoInitializeEx(pythoncom.COINIT_APARTMENTTHREADED)
            scheduler = client.Dispatch("Schedule.Service")
            scheduler.Connect()
            yield scheduler.GetFolder("\\")
        except (pywintypes.com_error, pywintypes.error) as error:
            code = self._code(error) if isinstance(error, pywintypes.com_error) else error.winerror
            raise self._error(action, code) from error

    def _find(self, folder: Any) -> Any:
        try:
            return folder.GetTask(self._name)
        except pywintypes.com_error as error:
            if self._code(error) & 0xFFFFFFFF != TASK_NOT_FOUND:
                raise
            return None

    @staticmethod
    def _code(error: pywintypes.com_error) -> int:
        hresult, _, excepinfo, _ = error.args
        return excepinfo[5] if excepinfo and excepinfo[5] else hresult

    def _error(self, action: str, code: int) -> ServiceError:
        return ServiceError._with_code("Task Scheduler", action, self._definition.name, code)
