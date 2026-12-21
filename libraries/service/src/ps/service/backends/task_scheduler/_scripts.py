import base64
import os
from pathlib import Path

NOT_REGISTERED = 3
OUTDATED = 5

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

STATUS = f"""
if ($null -eq $task) {{ exit {NOT_REGISTERED} }}
if (-not $task.Enabled -or -not $task.Definition.RegistrationInfo.Description.EndsWith('(__DIGEST__)')) {{ exit {OUTDATED} }}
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


def powershell_command(service: str, script: str) -> list[str]:
    source = SCRIPT_START.replace("__NAME__", service) + script + SCRIPT_END
    powershell = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    encoded = base64.b64encode(source.encode("utf-16-le")).decode("ascii")
    return [str(powershell), "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded]
