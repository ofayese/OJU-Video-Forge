"""Portable deployment-staging paths.

Deployment staging lives OUTSIDE the repository (``C:\\ProgramData\\...``) and must not
be re-introduced as a hard-coded repository-relative path. These tests are static:
they read the portable driver and the canonical file list and assert the properties
that make the staging tree relocatable. No Docker, no network, no filesystem writes.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DRIVER = REPO_ROOT / ".tmp_deploy" / "scripts" / "oju-app-deploy.ps1"
CANONICAL_DOC = REPO_ROOT / "docs" / "operations" / "DEPLOYMENT-STAGING.md"
GITIGNORE = REPO_ROOT / ".gitignore"

STAGED_DIR = REPO_ROOT / ".tmp_deploy"
FILES_LIST = STAGED_DIR / "compose" / "compose.canonical-20261123.files"


def test_gitignore_excludes_ad_hoc_staging():
    """.tmp_deploy is scratch and must never be committable."""
    entries = {line.strip() for line in GITIGNORE.read_text(encoding="utf-8").splitlines()}
    assert ".tmp_deploy/" in entries


def test_qualification_venv_stays_ignored():
    entries = {line.strip() for line in GITIGNORE.read_text(encoding="utf-8").splitlines()}
    assert ".venv-qual/" in entries


def test_canonical_staging_document_exists():
    assert CANONICAL_DOC.is_file()
    text = CANONICAL_DOC.read_text(encoding="utf-8")
    # The canonical root must be outside the checkout, and the protected ACL noted.
    assert "ProgramData" in text
    assert "quarantine" in text
    assert "icacls" in text


def test_portable_driver_has_no_hard_coded_staging_path():
    """The driver must resolve paths from parameters/env, not baked-in directories."""
    if not DRIVER.is_file():
        import pytest

        pytest.skip("portable driver only exists in the staging tree after migration")
    source = DRIVER.read_text(encoding="utf-8")
    # Absolute ProgramData / checkout paths would break relocation.
    assert "C:\\ProgramData" not in source
    assert "C:\\Users" not in source
    # Paths come from these configurable roots.
    assert "OJU_DEPLOYMENT_ROOT" in source
    assert "OJU_REPO_ROOT" in source


def test_compose_file_list_is_data_not_code():
    """The composition is read from a file so the driver stays location-independent."""
    if not FILES_LIST.is_file():
        import pytest

        pytest.skip("canonical file list lives in the staging tree")
    entries = [
        line.strip()
        for line in FILES_LIST.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    assert "compose.yaml" in entries
    # compose.gpu.yaml renders the worker as `rq worker video gpu`, which would change
    # queue membership; it must not be part of the canonical application composition.
    assert "compose.gpu.yaml" not in entries


def test_deployment_staging_referenced_from_operations_docs():
    index = REPO_ROOT / "docs" / "operations" / "LLAMA-CPP-APPLICATION-DEPLOYMENT.md"
    text = index.read_text(encoding="utf-8")
    # The rollback section must point at the staging document and the corrected digests.
    assert "DEPLOYMENT-STAGING.md" in text
    assert re.search(r"sha256:dcc6ddb625c59459de25ce1cfda1666b3278f6baa53fe3260cdfe604b87439fc", text)
