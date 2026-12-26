"""What every Graph slice does the same way: the fields it copies into facts.

Nothing here reaches a service. Each test hands `addressable` one property in
a shape Microsoft's reference documents and reads the fact it writes.
"""

from __future__ import annotations

import pytest

from m365_governance import graph_slice


def _fact(value):
    return graph_slice.addressable({"fact": "prop"}, {"prop": value}, of="policy")[
        "fact"
    ]


def test_a_member_that_was_read_is_observed():
    assert _fact("everyone") == {
        "state": "observed",
        "value": "everyone",
        "raw": {"field": "prop", "value": "everyone"},
    }


@pytest.mark.parametrize(
    "value",
    [
        "unknownFutureValue",
        ["mfa", "unknownFutureValue"],
        "password,unknownFutureValue",
        ["fido2", "password, unknownFutureValue"],
    ],
)
def test_the_sentinel_is_a_member_nobody_read(value):
    """Alone, in a collection, or in the comma-separated string a flags
    enumeration is serialized as: each says a member is there that this read
    did not ask to see, so none is a value a rule may compare."""
    fact = _fact(value)

    assert fact["state"] == "partial"
    assert "value" not in fact
    assert fact["raw"] == {"field": "prop", "value": value}
    assert "`unknownFutureValue`" in fact["detail"]
    assert "Which member it is was not read." in fact["detail"]


@pytest.mark.parametrize(
    "value",
    ["unknownFutureValues", "an unknownFutureValue", ["mfa", "block"], 0, False],
)
def test_only_the_member_itself_is_the_sentinel(value):
    assert _fact(value)["state"] == "observed"


def test_a_property_that_is_not_there_is_still_absent():
    fact = graph_slice.addressable({"fact": "prop"}, {}, of="policy")["fact"]
    assert fact["state"] == "missing"
