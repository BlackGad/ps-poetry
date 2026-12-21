import subprocess
from hashlib import sha256
from pathlib import Path
from typing import Optional
from xml.sax.saxutils import escape

from ..._definition import ServiceDefinition


class TaskDefinition:
    def __init__(self, definition: ServiceDefinition, python: Path) -> None:
        if any(marker in text for text in [str(python), *definition.command] for marker in ("%", "$(")):
            raise ValueError("Task Scheduler expands % and $( in a command, so they cannot be used")
        self.name = definition.name
        self.python = python.with_name("pythonw.exe")
        self._description = escape(definition.description)
        self._arguments = escape(subprocess.list2cmdline(["-m", f"{__package__}._supervisor", definition.name, *definition.command]))
        # Task Scheduler rewrites stored XML, so the description carries its original mark.
        self._mark = f"({sha256(self._xml('', '').encode()).hexdigest()[:12]})"

    def matches(self, description: Optional[str]) -> bool:
        return bool(description and description.endswith(self._mark))

    def xml(self, sid: str) -> str:
        return self._xml(sid, self._mark)

    def _xml(self, sid: str, mark: str) -> str:
        # Retry a failed supervisor launch up to three times, a minute apart.
        return f"""<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>{self._description} {mark}</Description></RegistrationInfo>
  <Triggers><LogonTrigger><UserId>{sid}</UserId></LogonTrigger></Triggers>
  <Principals><Principal id="Owner">
    <UserId>{sid}</UserId><LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel>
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
    <Command>{escape(str(self.python))}</Command><Arguments>{self._arguments}</Arguments>
  </Exec></Actions>
</Task>"""
