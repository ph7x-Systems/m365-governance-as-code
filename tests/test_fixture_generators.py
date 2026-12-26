"""Every fixture a generator owns is what that generator writes today.

A GENERATED FIXTURE THAT NOBODY REGENERATES IS A HAND-WRITTEN ONE. The
tenant-governance generator stopped running the day its collector learned to
read the authentication methods policy: its transport had no answer for the new
request, and nothing noticed. Its fixtures kept the coverage of a collector that
no longer existed, fixtures written beside them by hand drifted the same way,
and every rule test went on passing against shapes the engine had stopped
producing.

So each generator runs here, into a scratch directory, and what it writes must
be byte for byte what is committed. A generator is found by its name, so one
added tomorrow is held to this without anybody adding it to a list.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
GENERATORS = sorted((ROOT / "tools").glob("*-fixtures.py"))


def _load(path: Path, monkeypatch):
    """A generator is a script, not a package, so it is loaded by its path.

    Registered while it runs, because a dataclass resolves its annotations
    through the module it was defined in.
    """
    spec = importlib.util.spec_from_file_location(path.stem.replace("-", "_"), path)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)
    spec.loader.exec_module(module)
    return module


def test_the_generators_are_found():
    """An empty glob would turn the test below into a skip, and a skip is not
    a pass."""
    assert GENERATORS


@pytest.mark.parametrize("path", GENERATORS, ids=lambda p: p.stem)
def test_a_generator_writes_exactly_what_is_committed(path, tmp_path, monkeypatch):
    module = _load(path, monkeypatch)
    committed = Path(module.OUT)
    monkeypatch.setattr(module, "OUT", tmp_path)

    assert module.main() == 0
    written = sorted(tmp_path.glob("*.json"))
    assert written, f"{path.name} wrote nothing"

    missing = [p.name for p in written if not (committed / p.name).is_file()]
    assert not missing, f"{path.name} writes fixtures nobody committed: {missing}"
    stale = [
        p.name for p in written if p.read_bytes() != (committed / p.name).read_bytes()
    ]
    assert not stale, (
        f"{path.name} no longer writes what is committed for {', '.join(stale)}. "
        f"Run `python tools/{path.name}` and review what changed: a fixture that "
        "differs from its generator is a shape the collector does not produce."
    )
