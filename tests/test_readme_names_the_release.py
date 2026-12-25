"""The README names the version it ships with, everywhere it names one.

The README is the project page on PyPI, and the description a release uploads
is frozen with it. 1.0.0b4 shipped a page telling the reader to install
1.0.0b3, which is why the post-release gate exists, and the gate never read the
page: 1.0.0b7, b8, b9 and b10 each shipped one telling the reader to install
1.0.0b6. Held here, where the release gate runs the suite before anything is
uploaded.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _version() -> str:
    with (ROOT / "pyproject.toml").open("rb") as handle:
        return tomllib.load(handle)["project"]["version"]


def test_every_install_command_pins_the_version_being_released() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    pins = re.findall(r"m365-governance-as-code==([0-9A-Za-z.]+)", readme)
    assert pins, "the README carries no pinned install command, so this reads nothing"
    assert set(pins) == {_version()}, (
        f"README pins {sorted(set(pins))}, releasing {_version()}"
    )


def test_the_status_line_names_the_version_being_released() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    status = re.search(r"\*\*Status:\*\* `([^`]+)`", readme)
    assert status, "the README has no status line"
    assert status.group(1) == _version()


def test_no_other_version_of_this_package_is_named_as_current() -> None:
    """A pre-release named in prose as the one to use, beside the pinned one."""
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    named = set(re.findall(r"`(1\.0\.0b\d+)` is a pre-release", readme))
    assert named <= {_version()}, named
