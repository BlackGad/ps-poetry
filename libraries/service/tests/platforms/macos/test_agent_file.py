import plistlib
from pathlib import Path

from ps.service import ServiceStatus
from ps.service._definition import ServiceDefinition
from ps.service.platforms.macos._agent_file import AgentFile


def test_agent_records_command_and_only_restarts_after_failure(tmp_path: Path) -> None:
    agent = AgentFile(ServiceDefinition("my-app", ["/opt/python", "app.py"], "My app"), tmp_path)
    assert agent.status() is ServiceStatus.NOT_REGISTERED
    agent.write()
    assert agent.path == tmp_path / "Library" / "LaunchAgents" / "my-app.plist"
    assert plistlib.loads(agent.path.read_bytes()) == {
        "Label": "my-app",
        "ProgramArguments": ["/opt/python", "app.py"],
        "RunAtLoad": True,
        "KeepAlive": {"SuccessfulExit": False},
        "ThrottleInterval": 10,
    }
    assert agent.status() is ServiceStatus.REGISTERED
    assert AgentFile(ServiceDefinition("my-app", ["/opt/other"], ""), tmp_path).status() is ServiceStatus.OUTDATED
