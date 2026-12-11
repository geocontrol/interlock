import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from fakes import FakeSource  # noqa: E402


@pytest.fixture(autouse=True)
def interlock_home(tmp_path, monkeypatch):
    """Every test gets its own empty data folder. Nothing touches ~/.local/share."""
    monkeypatch.setenv("INTERLOCK_HOME", str(tmp_path / "home"))
    return tmp_path / "home"


@pytest.fixture
def fake_source(monkeypatch):
    src = FakeSource()
    monkeypatch.setattr("interlock.cli.make_sources", lambda store: {"wikidata": src})
    return src
