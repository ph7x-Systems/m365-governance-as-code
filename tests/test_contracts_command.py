"""The contract bundle is a released artefact, obtainable without this clone.

R8's exact claim was that nothing could answer "is this bundle current?" by any
automated means: the engine could change `run.schema.json` and every consumer
gate stayed green, because the bundle existed only inside this repository and
the consumer's copy was whatever somebody last remembered to paste.

So the bundle ships in the wheel and `m365-governance contracts --out` writes
it. These tests are about the three things that made it unobtainable.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "src" / "m365_governance" / "data"


def test_the_declared_contract_version_is_the_engine_s_own():
    """It was a frozen constant whose comment said it moved when a schema moved.

    It did not. `run`, `run-set` and `assessment` went from 2.0.0 to 3.0.0 and
    this stayed at 1.0.0 — so a consumer comparing it across a BREAKING change
    saw no change at all, which is the one question it exists to answer.
    """
    import m365_governance

    manifest = json.loads(
        (DATA / "generated" / "manifest.json").read_text(encoding="utf-8")
    )

    assert manifest["contract_version"] == m365_governance.__version__


def test_the_archived_contracts_are_declared_in_the_manifest():
    """A contract with history, and not one that pretends its past never was.

    An installed engine that lacked them would refuse a document declaring an
    archived contract as UNKNOWN rather than as valid-and-unsupported, which
    are different sentences: one says the document is wrong, the other says
    this build cannot read it.
    """
    manifest = json.loads(
        (DATA / "generated" / "manifest.json").read_text(encoding="utf-8")
    )
    archived = [
        uri for uri, e in manifest["schemas"].items() if "archive/" in e["path"]
    ]

    assert archived, "the bundle declares no archived contract"
    for uri in archived:
        path = DATA / manifest["schemas"][uri]["path"]
        assert path.is_file()


def test_the_command_writes_a_bundle_a_consumer_can_vendor(tmp_path):
    done = subprocess.run(
        [
            sys.executable,
            "-m",
            "m365_governance.cli",
            "contracts",
            "--out",
            str(tmp_path),
        ],
        capture_output=True,
        text=True,
        cwd=ROOT,
    )
    assert done.returncode == 0, done.stderr

    manifest = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["schemas"]

    # Every schema the manifest declares arrived, at the path it declares, and
    # claims the identity it is registered under.
    for uri, entry in manifest["schemas"].items():
        written = tmp_path / entry["path"]
        assert written.is_file(), f"{uri} is declared and was not written"
        assert json.loads(written.read_text(encoding="utf-8"))["$id"] == uri

    assert list((tmp_path / "csharp").glob("*.g.cs"))


def test_the_written_bundle_matches_the_one_in_this_repository(tmp_path):
    """Written from the installation, and identical to what is published here.

    If the two could differ, a consumer's bundle would depend on which of the
    two paths somebody happened to use.
    """
    subprocess.run(
        [
            sys.executable,
            "-m",
            "m365_governance.cli",
            "contracts",
            "--out",
            str(tmp_path),
        ],
        capture_output=True,
        text=True,
        cwd=ROOT,
        check=True,
    )
    here = json.loads(
        (DATA / "generated" / "manifest.json").read_text(encoding="utf-8")
    )
    there = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))

    assert here == there
    for entry in here["schemas"].values():
        assert (tmp_path / entry["path"]).read_bytes() == (
            DATA / entry["path"]
        ).read_bytes()


@pytest.mark.parametrize("directory", ["schemas", "generated"])
def test_the_wheel_would_carry_it(directory):
    """The files are carried, and this no longer checks HOW.

    It used to assert the exact globs: `schemas/**/*.json` present,
    `schemas/*.json` absent -- because the non-recursive form had matched six
    files and silently left the four archived contracts out, and an installed
    engine could not read a document declaring one.

    That was the right lesson written in the wrong place. Asserting the
    remembered strings made this test part of the same positive enumeration it
    was protecting against: the declaration was later found to name directories
    only, `data/live-proof.json` never entered a wheel, and this test passed
    throughout because the two strings it knew about were still there.

    The declaration is now total and `tests/test_distribution.py` holds it
    there. So this asserts the outcome instead: the files exist and nothing
    under the declaration can miss them.
    """
    from m365_governance.resources import packaged

    present = sorted(packaged(directory).rglob("*"))
    assert present, f"{directory}/ is empty in the source tree"

    if directory == "schemas":
        # The four that were silently dropped. Named because they are the
        # reason this test exists, not because the list is exhaustive.
        assert any(p.parent.name == "archive" for p in present), (
            "no archived contract is present, and an engine that cannot read a "
            "document declaring one refuses it as unknown rather than as valid "
            "and unsupported"
        )
    else:
        names = {p.name for p in present}
        assert "manifest.json" in names
        assert any(n.endswith(".g.cs") for n in names)


def test_every_sample_the_bundle_ships_declares_the_current_contract():
    """A sample frozen at an old version is a reference that refuses to load.

    `classification.json` shipped in the published contract bundle declaring
    engine `1.0.0b1` and `assessment/4.1.0`, eight betas behind. Nothing
    regenerated it and nothing checked it, so a downstream reader vendoring the
    bundle got one sample it could parse and one it had to refuse -- correctly,
    because a document of an older contract is valid and unsupported, not
    something to reinterpret.

    It is the same shape as every other artefact with no generator, in the one
    place where a consumer treats what we ship as the reference. It has a
    generator now, and this is what would have said so.
    """
    import json

    from m365_governance.collecting import packaged

    current = json.loads(
        (packaged("schemas") / "assessment.schema.json").read_text(encoding="utf-8")
    )["$id"]

    stale = {}
    for path in sorted((packaged("fixtures") / "assessment").glob("*.json")):
        declared = json.loads(path.read_text(encoding="utf-8")).get("$schema")
        if declared != current:
            stale[path.name] = declared

    assert not stale, (
        f"sample assessments declaring an older contract than {current}: "
        f"{stale}. Run `python tools/examples.py`."
    )


def test_the_command_itself_writes_the_bundle_and_says_what_it_wrote(tmp_path, capsys):
    """In this process, so the command's own lines are measured and not only
    the function it calls."""
    import m365_governance.cli as cli

    out = tmp_path / "bundle"
    assert cli.main(["contracts", "--out", str(out)]) == 0
    assert (out / "manifest.json").is_file() or any(out.rglob("*.json"))
    assert "schemas" in capsys.readouterr().out


# ---------------------------------------------------------------------------
# what the command may remove: what it wrote, and nothing else
# ---------------------------------------------------------------------------


def _contracts(out: Path) -> int:
    import m365_governance.cli as cli

    return cli.main(["contracts", "--out", str(out)])


def test_folders_it_did_not_write_are_left_alone(tmp_path, capsys):
    """It deleted `schemas/` and `csharp/` under the directory it was given,
    whatever they held, so naming a project's root deleted two of its
    folders."""
    (tmp_path / "schemas").mkdir()
    (tmp_path / "schemas" / "ours.schema.json").write_text("{}", encoding="utf-8")
    (tmp_path / "csharp").mkdir()
    (tmp_path / "csharp" / "Ours.cs").write_text("class Ours {}", encoding="utf-8")

    assert _contracts(tmp_path) == 2

    assert (tmp_path / "schemas" / "ours.schema.json").read_text() == "{}"
    assert (tmp_path / "csharp" / "Ours.cs").read_text() == "class Ours {}"
    assert not (tmp_path / "manifest.json").exists()
    assert "no bundle manifest says this command wrote it" in capsys.readouterr().err


def test_an_earlier_bundle_is_replaced_file_by_file(tmp_path):
    """What an earlier run wrote goes, a schema the new contract dropped
    included, and a file somebody put beside it stays."""
    out = tmp_path / "bundle"
    assert _contracts(out) == 0
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    manifest["schemas"]["https://example.invalid/dropped/1.0.0"] = {
        "path": "schemas/archive/dropped-1.0.0.schema.json",
        "digest": "0" * 64,
    }
    (out / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    (out / "schemas" / "archive" / "dropped-1.0.0.schema.json").write_text("{}")
    (out / "schemas" / "NOTES.md").write_text("kept", encoding="utf-8")
    (out / "README.md").write_text("kept", encoding="utf-8")

    assert _contracts(out) == 0

    assert not (out / "schemas" / "archive" / "dropped-1.0.0.schema.json").exists()
    assert (out / "schemas" / "NOTES.md").read_text() == "kept"
    assert (out / "README.md").read_text() == "kept"
    shipped = (DATA / "generated" / "manifest.json").read_text(encoding="utf-8")
    assert (out / "manifest.json").read_text(encoding="utf-8") == shipped


def test_a_manifest_naming_a_path_outside_its_folders_is_not_obeyed(tmp_path):
    """A manifest is read, never obeyed: the paths it names decide nothing
    this command removes unless they lie where the command writes."""
    out = tmp_path / "bundle"
    assert _contracts(out) == 0
    beside = tmp_path / "beside.json"
    beside.write_text("{}", encoding="utf-8")
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    manifest["schemas"]["https://example.invalid/escape/1.0.0"] = {
        "path": "../beside.json",
        "digest": "0" * 64,
    }
    (out / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    assert _contracts(out) == 2

    assert beside.read_text() == "{}"
    assert (out / "manifest.json").exists()


def test_a_file_the_earlier_manifest_does_not_list_is_not_overwritten(tmp_path, capsys):
    """Where the new bundle would write over a file nobody can show this
    command wrote, it refuses before removing anything."""
    out = tmp_path / "bundle"
    assert _contracts(out) == 0
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    model = manifest["generated"].pop(0)
    (out / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    (out / "csharp" / model).write_text("// edited by hand", encoding="utf-8")
    listed = sorted(p for p in out.rglob("*") if p.is_file())

    assert _contracts(out) == 2

    assert (out / "csharp" / model).read_text() == "// edited by hand"
    assert sorted(p for p in out.rglob("*") if p.is_file()) == listed
    assert f"csharp/{model}" in capsys.readouterr().err


def test_a_file_named_as_the_directory_is_refused(tmp_path):
    out = tmp_path / "bundle"
    out.write_text("not a directory", encoding="utf-8")

    assert _contracts(out) == 2
    assert out.read_text() == "not a directory"
