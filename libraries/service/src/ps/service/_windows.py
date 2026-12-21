import base64
import os
import subprocess
from contextlib import suppress
from hashlib import sha256
from pathlib import Path
from xml.sax.saxutils import escape

import psutil

from ._definition import (
    ServiceBackend,
    ServiceDefinition,
    ServiceError,
    ServiceStatus,
)
from ._tool import Tool, run_tool

NOT_FOUND = 3
DIFFERENT = 5

# The COM interface gives stable error codes. The output of schtasks.exe is localized.
SCRIPT_START = r"""
$ErrorActionPreference = 'Stop'
function Get-HResult($errorRecord) {
    $exception = $errorRecord.Exception
    while ($null -ne $exception.InnerException) { $exception = $exception.InnerException }
    $exception.HResult
}
try {
$sid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
$name = '__NAME__.' + $sid
$scheduler = New-Object -ComObject Schedule.Service
$scheduler.Connect()
$folder = $scheduler.GetFolder('\')
$task = $null
try { $task = $folder.GetTask($name) }
catch { if ((Get-HResult $_) -ne -2147024894) { throw } }
"""
SCRIPT_END = "\n} catch { exit (Get-HResult $_) }"

STATUS = """
if ($null -eq $task) { exit 3 }
if (-not $task.Enabled -or -not $task.Definition.RegistrationInfo.Description.EndsWith('(__DIGEST__)')) { exit 5 }
"""
REGISTER = """
$xml = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String([Console]::In.ReadToEnd()))
$xml = $xml.Replace('<UserId>__SID__</UserId>', "<UserId>$sid</UserId>")
$null = $folder.RegisterTask($name, $xml, 6, $sid, $null, 3, $null)
"""
START = """
if ($task.GetInstances(0).Count -eq 0) { $null = $task.Run($null) }
"""
STOP = """
if ($null -eq $task) { exit 0 }
try { $task.Stop(0) }
catch { if ((Get-HResult $_) -ne 0x8004130B) { throw } }
$deadline = [DateTime]::UtcNow.AddSeconds(5)
while ($task.GetInstances(0).Count -gt 0) {
    if ([DateTime]::UtcNow -ge $deadline) { exit 1460 }
    Start-Sleep -Milliseconds 50
}
"""
DELETE = """
if ($null -ne $task) { $folder.DeleteTask($name, 0) }
"""


class TaskSchedulerBackend(ServiceBackend):
    def __init__(self, definition: ServiceDefinition, python: Path, tool: Tool = run_tool) -> None:
        self._definition = definition
        self._python = python.with_name("pythonw.exe")
        self._supervisor = ["-m", "ps.service._supervisor", definition.name]
        self._tool = tool

    def status(self) -> ServiceStatus:
        code = self._call(STATUS.replace("__DIGEST__", self._digest()))
        if code == NOT_FOUND:
            return ServiceStatus.NOT_REGISTERED
        if code == DIFFERENT:
            return ServiceStatus.OUTDATED
        self._check(code, "read")
        return ServiceStatus.REGISTERED

    def install(self) -> None:
        if not self._python.is_file():
            raise ServiceError("Services need pythonw.exe beside the Python program")
        if any(marker in text for text in [str(self._python), *self._definition.command] for marker in ("%", "$(")):
            raise ServiceError("Task Scheduler expands % and $( in a command, so they cannot be used")
        self.stop()
        xml = self._xml().replace("__DIGEST__", self._digest(), 1)
        self._check(self._call(REGISTER, base64.b64encode(xml.encode()).decode("ascii")), "register")
        self.start()

    def start(self) -> None:
        self._check(self._call(START), "start")

    def stop(self) -> None:
        # Task Scheduler ends only the process it started, so the rest of the tree is ended here.
        processes = self._processes()
        self._check(self._call(STOP), "stop")
        processes += self._processes()
        for process in processes:
            with suppress(psutil.NoSuchProcess):
                process.kill()
        _, alive = psutil.wait_procs(processes, timeout=5)
        if alive:
            raise ServiceError(f"{self._definition.name} did not exit in time")

    def remove(self) -> None:
        self.stop()
        self._check(self._call(DELETE), "remove")

    def _processes(self) -> list[psutil.Process]:
        owner = psutil.Process().username()
        found: list[psutil.Process] = []
        for process in psutil.process_iter():
            with suppress(psutil.NoSuchProcess, psutil.AccessDenied):
                if process.name().lower() in ("python.exe", "pythonw.exe") and process.cmdline()[1:4] == self._supervisor and process.username() == owner:
                    found += [process, *process.children(recursive=True)]
        return found

    def _call(self, script: str, input_text: str = "") -> int:
        source = SCRIPT_START.replace("__NAME__", self._definition.name) + script + SCRIPT_END
        powershell = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
        encoded = base64.b64encode(source.encode("utf-16-le")).decode("ascii")
        return self._tool([str(powershell), "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded], input_text)

    def _check(self, code: int, action: str) -> None:
        if code != 0:
            raise ServiceError(f"Task Scheduler could not {action} {self._definition.name} (0x{code & 0xFFFFFFFF:08X})")

    def _digest(self) -> str:
        return sha256(self._xml().encode()).hexdigest()[:12]

    def _xml(self) -> str:
        arguments = subprocess.list2cmdline([*self._supervisor, *self._definition.command])
        return f"""<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>{escape(self._definition.description)} (__DIGEST__)</Description></RegistrationInfo>
  <Triggers><LogonTrigger><UserId>__SID__</UserId></LogonTrigger></Triggers>
  <Principals><Principal id="Owner">
    <UserId>__SID__</UserId><LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel>
  </Principal></Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <RestartOnFailure><Interval>PT1M</Interval><Count>3</Count></RestartOnFailure>
  </Settings>
  <Actions Context="Owner"><Exec>
    <Command>{escape(str(self._python))}</Command><Arguments>{escape(arguments)}</Arguments>
  </Exec></Actions>
</Task>"""
