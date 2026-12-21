import sys
from pathlib import Path

from ps.service import Service, ServiceStatus


def main() -> None:
    program = Path(__file__).with_name("my_app.py").resolve()
    service = Service("com.example.my-app", [sys.executable, str(program)], "My app")

    if service.register():
        print("Registered and started")
    else:
        print("Already registered, started if it was stopped")

    print(service.status() is ServiceStatus.REGISTERED)  # True

    if service.unregister():
        print("Stopped and removed")


if __name__ == "__main__":
    main()
