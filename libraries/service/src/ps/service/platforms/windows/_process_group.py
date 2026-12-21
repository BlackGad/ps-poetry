from contextlib import closing
from functools import cached_property
from time import monotonic, sleep
from typing import cast

import pywintypes
import win32api
import win32job
import winerror

from ..._definition import ServiceError
from ._stop_request import GRACE_SECONDS, StopRequest
from ._user import process_sid

EXIT_SECONDS = 5


class ProcessGroup:
    def __init__(self, name: str) -> None:
        self._name = name

    @cached_property
    def identity(self) -> str:
        return f"{process_sid()}.{self._name}"

    @property
    def _job_name(self) -> str:
        return f"Global\\ps-service.{self.identity}"

    def join(self) -> int:
        with closing(cast(pywintypes.HANDLEType, win32job.CreateJobObject(None, self._job_name))) as job:
            handle = int(job)
            limits = win32job.QueryInformationJobObject(handle, win32job.JobObjectExtendedLimitInformation)
            limits["BasicLimitInformation"]["LimitFlags"] |= win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            win32job.SetInformationJobObject(handle, win32job.JobObjectExtendedLimitInformation, limits)
            win32job.AssignProcessToJobObject(handle, win32api.GetCurrentProcess())
            # Keep this handle open until Windows ends the supervisor and closes its handles.
            job.Detach()
            return handle

    @staticmethod
    def finish(handle: int) -> None:
        win32job.TerminateJobObject(handle, 0)

    def end(self) -> None:
        try:
            access = win32job.JOB_OBJECT_TERMINATE | win32job.JOB_OBJECT_QUERY
            job_name = self._job_name
            try:
                job = cast(pywintypes.HANDLEType, win32job.OpenJobObject(access, False, job_name))
            except pywintypes.error as error:
                if error.winerror == winerror.ERROR_FILE_NOT_FOUND:
                    return
                raise
            with closing(job):
                handle = int(job)
                if StopRequest(self.identity).set() and self._wait_for_exit(handle, GRACE_SECONDS + EXIT_SECONDS):
                    return
                win32job.TerminateJobObject(handle, 1)
                if not self._wait_for_exit(handle, EXIT_SECONDS):
                    raise self._error("end", winerror.ERROR_TIMEOUT)
        except pywintypes.error as error:
            raise self._error("end", error.winerror) from error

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
