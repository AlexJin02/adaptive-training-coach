"""Stage the installed Mac app outside Documents while keeping its data separate."""

import os
import shutil
import sys
import sysconfig
import tempfile
import venv
from pathlib import Path

from dotenv import dotenv_values, set_key

project = Path(__file__).resolve().parents[2]
support = Path.home() / "Library/Application Support/Adaptive Training Coach"
database = support / "data/training_coach.db"
current = support / "current"


def stage() -> None:
    settings = dotenv_values(project / ".env")
    if (
        not database.is_file()
        or settings.get("DATABASE_URL") != f"sqlite:///{database}"
    ):
        sys.exit(
            "Verify the installed database and project DATABASE_URL before updating."
        )
    os.umask(0o077)
    release = Path(tempfile.mkdtemp(prefix="release-", dir=support))
    backend = release / "backend"
    try:
        for name in ("app", "alembic"):
            shutil.copytree(
                project / "backend" / name,
                backend / name,
                ignore=shutil.ignore_patterns("__pycache__"),
            )
        shutil.copy2(project / "backend/alembic.ini", backend / "alembic.ini")
        shutil.copytree(project / "frontend/dist", release / "frontend/dist")
        # Recreate the interpreter links and use the project's tested offline packages.
        environment = backend / ".venv"
        venv.EnvBuilder(symlinks=True).create(environment)
        packages = Path(sysconfig.get_path("purelib"))
        shutil.copytree(
            packages,
            environment / packages.relative_to(sys.prefix),
            dirs_exist_ok=True,
            symlinks=True,
            ignore=shutil.ignore_patterns("__editable__*", "__pycache__"),
        )
        for key, value in settings.items():
            if value is not None and not key.startswith(("STRAVA_", "VITE_")):
                set_key(release / ".env", key, value)
        (backend / "data").symlink_to(support / "data", target_is_directory=True)
        link = release / "current"
        link.symlink_to(release, target_is_directory=True)
        link.replace(current)
    except BaseException:
        shutil.rmtree(release)
        raise
    print(f"Staged {release}")


if __name__ == "__main__":
    stage()
