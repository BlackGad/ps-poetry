from contextlib import closing
from time import monotonic, sleep
from typing import cast

import pywintypes
import win32api
import win32job
import winerror

from ..._definition import ServiceError
from ._user import process_sid

EXIT_SECONDS = 5


class ProcessGroup:
    def __init__(self, name: str) -> None:
        self._name = name

    def join(self) -> None:
        try:
            with closing(cast(pywintypes.HANDLEType, win32job.CreateJobObject(None, self._job_name()))) as job:
                handle = int(job)
                limits = win32job.QueryInformationJobObject(handle, win32job.JobObjectExtendedLimitInformation)
                limits["BasicLimitInformation"]["LimitFlags"] |= win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
                win32job.SetInformationJobObject(handle, win32job.JobObjectExtendedLimitInformation, limits)
                win32job.AssignProcessToJobObject(handle, win32api.GetCurrentProcess())
                # Keep this handle open until Windows ends the supervisor and closes its handles.
                job.Detach()
        except pywintypes.error as error:
            raise self._error("join", error.winerror) from error

    def end(self) -> None:
        try:
            access = win32job.JOB_OBJECT_TERMINATE | win32job.JOB_OBJECT_QUERY
            name = self._job_name()
            try:
                job = cast(pywintypes.HANDLEType, win32job.OpenJobObject(access, False, name))
            except pywintypes.error as error:
                if error.winerror == winerror.ERROR_FILE_NOT_FOUND:
                    return
                raise
            with closing(job):
                handle = int(job)
                win32job.TerminateJobObject(handle, 1)
                deadline = monotonic() + EXIT_SECONDS
                while win32job.QueryInformationJobObject(handle, win32job.JobObjectBasicAccountingInformation)["ActiveProcesses"]:
                    if monotonic() >= deadline:
                        raise self._error("end", winerror.ERROR_TIMEOUT)
                    sleep(0.05)
        except pywintypes.error as error:
            raise self._error("end", error.winerror) from error

    def _job_name(self) -> str:
        return f"Global\\ps-service.{process_sid()}.{self._name}"

    def _error(self, action: str, code: int) -> ServiceError:
        return ServiceError._with_code("Windows", action, self._name, code)
