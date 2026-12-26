"""Every link and image in the README resolves where the README is published.

The README is the project page on PyPI, and the description a release uploads
is frozen with it. A relative target resolves against the repository on GitHub
and against nothing on PyPI, so docs/RELEASING.md says every link and image must
be an absolute URL. Nothing read the page for it, and 1.0.0b10 shipped three
relative links, to the live matrix and twice to docs/CLI.md.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

#: Inline links and images, reference definitions, and HTML attributes.
TARGETS = (
    re.compile(r"\]\(\s*<?([^)\s>]+)"),
    re.compile(r"^\s*\[[^\]]+\]:\s*<?(\S+?)>?\s*$", re.MULTILINE),
    re.compile(r"""\b(?:src|href)\s*=\s*["']([^"']+)["']"""),
)


def test_every_link_and_image_in_the_readme_is_an_absolute_url() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    targets = [found for pattern in TARGETS for found in pattern.findall(readme)]
    assert targets, "the README links to nothing, so this reads nothing"
    relative = sorted(
        {target for target in targets if not target.startswith("https://")}
    )
    assert not relative, f"resolves on GitHub and not on PyPI: {relative}"
