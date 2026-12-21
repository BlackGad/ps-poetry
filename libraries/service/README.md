# Overview

[![PyPI](https://img.shields.io/pypi/v/ps-service)](https://pypi.org/project/ps-service/)
[![Python](https://img.shields.io/pypi/pyversions/ps-service)](https://pypi.org/project/ps-service/)
[![License](https://img.shields.io/pypi/l/ps-service)](https://pypi.org/project/ps-service/)

PS Service is a Python library that keeps a program running in the background for the current user. The program starts at login, returns after a crash, and can be stopped, updated, and removed. Administrator rights are not required.

The library registers the program with the tool that each system already provides: Task Scheduler on Windows, launchd on macOS, and systemd on Linux. One `Service` class covers all three.

For working project examples, see the [ps-poetry-examples](https://github.com/BlackGad/ps-poetry-examples) repository.

# Installation

```bash
pip install ps-service
```

Or with Poetry:

```bash
poetry add ps-service
```

On Windows, installation also installs `pywin32`. macOS and Linux need no additional Python packages.

# Quick Start

```python
import sys
from ps.service import Service

service = Service("com.example.my-app", [sys.executable, "/home/me/my-app/main.py"], "My app")
service.register()    # starts now and at every login
service.unregister()  # stops and removes it
```

[View full example](https://github.com/BlackGad/ps-poetry/blob/main/examples/ps-service/basic_usage_example.py)

# Define a Service

A `Service` describes what should run. Creating the object changes nothing on the computer. It accepts the following parameters:

* `name` (str) — Identifies the service for the current user. It starts with a letter or digit and can also contain dots, dashes, and underscores. A reverse domain name such as `com.example.my-app` avoids conflicts.
* `command` (list[str]) — The program and its arguments. The program must be an absolute path. Absolute paths are recommended for the arguments too, because each system starts the program in a different working directory.
* `description` (str, optional) — Text shown by Task Scheduler and systemd. The name is used when it is omitted.

An invalid name or command raises `ValueError`. On Windows, this includes a command that contains `%` or `$(`, because Task Scheduler expands them. The command is stored in a file or task that other programs of the same user can read, so it should not contain passwords or keys.

# Register and Remove

`register()` can be called repeatedly. It creates a missing entry, replaces an entry that differs from the current definition, and starts the program if it is not running. It returns `True` when the entry was created or replaced, and `False` when it was already current.

`unregister()` stops the program and removes the entry. It returns `False` when there was no entry. A program that still runs after its entry was deleted by hand is stopped too.

All methods raise `ServiceError` when the system tool is unavailable or refuses the request. When a first registration fails, the library tries to remove the incomplete entry. After an error, the same call can be repeated and completes what is missing. Until then, the program can be stopped or still running.

# Check the Status

`status()` compares the entry on the computer with the current definition and returns a `ServiceStatus`:

* `NOT_REGISTERED` — There is no entry with this name.
* `REGISTERED` — The entry matches the definition. The program can still be stopped.
* `OUTDATED` — The entry differs from the definition or, on Windows and Linux, is disabled. `register()` repairs it.

The status describes the entry, not the health of the program. An application that needs a health check should provide its own.

# Stop and Update

`stop()` ends the program and cancels a pending restart, and the entry stays in place. The program starts again at the next login or the next `register()`. This allows its files to be replaced safely:

```python
service.stop()
try:
    replace_files()
finally:
    service.register()
```

[View full example](https://github.com/BlackGad/ps-poetry/blob/main/examples/ps-service/update_example.py)

On Windows, `stop()` sends `CTRL_BREAK` (Python's `SIGBREAK`) to a program with a console and gives it up to 20 seconds to exit. A program without a console is ended at once. On macOS and Linux it sends `SIGTERM`, with up to 20 seconds on macOS and the systemd stop timeout (90 seconds by default) on Linux. Any remaining processes the program started are ended too. An exit with code 0 is final until the next login or `register()`.

# Platform Behavior

A program that exits with a code other than 0 is restarted. The delay and the limit follow the system:

| System | Entry | Restart delay | Gives up |
| --- | --- | --- | --- |
| Windows | Task Scheduler task | 2 seconds | After 5 runs in a row shorter than a minute |
| macOS | LaunchAgent in `~/Library/LaunchAgents` | At least 10 seconds between starts | Keeps trying |
| Linux | systemd user unit in `~/.config/systemd/user` | 2 seconds | After 5 starts within a minute |

The following conditions apply:

* **Windows** — The program runs without a console window, on battery power, and without a time limit. A small Python process watches it, so the Python environment that called `register()` must stay in place and must contain `ps-service`. After a crash, processes that the program had started can keep running until the service stops. Apart from a disabled task, changes made by hand in Task Scheduler are not detected.
* **macOS** — Registration and status checks require a desktop login session.
* **Linux** — All methods require a systemd user session and systemd 242 or later. The program ends after the last session of the user closes and starts at the next first login. With lingering enabled for that user, it starts with the computer and keeps running.
