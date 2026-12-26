#!/usr/bin/env python3
"""Regenerate the tenant-governance fixtures from the collector itself.

A FIXTURE WRITTEN BY HAND IS A SECOND IMPLEMENTATION OF THE COLLECTOR. It
starts identical, and it stops being identical the first time the collector
learns a field -- at which point the rules are being tested against a shape the
engine no longer produces, and the tests still pass. So these are produced by
running the real `collect()` against a transport that answers with the objects
Microsoft's own reference documents, and the only thing written here is what
that transport says.

WHAT THE TRANSPORT IS ALLOWED TO SAY. Every object below is the documented
shape of the resource, with values chosen to put a rule on each side of its
condition. Nothing was observed in a tenant, and no fixture here claims it was:
`acquisition` says `collected` because that is what the collector writes, and
what proves a live read is the live-proof record, not a file in this directory.

    python tools/tenant-governance-fixtures.py
"""

from __future__ import annotations

import base64
import json
import pathlib
import sys
from dataclasses import dataclass

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "src"))

from m365_governance import tenant_governance  # noqa: E402
from m365_governance.collecting import SLICES  # noqa: E402
from m365_governance.graph import GraphReader  # noqa: E402

OUT = (
    pathlib.Path(__file__).resolve().parent.parent
    / "src/m365_governance/data/fixtures/entra"
)

TENANT = "https://contoso-admin.sharepoint.com"
OBSERVED_AT = "2026-08-23T09:00:00Z"

ROLES = "roleAssignments"
POLICY = "authorizationPolicy"
METHODS = "authenticationMethodsPolicy"


#: The authorization policy as Microsoft's reference documents it, with the
#: default-user-role block filled in. Two variants differ only in values.
def policy(**over):
    default = {
        "allowedToCreateApps": True,
        "allowedToCreateSecurityGroups": True,
        "allowedToCreateTenants": True,
        "allowedToReadOtherUsers": True,
        "allowedToReadBitlockerKeysForOwnedDevice": True,
        "permissionGrantPoliciesAssigned": [
            "ManagePermissionGrantsForSelf.microsoft-user-default-legacy"
        ],
    }
    default.update(over.pop("defaultUserRolePermissions", {}))
    body = {
        "@odata.context": "https://graph.microsoft.com/v1.0/$metadata#policies/authorizationPolicy/$entity",
        "id": "authorizationPolicy",
        "displayName": "Authorization Policy",
        "description": (
            "Used to manage authorization related settings across the company."
        ),
        "allowInvitesFrom": "everyone",
        "allowUserConsentForRiskyApps": False,
        "allowEmailVerifiedUsersToJoinOrganization": True,
        "allowedToSignUpEmailBasedSubscriptions": True,
        "allowedToUseSSPR": True,
        "blockMsolPowerShell": False,
        "guestUserRoleId": "10dae51f-b6af-4016-8d66-8c2a99b929b3",
        "defaultUserRolePermissions": default,
    }
    body.update(over)
    return body


#: A property the service did not send. Removed rather than set to `None`,
#: because a JSON `null` and an absent property are different answers.
ABSENT = object()


def configurations(*, sms="disabled", voice="disabled"):
    """The two method configurations a rule reads, as the service expands them."""
    return [
        {
            "@odata.type": "#microsoft.graph.smsAuthenticationMethodConfiguration",
            "id": "Sms",
            "state": sms,
        },
        {
            "@odata.type": "#microsoft.graph.voiceAuthenticationMethodConfiguration",
            "id": "Voice",
            "state": voice,
        },
    ]


#: The authentication methods policy as Microsoft's reference documents it,
#: with the configurations the service expands on the same read. The cases that
#: keep the methods document vary it; every other case answers it unchanged,
#: because the collector reads it and a run reports the whole of what it read
#: in every document's coverage.
def methods_policy(**over):
    body = {
        "id": "authenticationMethodsPolicy",
        "displayName": "Authentication Methods Policy",
        "description": "The tenant-wide policy that controls authentication methods.",
        "lastModifiedDateTime": "2026-08-01T09:00:00Z",
        "policyVersion": "1.5",
        "policyMigrationState": "migrationComplete",
        "registrationEnforcement": {
            "authenticationMethodsRegistrationCampaign": {
                "snoozeDurationInDays": 1,
                "state": "default",
                "excludeTargets": [],
                "includeTargets": [],
            }
        },
        "authenticationMethodConfigurations": configurations(),
    }
    for name, value in over.items():
        if value is ABSENT:
            body.pop(name, None)
        else:
            body[name] = value
    return body


def assignment(n: int, *, synced=None, service_principal=False):
    """One role assignment, and the principal it points at.

    THE ASSIGNMENT CARRIES AN IDENTIFIER AND NOTHING ELSE, because that is what
    the collector asks for. The account itself is answered separately, by the
    transport below, with the two fields the collector selected -- so a display
    name has nowhere to appear even in a fixture.
    """
    kind = "sp" if service_principal else "user"
    return (
        {
            "id": f"assignment-{n}",
            "principalId": f"{kind}-{n:04d}-0000-4000-8000-00000000000{n}",
            "directoryScopeId": "/",
        },
        synced,
    )


def token() -> str:
    """A stand-in application token holding what the slice declares.

    TAKEN FROM THE SLICE, NOT WRITTEN BESIDE IT. The list here was two of the
    scopes, so every fixture recorded an identity that could not have made the
    principal probe its own counts came from: that read needs `User.Read.All`.
    """
    body = {
        "tid": "c0ffee00-0000-4000-8000-000000000001",
        "roles": list(SLICES[tenant_governance.NAME].permissions),
    }
    payload = base64.urlsafe_b64encode(json.dumps(body).encode()).decode().rstrip("=")
    return f"header.{payload}.signature"


#: What Microsoft Graph answers an identity that may not read a surface.
DENIED = {
    "error": {
        "code": "Authorization_RequestDenied",
        "message": "Insufficient privileges to complete the operation.",
    }
}


def routed(*, roles, authorization, methods=None, refuses=()):
    """A transport that answers the four shapes this collector asks for.

    The principal probe is the interesting one: it answers `404` for anything
    that is not a user, which is how the collector tells a service principal
    from a person without ever asking what either is called. A surface named in
    `refuses` answers `403`, as the service does when the identity holds no
    permission that reads it.
    """
    accounts = {a["principalId"]: synced for a, synced in roles}
    methods = methods_policy() if methods is None else methods

    def transport(url, _token):
        if any(surface in url for surface in refuses):
            return (403, json.dumps(DENIED), {})
        if ROLES in url:
            return (200, json.dumps({"value": [a for a, _ in roles]}), {})
        if "/users/" in url:
            principal = url.split("/users/")[1].split("?")[0]
            if not principal.startswith("user-"):
                missing = {"error": {"code": "Request_ResourceNotFound"}}
                return (404, json.dumps(missing), {})
            body = {"id": principal}
            if accounts[principal] is not ...:
                body["onPremisesSyncEnabled"] = accounts[principal]
            return (200, json.dumps(body), {})
        if METHODS in url:
            return (200, json.dumps(methods), {})
        if POLICY in url:
            return (200, json.dumps(authorization), {})
        raise AssertionError(f"nothing was configured for {url}")

    return transport


#: The document each kind of fixture keeps. A collection produces one document
#: per area; a fixture is one document, and its case says which one.
POLICY_DOCUMENT = "authorization-policy"
ROLES_DOCUMENT = "privileged-role-summary"
METHODS_DOCUMENT = "authentication-methods-policy"

#: The guest role templates Microsoft publishes, by what they let a guest do.
RESTRICTED_GUEST = "2af84b1e-32c8-42b7-82bc-daa82404023b"
MEMBER_USER = "a0b1b346-4d3e-4e8b-98f8-753987be4970"

#: When the methods cases were first written down. Kept, because the date is
#: part of the document and nothing about the methods changed since.
METHODS_OBSERVED_AT = "2026-08-24T10:00:00Z"

TWO_ADMINISTRATORS = [assignment(1, synced=None), assignment(2, synced=None)]


@dataclass(frozen=True)
class Case:
    """One fixture: what the transport answers, and which document is kept."""

    keeps: str
    roles: list
    authorization: dict
    methods: dict | None = None
    observed_at: str = OBSERVED_AT
    refuses: tuple[str, ...] = ()


#: Each entry exists to put at least one rule on a side of its condition it is
#: not otherwise on, or on a side by a route no other entry takes.
CASES = {
    "entra-authorization-policy-open-defaults": Case(
        POLICY_DOCUMENT,
        TWO_ADMINISTRATORS,
        policy(allowUserConsentForRiskyApps=True),
    ),
    "entra-authorization-policy-restrained": Case(
        POLICY_DOCUMENT,
        TWO_ADMINISTRATORS,
        policy(
            allowInvitesFrom="adminsAndGuestInviters",
            allowUserConsentForRiskyApps=False,
            defaultUserRolePermissions={
                "allowedToCreateApps": False,
                "allowedToCreateTenants": False,
                "allowedToReadBitlockerKeysForOwnedDevice": False,
                "permissionGrantPoliciesAssigned": [],
            },
        ),
    ),
    # Microsoft's own reference says, in capitals, do not set this to false.
    "entra-authorization-policy-directory-unreadable": Case(
        POLICY_DOCUMENT,
        TWO_ADMINISTRATORS,
        policy(
            allowInvitesFrom="adminsAndGuestInviters",
            defaultUserRolePermissions={
                "allowedToReadOtherUsers": False,
                "allowedToCreateApps": False,
                "allowedToCreateTenants": False,
                "permissionGrantPoliciesAssigned": [],
            },
        ),
    ),
    "entra-authorization-policy-closed-defaults": Case(
        POLICY_DOCUMENT,
        TWO_ADMINISTRATORS,
        policy(
            allowEmailVerifiedUsersToJoinOrganization=False,
            allowUserConsentForRiskyApps=True,
            blockMsolPowerShell=True,
            guestUserRoleId=RESTRICTED_GUEST,
        ),
    ),
    "entra-authorization-policy-guests-as-members": Case(
        POLICY_DOCUMENT,
        TWO_ADMINISTRATORS,
        policy(allowUserConsentForRiskyApps=True, guestUserRoleId=MEMBER_USER),
    ),
    # USER CONSENT, NARROWED AND NOT OFF. The verified-publisher policy beside
    # the developer consent Microsoft's own example keeps, so the consent rule
    # passes on a restriction rather than on an empty list.
    "entra-authorization-policy-consent-verified-publishers": Case(
        POLICY_DOCUMENT,
        TWO_ADMINISTRATORS,
        policy(
            defaultUserRolePermissions={
                "permissionGrantPoliciesAssigned": [
                    "ManagePermissionGrantsForSelf.microsoft-user-default-low",
                    "ManagePermissionGrantsForOwnedResource.DeveloperConsent",
                ]
            }
        ),
    ),
    # A CUSTOM CONSENT POLICY. What it admits is written in the policy, which
    # the collection does not read, so the consent rule cannot conclude.
    "entra-authorization-policy-consent-custom": Case(
        POLICY_DOCUMENT,
        TWO_ADMINISTRATORS,
        policy(
            defaultUserRolePermissions={
                "permissionGrantPoliciesAssigned": [
                    "ManagePermissionGrantsForSelf.contoso-user-consent"
                ]
            }
        ),
    ),
    "entra-global-administrators-too-many": Case(
        ROLES_DOCUMENT,
        [assignment(n, synced=None) for n in range(1, 8)],
        policy(allowInvitesFrom="adminsAndGuestInviters"),
    ),
    "entra-global-administrators-single-account": Case(
        ROLES_DOCUMENT,
        [assignment(1, synced=None)],
        policy(allowInvitesFrom="adminsAndGuestInviters"),
    ),
    "entra-global-administrators-all-synced": Case(
        ROLES_DOCUMENT,
        [assignment(n, synced=True) for n in range(1, 4)],
        policy(allowInvitesFrom="adminsAndGuestInviters"),
    ),
    "entra-global-administrators-healthy": Case(
        ROLES_DOCUMENT,
        [
            assignment(1, synced=None),
            assignment(2, synced=None),
            assignment(3, synced=True),
            assignment(4, service_principal=True),
        ],
        policy(allowInvitesFrom="adminsAndGuestInviters"),
    ),
    "entra-authentication-methods-telephony-off": Case(
        METHODS_DOCUMENT,
        TWO_ADMINISTRATORS,
        policy(),
        methods_policy(),
        METHODS_OBSERVED_AT,
    ),
    "entra-authentication-methods-sms-enabled": Case(
        METHODS_DOCUMENT,
        TWO_ADMINISTRATORS,
        policy(),
        methods_policy(
            authenticationMethodConfigurations=configurations(sms="enabled")
        ),
        METHODS_OBSERVED_AT,
    ),
    "entra-authentication-methods-voice-enabled": Case(
        METHODS_DOCUMENT,
        TWO_ADMINISTRATORS,
        policy(),
        methods_policy(
            authenticationMethodConfigurations=configurations(voice="enabled")
        ),
        METHODS_OBSERVED_AT,
    ),
    # `preMigration`, as the service's schema declares the member and as
    # Microsoft's example response shows it. The property's reference page
    # spells it `premigration`, and this case once did too, which is how a rule
    # comparing that spelling passed its own test and could fail no tenant.
    "entra-authentication-methods-premigration": Case(
        METHODS_DOCUMENT,
        TWO_ADMINISTRATORS,
        policy(),
        methods_policy(
            policyMigrationState="preMigration",
            authenticationMethodConfigurations=configurations(
                sms="enabled", voice="enabled"
            ),
        ),
        METHODS_OBSERVED_AT,
    ),
    "entra-authentication-methods-migration-in-progress": Case(
        METHODS_DOCUMENT,
        TWO_ADMINISTRATORS,
        policy(),
        methods_policy(policyMigrationState="migrationInProgress"),
        METHODS_OBSERVED_AT,
    ),
    # The service expands every configuration on this read, so an empty list
    # is a response that did not say what was expected, never a tenant with
    # every method off.
    "entra-authentication-methods-states-absent": Case(
        METHODS_DOCUMENT,
        TWO_ADMINISTRATORS,
        policy(),
        methods_policy(authenticationMethodConfigurations=[]),
        METHODS_OBSERVED_AT,
    ),
    "entra-authentication-methods-migration-state-absent": Case(
        METHODS_DOCUMENT,
        TWO_ADMINISTRATORS,
        policy(),
        methods_policy(
            policyMigrationState=ABSENT, authenticationMethodConfigurations=[]
        ),
        METHODS_OBSERVED_AT,
    ),
    # A MEMBER THIS READ DID NOT ASK FOR. Graph answers `unknownFutureValue` for
    # a member added to an evolvable enumeration after the ones a request asks
    # for. The setting holds a member nobody read, and the rule over it answers
    # `unknown`, where it once passed because the value equalled no member it
    # knew.
    "entra-authentication-methods-future-migration-state": Case(
        METHODS_DOCUMENT,
        TWO_ADMINISTRATORS,
        policy(),
        methods_policy(policyMigrationState="unknownFutureValue"),
        METHODS_OBSERVED_AT,
    ),
    "entra-authorization-policy-future-invitations": Case(
        POLICY_DOCUMENT,
        TWO_ADMINISTRATORS,
        policy(allowInvitesFrom="unknownFutureValue"),
    ),
    # REFUSED, AND FILED UNDER THE RESOURCE THE READ WOULD HAVE DESCRIBED. Each
    # surface here is a singleton of the tenant, so its identity is known before
    # it is read, and every rule over it is shown a tenant saying no rather than
    # nothing at all. The rest of the collection is read as usual.
    "entra-authorization-policy-closed-defaults-refused": Case(
        POLICY_DOCUMENT,
        TWO_ADMINISTRATORS,
        policy(),
        refuses=(POLICY,),
    ),
    "entra-global-administrators-all-synced-refused": Case(
        ROLES_DOCUMENT,
        [assignment(n, synced=True) for n in range(1, 4)],
        policy(allowInvitesFrom="adminsAndGuestInviters"),
        refuses=(ROLES,),
    ),
    # ONE PRINCIPAL REFUSED. The assignments arrive and one of the two accounts
    # holding the role is refused when it is asked about, so the area is read
    # in part and every count of who they are is a lower bound: the account
    # that was read is synchronised, and nothing says the other one is.
    "entra-global-administrators-principal-refused": Case(
        ROLES_DOCUMENT,
        [assignment(1, synced=True), assignment(2, synced=None)],
        policy(allowInvitesFrom="adminsAndGuestInviters"),
        refuses=("user-0002",),
    ),
    "entra-authentication-methods-refused": Case(
        METHODS_DOCUMENT,
        TWO_ADMINISTRATORS,
        policy(),
        observed_at=METHODS_OBSERVED_AT,
        refuses=(METHODS,),
    ),
}


def documents() -> dict[str, dict]:
    """Every fixture this generator owns, by name, as the collector writes it."""
    out = {}
    for name, case in CASES.items():
        reader = GraphReader(
            token(),
            transport=routed(
                roles=case.roles,
                authorization=case.authorization,
                methods=case.methods,
                refuses=case.refuses,
            ),
            sleep=lambda _: None,
        )
        collected = tenant_governance.collect(reader, TENANT, case.observed_at)
        out[name] = next(
            d for d in collected.documents if d["resource"]["type"] == case.keeps
        )
    return out


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, document in sorted(documents().items()):
        (OUT / f"{name}.json").write_text(
            json.dumps(document, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        print(name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
