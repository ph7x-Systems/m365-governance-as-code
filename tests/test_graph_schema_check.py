"""A value a Graph rule compares is one the service can send.

`ENTRA-METHOD-003` compared `premigration`, the spelling of the property's
reference page, with a property the service serializes as the schema declares
it, `preMigration`. The rule could not fail, and its test passed because its
fixture was written from the same page. `tools/graph-schema-check.py` puts each
such value to the schema the release check fetches. These hold the comparison
itself to a schema written here, because no test reaches the network.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

_spec = importlib.util.spec_from_file_location(
    "graph_schema_check", ROOT / "tools" / "graph-schema-check.py"
)
check = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check)

SCHEMA = """
<EnumType Name="authenticationMethodsPolicyMigrationState">
  <Member Name="preMigration" Value="0" />
  <Member Name="migrationInProgress" Value="1" />
  <Member Name="migrationComplete" Value="2" />
  <Member Name="unknownFutureValue" Value="3" />
</EnumType>
<EntityType Name="authenticationMethodsPolicy">
  <Property Name="policyMigrationState"
            Type="graph.authenticationMethodsPolicyMigrationState" />
  <Property Name="description" Type="Edm.String" />
</EntityType>
"""

FIELDS = {
    ("entra", "authentication_methods_policy.policy_migration_state"): (
        "policyMigrationState"
    ),
    ("entra", "authentication_methods_policy.description"): "description",
    ("entra", "*.created_at"): "createdDateTime",
}


def _rule(value, *, path="authentication_methods_policy.policy_migration_state"):
    return {
        "id": "ENTRA-TEST-001",
        "service": "entra",
        "condition": {"operator": "equals", "evidence": path, "value": value},
    }


def test_the_prose_spelling_is_refused_and_the_schema_spelling_named():
    [(ok, rule_id, detail)] = check.compared_values(
        [_rule("premigration")], FIELDS, SCHEMA
    )

    assert not ok
    assert rule_id == "ENTRA-TEST-001"
    assert "the schema declares preMigration" in detail


def test_the_member_the_schema_declares_is_accepted():
    [(ok, _, detail)] = check.compared_values([_rule("preMigration")], FIELDS, SCHEMA)

    assert ok
    assert "authenticationMethodsPolicyMigrationState" in detail


def test_every_value_of_a_list_is_put_to_the_enumeration():
    rule = _rule(["preMigration", "migrationinprogress"])
    rule["condition"]["operator"] = "in"

    outcomes = [ok for ok, _, _ in check.compared_values([rule], FIELDS, SCHEMA)]

    assert outcomes == [True, False]


def test_a_property_that_is_not_an_enumeration_is_left_alone():
    """A string compared with a string property is a string, and nothing in the
    schema says which strings the service will send."""
    rule = _rule("anything", path="authentication_methods_policy.description")

    assert check.compared_values([rule], FIELDS, SCHEMA) == []


def test_a_derived_fact_is_named_as_not_checked_rather_than_passed():
    derived = _rule(5, path="global_administrators.assignments")

    assert check.copied_from(derived, FIELDS) is None
    assert check.compared_values([derived], FIELDS, SCHEMA) == []


def test_a_fact_from_a_slice_without_areas_is_found_by_its_name():
    rule = _rule("x", path="guest.created_at")

    assert check.copied_from(rule, FIELDS) == "createdDateTime"


def test_every_graph_slice_declares_fields_the_check_can_read():
    """The fields come from the slices the command line runs, so a slice added
    tomorrow is checked without anybody listing it here."""
    fields = check.graph_fields()

    assert (
        fields[("entra", "authentication_methods_policy.policy_migration_state")]
        == "policyMigrationState"
    )
    assert fields[("entra", "conditional_access_policies.policy_state")] == "state"
