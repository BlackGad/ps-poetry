from contextlib import closing
from typing import cast

import pywintypes
import win32event
import winerror


GRACE_SECONDS = 20


class StopRequest:
    def __init__(self, identity: str) -> None:
        self._name = f"Global\\ps-service-stop.{identity}"

    def create(self) -> pywintypes.HANDLEType:
        return cast(pywintypes.HANDLEType, win32event.CreateEvent(None, True, False, self._name))

    def set(self) -> bool:
        try:
            event = win32event.OpenEvent(win32event.EVENT_MODIFY_STATE, False, self._name)
            with closing(cast(pywintypes.HANDLEType, event)):
                win32event.SetEvent(event)
        except pywintypes.error as error:
            if error.winerror == winerror.ERROR_FILE_NOT_FOUND:
                return False
            raise
        return True

    @staticmethod
    def wait(stop: int, milliseconds: int = 0) -> bool:
        return win32event.WaitForSingleObject(stop, milliseconds) == win32event.WAIT_OBJECT_0

    @staticmethod
    def wait_with_process(stop: int, process: int) -> bool:
        return win32event.WaitForMultipleObjects([stop, process], False, win32event.INFINITE) == win32event.WAIT_OBJECT_0
