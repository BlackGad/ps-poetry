from collections.abc import Iterator
from contextlib import closing, contextmanager
from time import monotonic, sleep
from typing import Any, cast

import pythoncom
import pywintypes
import win32api
import win32con
import win32security
import winerror
from win32com import client

from ..._definition import ServiceError, ServiceStatus
from ._task_definition import TaskDefinition

TASK_CREATE_OR_UPDATE = 6
TASK_LOGON_INTERACTIVE_TOKEN = 3
TASK_NOT_FOUND = 0x80070002
STOP_SECONDS = 5


class ScheduledTask:
    def __init__(self, definition: TaskDefinition) -> None:
        self._definition = definition

    def status(self) -> ServiceStatus:
        with self._folder("read") as (folder, name, _):
            task = self._find(folder, name)
            if task is None:
                return ServiceStatus.NOT_REGISTERED
            if task.Enabled and self._definition.matches(task.Definition.RegistrationInfo.Description):
                return ServiceStatus.REGISTERED
            return ServiceStatus.OUTDATED

    def install(self) -> None:
        with self._folder("register") as (folder, name, sid):
            folder.RegisterTask(name, self._definition.xml(sid), TASK_CREATE_OR_UPDATE, sid, None, TASK_LOGON_INTERACTIVE_TOKEN, None)

    def start(self) -> None:
        with self._folder("start") as (folder, name, _):
            task = self._find(folder, name)
            if task is None:
                raise self._error("start", TASK_NOT_FOUND)
            if task.GetInstances(0).Count == 0:
                task.Run(None)

    def stop(self) -> None:
        with self._folder("stop") as (folder, name, _):
            task = self._find(folder, name)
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
        with self._folder("remove") as (folder, name, _):
            if self._find(folder, name) is not None:
                folder.DeleteTask(name, 0)

    @contextmanager
    def _folder(self, action: str) -> Iterator[tuple[Any, str, str]]:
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
            sid = self._sid()
            yield scheduler.GetFolder("\\"), f"{self._definition.name}.{sid}", sid
        except (pywintypes.com_error, pywintypes.error) as error:
            code = self._code(error) if isinstance(error, pywintypes.com_error) else error.winerror
            raise self._error(action, code) from error

    @staticmethod
    def _sid() -> str:
        token = cast(pywintypes.HANDLEType, win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32con.TOKEN_QUERY))
        with closing(token):
            sid, _ = win32security.GetTokenInformation(int(token), win32security.TokenUser)
            return win32security.ConvertSidToStringSid(sid)

    def _find(self, folder: Any, name: str) -> Any:
        try:
            return folder.GetTask(name)
        except pywintypes.com_error as error:
            if self._code(error) & 0xFFFFFFFF != TASK_NOT_FOUND:
                raise
            return None

    @staticmethod
    def _code(error: pywintypes.com_error) -> int:
        hresult, _, excepinfo, _ = error.args
        return excepinfo[5] if excepinfo and excepinfo[5] else hresult

    def _error(self, action: str, code: int) -> ServiceError:
        return ServiceError(f"Task Scheduler could not {action} {self._definition.name} (0x{code & 0xFFFFFFFF:08X})")
