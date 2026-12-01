"""Shared pytest configuration for the OJU Video Forge test suite.

Portability note (Windows): helper processes started by pytest plugins and by
the tooling under test emit UTF-8. CPython decodes ``subprocess`` text output
using ``locale.getpreferredencoding(False)``, which on a Windows host is the
ANSI code page (cp1252). Bytes that are undefined there (for example the
spinner glyphs in a progress bar) raise ``UnicodeDecodeError`` inside the
subprocess reader thread, which surfaces later as
``PytestUnhandledThreadExceptionWarning`` and makes an otherwise green run exit
non-zero.

Every ``text=True`` call site in ``app``, ``scripts`` and ``tests`` now passes
``encoding="utf-8"`` explicitly with ``errors="replace"`` so that a genuinely
mis-encoded byte degrades to a visible replacement character instead of losing
data or crashing. The environment keys below keep third-party helpers that we
do not control on the same encoding.
"""

from __future__ import annotations

import os

# Set before any plugin or fixture imports a subprocess helper.
os.environ.setdefault("PYTHONIOENCODING", "utf-8")
os.environ.setdefault("PYTHONUTF8", "1")


def pytest_collection_modifyitems(session, config, items):
    """Refuse to run write-capable DB suites against a non-disposable database.

    Regression guard for INC-2026-11-26: a diagnostic probe called a
    write-capable workflow entry point against the live database. Tests that
    touch PostgreSQL must use an isolated ``*_test`` database (see AGENTS.md S7);
    the DB-backed suites skip by design unless ``APP_ENV=test`` is set.

    This hook fails fast if a database-backed test is collected while the
    configured database is not clearly disposable, so a misconfigured harness
    cannot silently write into a real project.
    """
    db_backed = [item for item in items if "db" in getattr(item, "fixturenames", ())
                 and "session" in getattr(item, "fixturenames", ())]
    if not db_backed:
        return

    import pytest

    url = os.environ.get("DATABASE_URL", "")
    if os.environ.get("APP_ENV") != "test" or not url:
        return  # these suites skip by design; nothing to protect

    lowered = url.lower()
    disposable = "_test" in lowered or "test" in lowered.rsplit("/", 1)[-1]
    if not disposable:
        raise pytest.UsageError(
            "Refusing to run database-backed tests: DATABASE_URL does not name a "
            "disposable *_test database. See INC-2026-11-26 in docs/incidents/."
        )
