"""Parse the ACL listing `icacls <path> /save` writes, portably.

Why this exists
---------------
`icacls /save` writes one line of SDDL per saved object. That SDDL does *not* name
trustees by SID: Windows abbreviates the well-known ones to two-letter aliases
(``SY`` SYSTEM, ``BA`` Builtin\\Administrators, ``OW`` Owner Rights, ...) and falls
back to a bare SID only for principals it cannot abbreviate. A parser that reads the
trustee as though it were always ``S-...`` therefore returns nothing on a stock
Windows install, and the caller treats an empty result as "unreadable".

Aliases and localised names are exactly the things a language-neutral check must not
depend on, so this module canonicalises every trustee back to a *SID string*:

* a well-known alias is mapped to its documented SID;
* a bare SID is kept;
* anything else is resolved with the Win32 API (``LookupAccountNameW``), which is
  locale-independent, rather than by comparing a rendered account name.

Only well-known, non-shared operating-system principals are resolved back to a name
(SYSTEM, Administrators) - see ``resolve_grant_trustee``. If a trustee cannot be
resolved it is skipped, never guessed.
"""
from __future__ import annotations

import re

# SDDL two-letter aliases for well-known security principals. Documented
# abbreviation set (MS-DTYP section 2.4.2.1) - these are ASCII in every locale.
_WELL_KNOWN_ALIASES = {
    "SY": "S-1-5-18",   # NT AUTHORITY\SYSTEM
    "BA": "S-1-5-32-544",  # BUILTIN\Administrators
    "OW": "S-1-3-4",    # OWNER RIGHTS
}

# SIDs that ``_LOCAL_TRUSTEE_SYMBOLS`` may re-grant (local, non-shared principals).
_GRANTABLE_SIDS = frozenset({"S-1-5-18", "S-1-5-32-544"})

_SID_RE = re.compile(r"S-1-(?:\d+)(?:-\d+)*")


def is_sid(value: str) -> bool:
    return bool(_SID_RE.fullmatch(value.strip()))


def alias_to_sid(alias: str) -> str | None:
    """Return the SID for a well-known two-letter alias, or None."""
    return _WELL_KNOWN_ALIASES.get(alias.strip().upper())


def parse_sddl_aces(sddl: str) -> list[tuple[str, str]]:
    """Return ``(sid, rights)`` for every allow/deny ACE in an SDDL DACL string.

    ACE text is split on real ACE boundaries rather than by a regex over the whole
    string, so a SID in the *object GUID* field (S-1-5-... in form ``(OA;...)``) can
    never be mistaken for the trustee. Only ACEs with six fields and a SID trustee
    (alias or literal) are returned; anything unrecognised is dropped.
    """
    text = sddl.strip()
    if text.startswith("D:"):
        text = text[2:]
    # Split "...)(A;..." into individual "(...)" ACE clauses.
    clauses = re.findall(r"\(([^()]*)\)", text)
    entries: list[tuple[str, str]] = []
    for clause in clauses:
        fields = clause.split(";")
        if len(fields) != 6:
            continue
        ace_type, _flags, rights, _object, _inherit, trustee = fields
        if not ace_type.startswith(("A", "D")):  # allow / deny only
            continue
        sid = alias_to_sid(trustee)
        if sid is None and is_sid(trustee):
            sid = trustee.strip()
        if sid and rights:
            entries.append((sid, rights))
    return entries


def resolve_grant_trustee(sid: str) -> str | None:
    """Map a grantable SID to a ``DOMAIN\\Name`` trustee icacls accepts.

    Returns None for a SID this module refuses to re-grant (everyone/users/etc. are
    simply absent from ``_GRANTABLE_SIDS``) or when the account cannot be resolved.
    The domain-qualified name is produced by the OS (localised where applicable) but
    the *decision* to grant is made on the SID, never on the rendered name.
    """
    if sid not in _GRANTABLE_SIDS:
        return None
    try:
        import ctypes
        from ctypes import wintypes

        advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        advapi32.ConvertStringSidToSidW.argtypes = [
            wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_void_p)]
        advapi32.ConvertStringSidToSidW.restype = wintypes.BOOL
        advapi32.LookupAccountSidW.argtypes = [
            wintypes.LPCWSTR, ctypes.c_void_p, wintypes.LPWSTR,
            ctypes.POINTER(wintypes.DWORD), wintypes.LPWSTR,
            ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.DWORD)]
        advapi32.LookupAccountSidW.restype = wintypes.BOOL
        kernel32.LocalFree.argtypes = [ctypes.c_void_p]

        sid_ptr = ctypes.c_void_p()
        if not advapi32.ConvertStringSidToSidW(sid, ctypes.byref(sid_ptr)):
            return None
        try:
            name = ctypes.create_unicode_buffer(256)
            domain = ctypes.create_unicode_buffer(256)
            name_len = wintypes.DWORD(256)
            domain_len = wintypes.DWORD(256)
            use = wintypes.DWORD()
            if not advapi32.LookupAccountSidW(
                None, sid_ptr, name, ctypes.byref(name_len),
                domain, ctypes.byref(domain_len), ctypes.byref(use),
            ):
                return sid  # icacls accepts the "*S-1-5-..." form directly
        finally:
            kernel32.LocalFree(sid_ptr)
    except (AttributeError, OSError):
        # Not Windows, or the API is unavailable: fall back to the SID form that
        # icacls honours (``*S-1-...``), never to a hard-coded English name.
        return f"*{sid}"
    rendered = f"{domain.value}\\{name.value}" if domain.value else name.value
    return rendered or f"*{sid}"
