from collections.abc import Callable
from contextlib import closing
from time import monotonic, sleep
from typing import cast

import pywintypes
import win32api
import win32event
import win32job
import winerror

from ..._definition import ServiceError
from ._user import process_sid

EXIT_SECONDS = 5
GRACE_SECONDS = 20


class ProcessGroup:
    def __init__(self, name: str) -> None:
        self._name = name

    def supervise(self, run: Callable[[int], int]) -> int:
        try:
            job_name, stop_name = self._object_names()
            # Publish the stop event before the supervisor can join the job.
            with (
                closing(cast(pywintypes.HANDLEType, win32event.CreateEvent(None, True, False, stop_name))) as stop,
                closing(cast(pywintypes.HANDLEType, win32job.CreateJobObject(None, job_name))) as job,
            ):
                handle = int(job)
                limits = win32job.QueryInformationJobObject(handle, win32job.JobObjectExtendedLimitInformation)
                limits["BasicLimitInformation"]["LimitFlags"] |= win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
                win32job.SetInformationJobObject(handle, win32job.JobObjectExtendedLimitInformation, limits)
                win32job.AssignProcessToJobObject(handle, win32api.GetCurrentProcess())
                # Keep this handle open until Windows ends the supervisor and closes its handles.
                job.Detach()
                result = run(int(stop))
                if win32event.WaitForSingleObject(int(stop), 0) == win32event.WAIT_OBJECT_0:
                    # End any remaining children and give Task Scheduler a successful exit.
                    win32job.TerminateJobObject(handle, 0)
                return result
        except pywintypes.error as error:
            raise self._error("join", error.winerror) from error

    def end(self) -> None:
        try:
            access = win32job.JOB_OBJECT_TERMINATE | win32job.JOB_OBJECT_QUERY
            job_name, stop_name = self._object_names()
            try:
                job = cast(pywintypes.HANDLEType, win32job.OpenJobObject(access, False, job_name))
            except pywintypes.error as error:
                if error.winerror == winerror.ERROR_FILE_NOT_FOUND:
                    return
                raise
            with closing(job):
                handle = int(job)
                if self._request_stop(stop_name) and self._wait_for_exit(handle, GRACE_SECONDS + EXIT_SECONDS):
                    return
                win32job.TerminateJobObject(handle, 1)
                if not self._wait_for_exit(handle, EXIT_SECONDS):
                    raise self._error("end", winerror.ERROR_TIMEOUT)
        except pywintypes.error as error:
            raise self._error("end", error.winerror) from error

    def _object_names(self) -> tuple[str, str]:
        identity = f"{process_sid()}.{self._name}"
        return f"Global\\ps-service.{identity}", f"Global\\ps-service-stop.{identity}"

    @staticmethod
    def _request_stop(name: str) -> bool:
        try:
            event = win32event.OpenEvent(win32event.EVENT_MODIFY_STATE, False, name)
            with closing(cast(pywintypes.HANDLEType, event)):
                win32event.SetEvent(event)
        except pywintypes.error as error:
            if error.winerror == winerror.ERROR_FILE_NOT_FOUND:
                return False
            raise
        return True

    @staticmethod
    def _wait_for_exit(handle: int, seconds: int) -> bool:
        deadline = monotonic() + seconds
        while win32job.QueryInformationJobObject(handle, win32job.JobObjectBasicAccountingInformation)["ActiveProcesses"]:
            if monotonic() >= deadline:
                return False
            sleep(0.05)
        return True

    def _error(self, action: str, code: int) -> ServiceError:
        return ServiceError._with_code("Windows", action, self._name, code)
