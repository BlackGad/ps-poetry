import base64
import subprocess
from hashlib import sha256
from pathlib import Path
from xml.sax.saxutils import escape

from ..._definition import ServiceDefinition, ServiceError, ServiceStatus
from .._base_backend import BaseBackend
from .._tool import Tool, run_tool
from ._job import end_job
from ._scripts import (
    DELETE,
    NOT_REGISTERED,
    OUTDATED,
    REGISTER,
    START,
    STATUS,
    STOP,
    powershell_command,
)


class TaskSchedulerBackend(BaseBackend):
    MANAGER = "Task Scheduler"

    def __init__(self, definition: ServiceDefinition, python: Path, tool: Tool = run_tool) -> None:
        if any(marker in text for text in [str(python), *definition.command] for marker in ("%", "$(")):
            raise ValueError("Task Scheduler expands % and $( in a command, so they cannot be used")
        super().__init__(definition, tool)
        self._python = python.with_name("pythonw.exe")

    def status(self) -> ServiceStatus:
        exit_code = self._run_script(STATUS.replace("__DIGEST__", self._digest()))
        if exit_code == NOT_REGISTERED:
            return ServiceStatus.NOT_REGISTERED
        if exit_code == OUTDATED:
            return ServiceStatus.OUTDATED
        self._require("read", exit_code)
        return ServiceStatus.REGISTERED

    def install(self) -> None:
        if not self._python.is_file():
            raise ServiceError("Services need pythonw.exe beside the Python program")
        self.stop()
        self._require("register", self._run_script(REGISTER, self._task(self._digest())))
        self.start()

    def start(self) -> None:
        self._require("start", self._run_script(START))

    def stop(self) -> None:
        self._end_processes()
        self._require("stop", self._run_script(STOP))
        # A supervisor that was just starting joins its job only now.
        self._end_processes()

    def remove(self) -> None:
        self.stop()
        self._require("remove", self._run_script(DELETE))

    def _end_processes(self) -> None:
        # The supervisor is in the job too, so nothing is left that could restart the program.
        try:
            end_job(self._definition.name)
        except OSError as error:
            raise ServiceError(f"Windows could not end {self._definition.name}") from error

    def _run_script(self, script: str, task: str = "") -> int:
        return self._tool(powershell_command(self._definition.name, script), base64.b64encode(task.encode()).decode("ascii"))

    def _digest(self) -> str:
        # Task Scheduler rewrites the XML it stores, so the description carries this mark to compare instead.
        # Most changes made by hand in Task Scheduler keep the mark, so they are not noticed.
        return sha256(self._task("").encode()).hexdigest()[:12]

    def _task(self, digest: str) -> str:
        # RestartOnFailure covers a supervisor that could not start. The supervisor handles crashes of the program.
        arguments = subprocess.list2cmdline(["-m", f"{__package__}._supervisor", self._definition.name, *self._definition.command])
        return f"""<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>{escape(self._definition.description)} ({digest})</Description></RegistrationInfo>
  <Triggers><LogonTrigger><UserId>__SID__</UserId></LogonTrigger></Triggers>
  <Principals><Principal id="Owner">
    <UserId>__SID__</UserId><LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel>
  </Principal></Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <Priority>5</Priority>
    <RestartOnFailure><Interval>PT1M</Interval><Count>3</Count></RestartOnFailure>
  </Settings>
  <Actions Context="Owner"><Exec>
    <Command>{escape(str(self._python))}</Command><Arguments>{escape(arguments)}</Arguments>
  </Exec></Actions>
</Task>"""
