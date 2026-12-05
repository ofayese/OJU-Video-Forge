"""Portable tests for the SDDL trustee parser used by host telemetry hardening.

These pin the property the ACL fix depends on: well-known trustees must be
recognised from SDDL *aliases* (SY, BA, OW) as well as literal SIDs, and only the
two local, non-shared principals may be re-granted. They run on every platform
because the parser is pure string handling.
"""
from __future__ import annotations

from app.windows_acl import alias_to_sid, is_sid, parse_sddl_aces, resolve_grant_trustee

# The exact DACL string `icacls <dedicated-folder> /save` produced on ERE:
# inherited SYSTEM/Administrators/Owner-Rights, named by alias.
INHERITED_DACL = "D:(A;OICIID;FA;;;SY)(A;OICIID;FA;;;BA)(A;OICIID;FA;;;OW)"


def test_aliases_resolve_to_documented_sids():
    assert alias_to_sid("SY") == "S-1-5-18"
    assert alias_to_sid("BA") == "S-1-5-32-544"
    assert alias_to_sid("ow") == "S-1-3-4"  # case-insensitive
    assert alias_to_sid("XX") is None


def test_is_sid():
    assert is_sid("S-1-5-32-544")
    assert is_sid("S-1-5-21-1-2-3-1001")
    assert not is_sid("Administrators")
    assert not is_sid("BA")


def test_parse_recognises_aliases_not_only_literal_sids():
    entries = parse_sddl_aces(INHERITED_DACL)
    assert entries == [
        ("S-1-5-18", "FA"),
        ("S-1-5-32-544", "FA"),
        ("S-1-3-4", "FA"),
    ]


def test_parse_keeps_literal_sid_trustee():
    sddl = "D:(A;;FA;;;S-1-5-21-9-9-9-1001)"
    assert parse_sddl_aces(sddl) == [("S-1-5-21-9-9-9-1001", "FA")]


def test_parse_ignores_non_ace_and_malformed_clauses():
    # object-GUID form, inheritance-only, and a truncated clause must not crash or
    # be reported as a trustee.
    sddl = "D:(OA;;FA;;guid)(A;;FA)(A;OICI;FA;;;BA)"
    assert parse_sddl_aces(sddl) == [("S-1-5-32-544", "FA")]


def test_parse_without_dacl_prefix():
    assert parse_sddl_aces("(A;;FA;;;SY)") == [("S-1-5-18", "FA")]


def test_parse_empty_or_garbage_is_empty():
    assert parse_sddl_aces("") == []
    assert parse_sddl_aces("not a dacl") == []


def test_only_local_nonshared_sids_are_grantable():
    # Everyone / Users / Authenticated Users / Owner Rights must never be re-granted
    # (= None). A localised account named "Administrators"/"Administratoren" is NOT
    # reachable either: the decision is on the SID, not a rendered name.
    for sid in ("S-1-1-0", "S-1-5-32-545", "S-1-5-11", "S-1-3-4",
                "S-1-5-21-1-2-3-500", "Administrators"):
        assert resolve_grant_trustee(sid) is None, sid


def test_grantable_sids_resolve_to_a_usable_trustee():
    for sid in ("S-1-5-18", "S-1-5-32-544"):
        trustee = resolve_grant_trustee(sid)
        assert trustee, f"no trustee for {sid}"
        # Either a rendered DOMAIN\Name, a bare Name, or the icacls "*SID" form -
        # never an empty or obviously wrong value.
        assert trustee.lstrip("*") == sid or "\\" in trustee or trustee.isalpha()
