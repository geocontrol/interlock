"""API keys and settings, read from ~/.config/interlock/config.yml or the environment.

Keys are never logged, printed, cached or stored in a project.

    # ~/.config/interlock/config.yml   (chmod 600)
    companies-house: <key>
    charity-commission-primary: <key>
"""

from __future__ import annotations

import os
import stat
import sys
from functools import lru_cache
from pathlib import Path

import yaml

ENV = {
    "companies-house": "INTERLOCK_COMPANIES_HOUSE_KEY",
    "charity-commission-primary": "INTERLOCK_CHARITY_COMMISSION_KEY",
}


def path() -> Path:
    env = os.environ.get("INTERLOCK_CONFIG")
    return Path(env) if env else Path.home() / ".config" / "interlock" / "config.yml"


@lru_cache(maxsize=None)
def _load(p: str) -> dict:
    f = Path(p)
    if not f.exists():
        return {}
    mode = f.stat().st_mode
    if mode & (stat.S_IRWXG | stat.S_IRWXO):
        print(f"warning: {f} can be read by other users; run: chmod 600 {f}", file=sys.stderr)
    data = yaml.safe_load(f.read_text()) or {}
    return data if isinstance(data, dict) else {}


def key(name: str) -> str | None:
    env = ENV.get(name)
    if env and os.environ.get(env):
        return os.environ[env].strip()
    value = _load(str(path())).get(name)
    return str(value).strip() if value else None
