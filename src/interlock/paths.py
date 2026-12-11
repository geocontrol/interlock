"""Where working data lives. Never inside the repo (see CLAUDE.md)."""

from __future__ import annotations

import os
import re
from pathlib import Path

PROJECT_NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{0,62}$")


def home() -> Path:
    """Root for all projects: $INTERLOCK_HOME, else ~/.local/share/interlock."""
    env = os.environ.get("INTERLOCK_HOME")
    base = Path(env) if env else Path.home() / ".local" / "share" / "interlock"
    return base


RESERVED = {"datasets", "current"}


def check_name(name: str) -> str:
    if name in RESERVED:
        raise ValueError(f"'{name}' is reserved; choose another project name.")
    if not PROJECT_NAME.match(name):
        raise ValueError(
            "Project names use lower-case letters, digits, '-' and '_' (up to 63 characters)."
        )
    return name


def project_dir(name: str) -> Path:
    return home() / check_name(name)


def db_path(name: str) -> Path:
    return project_dir(name) / "interlock.db"


def current_file() -> Path:
    return home() / "current"


def get_current() -> str | None:
    f = current_file()
    if f.exists():
        name = f.read_text().strip()
        return name or None
    return None


def set_current(name: str | None) -> None:
    f = current_file()
    if name is None:
        f.unlink(missing_ok=True)
        return
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(name + "\n")


DATASETS = {"electoral-commission": "donations.csv"}


def dataset_path(name: str) -> Path:
    """Local copy of a dataset the user supplied, shared by all projects."""
    if name not in DATASETS:
        raise ValueError(f"Unknown dataset '{name}'. Known: {', '.join(DATASETS)}")
    return home() / "datasets" / name / DATASETS[name]
