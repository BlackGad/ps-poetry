from contextlib import closing
from typing import cast

import pywintypes
import win32api
import win32con
import win32security


def process_sid() -> str:
    token = cast(pywintypes.HANDLEType, win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32con.TOKEN_QUERY))
    with closing(token):
        sid, _ = win32security.GetTokenInformation(int(token), win32security.TokenUser)
        return win32security.ConvertSidToStringSid(sid)
