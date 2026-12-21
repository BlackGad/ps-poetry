import shutil
import sys
from pathlib import Path

from ps.service import Service, ServiceError


def update(service: Service, new_files: Path, installed_files: Path) -> None:
    service.stop()
    try:
        shutil.copytree(new_files, installed_files, dirs_exist_ok=True)
    finally:
        service.register()


def main() -> None:
    installed_files = Path.home() / "my-app"
    service = Service("com.example.my-app", [sys.executable, str(installed_files / "main.py")])
    try:
        update(service, Path("new-version"), installed_files)
    except (OSError, ServiceError) as error:
        print(f"Update failed: {error}")


if __name__ == "__main__":
    main()
