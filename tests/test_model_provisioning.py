# -*- coding: utf-8 -*-
"""Tests for the portable llama.cpp model provisioning engine.

All fixtures are small deterministic byte strings - no multi-gigabyte model files and
no network access. The production OJU model volume is never touched.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import model_provisioning as mp  # noqa: E402,I001

# ------------------------------------------------------------------------- fixtures

SHARD1 = b"qwen-shard-one-bytes" * 64
SHARD2 = b"qwen-shard-two-bytes" * 32


def _manifest(tmp_path: Path, *, shard1: bytes = SHARD1, shard2: bytes = SHARD2) -> Path:
    data = {
        "schema_version": 1,
        "volume_root": "/models",
        "models": {
            "test-model": {
                "display_name": "Test Model",
                "role": "training_text",
                "provider": "llama.cpp",
                "source": {
                    "kind": "huggingface",
                    "repository": "Example/Test-GGUF",
                    "revision": "0123456789abcdef0123456789abcdef01234567",
                    "license": "Apache-2.0",
                },
                "quantization": "Q4_K_M",
                "model_directory": "Test-GGUF",
                "entry_point": "test-00001-of-00002.gguf",
                "artifacts": [
                    {
                        "name": "test-00001-of-00002.gguf",
                        "size": len(shard1),
                        "sha256": mp.hashlib.sha256(shard1).hexdigest(),
                    },
                    {
                        "name": "test-00002-of-00002.gguf",
                        "size": len(shard2),
                        "sha256": mp.hashlib.sha256(shard2).hexdigest(),
                    },
                ],
                "split": {"count": 2, "total_tensors": 4},
                "requirements": {"serving_engine": "llama.cpp", "architecture": "qwen2"},
                "status": "staged",
            }
        },
    }
    path = tmp_path / "manifest.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    return path


def _source(tmp_path: Path, shard1: bytes = SHARD1, shard2: bytes = SHARD2) -> Path:
    directory = tmp_path / "source"
    directory.mkdir()
    (directory / "test-00001-of-00002.gguf").write_bytes(shard1)
    (directory / "test-00002-of-00002.gguf").write_bytes(shard2)
    return directory


def _run(tmp_path: Path, *argv: str) -> int:
    report_path = tmp_path / "report.json"
    return mp.main([*argv, "--report-path", str(report_path)])


# --------------------------------------------------------------- manifest validation


def test_manifest_validates(tmp_path):
    data = mp.load_manifest(_manifest(tmp_path))
    spec = mp.select_model(data, "test-model")
    assert spec.total_bytes == len(SHARD1) + len(SHARD2)
    assert spec.runtime_path() == "/models/Test-GGUF/test-00001-of-00002.gguf"


def test_manifest_rejects_moving_revision(tmp_path):
    path = _manifest(tmp_path)
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["models"]["test-model"]["source"]["revision"] = "main"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    with pytest.raises(mp.ProvisioningError, match="immutable commit SHA"):
        mp.load_manifest(path)


def test_manifest_rejects_bad_sha256(tmp_path):
    path = _manifest(tmp_path)
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["models"]["test-model"]["artifacts"][0]["sha256"] = "nothex"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    with pytest.raises(mp.ProvisioningError, match="64 lowercase hex"):
        mp.load_manifest(path)


def test_manifest_rejects_split_count_mismatch(tmp_path):
    path = _manifest(tmp_path)
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["models"]["test-model"]["split"]["count"] = 3
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    with pytest.raises(mp.ProvisioningError, match="split.count"):
        mp.load_manifest(path)


def test_manifest_rejects_unsafe_model_directory(tmp_path):
    path = _manifest(tmp_path)
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["models"]["test-model"]["model_directory"] = "../escape"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    with pytest.raises(mp.ProvisioningError, match="single safe path segment"):
        mp.load_manifest(path)


def test_manifest_rejects_entry_point_not_listed(tmp_path):
    path = _manifest(tmp_path)
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["models"]["test-model"]["entry_point"] = "missing.gguf"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    with pytest.raises(mp.ProvisioningError, match="entry_point"):
        mp.load_manifest(path)


def test_unknown_model_id_fails(tmp_path):
    data = mp.load_manifest(_manifest(tmp_path))
    with pytest.raises(mp.ProvisioningError, match="not in the manifest"):
        mp.select_model(data, "nope")


def test_manifest_rejects_unknown_schema_version(tmp_path):
    path = _manifest(tmp_path)
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["schema_version"] = 99
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    with pytest.raises(mp.ProvisioningError, match="schema_version"):
        mp.load_manifest(path)


# ----------------------------------------------------------------------- import mode


def test_import_copies_and_verifies(tmp_path):
    manifest, source = _manifest(tmp_path), _source(tmp_path)
    dest = tmp_path / "models" / "Test-GGUF"
    assert _run(tmp_path, "--manifest", str(manifest), "--destination", str(dest),
                "--mode", "import", "--source-directory", str(source)) == mp.EXIT_OK
    assert (dest / "test-00001-of-00002.gguf").read_bytes() == SHARD1
    assert (dest / "test-00002-of-00002.gguf").read_bytes() == SHARD2


def test_import_is_idempotent_and_skips_matching_files(tmp_path):
    manifest, source = _manifest(tmp_path), _source(tmp_path)
    dest = tmp_path / "models" / "Test-GGUF"
    args = ("--manifest", str(manifest), "--destination", str(dest),
            "--mode", "import", "--source-directory", str(source))
    assert _run(tmp_path, *args) == mp.EXIT_OK
    first_mtime = (dest / "test-00001-of-00002.gguf").stat().st_mtime_ns

    report = tmp_path / "second.json"
    assert mp.main([*args, "--report-path", str(report)]) == mp.EXIT_OK
    payload = json.loads(report.read_text(encoding="utf-8"))
    assert all(a["action"] == "skipped" for a in payload["artifacts"])
    # A skipped artifact must not be rewritten.
    assert (dest / "test-00001-of-00002.gguf").stat().st_mtime_ns == first_mtime


def test_import_preserves_existing_valid_volume_contents(tmp_path):
    """An unrelated pre-existing model directory must survive provisioning."""
    manifest, source = _manifest(tmp_path), _source(tmp_path)
    dest = tmp_path / "models" / "Test-GGUF"
    other = tmp_path / "models" / "Other-Model"
    other.mkdir(parents=True)
    (other / "keep.gguf").write_bytes(b"unrelated")

    assert _run(tmp_path, "--manifest", str(manifest), "--destination", str(dest),
                "--mode", "import", "--source-directory", str(source)) == mp.EXIT_OK
    assert (other / "keep.gguf").read_bytes() == b"unrelated"


def test_import_missing_source_artifact_fails(tmp_path):
    manifest = _manifest(tmp_path)
    source = _source(tmp_path)
    (source / "test-00002-of-00002.gguf").unlink()
    dest = tmp_path / "models" / "Test-GGUF"
    assert _run(tmp_path, "--manifest", str(manifest), "--destination", str(dest),
                "--mode", "import", "--source-directory", str(source)) == mp.EXIT_MISSING_SOURCE
    # Nothing may be promoted when the source set is incomplete.
    assert not (dest / "test-00001-of-00002.gguf").exists()


def test_import_rejects_corrupted_source(tmp_path):
    manifest = _manifest(tmp_path)
    source = _source(tmp_path)
    (source / "test-00001-of-00002.gguf").write_bytes(b"X" * len(SHARD1))
    dest = tmp_path / "models" / "Test-GGUF"
    assert _run(tmp_path, "--manifest", str(manifest), "--destination", str(dest),
                "--mode", "import", "--source-directory", str(source)) == mp.EXIT_INTEGRITY
    assert not dest.exists() or not (dest / "test-00001-of-00002.gguf").exists()


def test_import_refuses_to_overwrite_mismatched_destination(tmp_path):
    manifest, source = _manifest(tmp_path), _source(tmp_path)
    dest = tmp_path / "models" / "Test-GGUF"
    dest.mkdir(parents=True)
    corrupt = dest / "test-00001-of-00002.gguf"
    corrupt.write_bytes(b"corrupt")

    assert _run(tmp_path, "--manifest", str(manifest), "--destination", str(dest),
                "--mode", "import", "--source-directory", str(source)) == mp.EXIT_INTEGRITY
    # Evidence must be preserved, not silently replaced.
    assert corrupt.read_bytes() == b"corrupt"


def test_force_repair_quarantines_then_replaces(tmp_path):
    manifest, source = _manifest(tmp_path), _source(tmp_path)
    dest = tmp_path / "models" / "Test-GGUF"
    dest.mkdir(parents=True)
    (dest / "test-00001-of-00002.gguf").write_bytes(b"corrupt")

    assert _run(tmp_path, "--manifest", str(manifest), "--destination", str(dest),
                "--mode", "import", "--source-directory", str(source),
                "--force-repair") == mp.EXIT_OK
    assert (dest / "test-00001-of-00002.gguf").read_bytes() == SHARD1
    quarantined = list(dest.glob("test-00001-of-00002.gguf.rejected-*"))
    assert len(quarantined) == 1
    assert quarantined[0].read_bytes() == b"corrupt"


def test_import_dry_run_changes_nothing(tmp_path):
    manifest, source = _manifest(tmp_path), _source(tmp_path)
    dest = tmp_path / "models" / "Test-GGUF"
    assert _run(tmp_path, "--manifest", str(manifest), "--destination", str(dest),
                "--mode", "import", "--source-directory", str(source), "--dry-run") == mp.EXIT_OK
    assert not dest.exists() or not any(dest.iterdir())


def test_import_without_source_directory_is_a_usage_error(tmp_path):
    manifest = _manifest(tmp_path)
    dest = tmp_path / "models" / "Test-GGUF"
    assert _run(tmp_path, "--manifest", str(manifest), "--destination", str(dest),
                "--mode", "import") == mp.EXIT_USAGE


# ---------------------------------------------------------- partial / interrupted copy


def test_partial_download_is_never_treated_as_complete(tmp_path):
    """A truncated file at the canonical name must fail verification."""
    manifest, source = _manifest(tmp_path), _source(tmp_path)
    dest = tmp_path / "models" / "Test-GGUF"
    assert _run(tmp_path, "--manifest", str(manifest), "--destination", str(dest),
                "--mode", "import", "--source-directory", str(source)) == mp.EXIT_OK

    shard = dest / "test-00001-of-00002.gguf"
    shard.write_bytes(shard.read_bytes()[: len(SHARD1) // 2])
    assert _run(tmp_path, "--manifest", str(manifest), "--destination", str(dest),
                "--mode", "verify") == mp.EXIT_INTEGRITY


def test_interrupted_copy_leaves_no_promoted_artifact(tmp_path, monkeypatch):
    """If the copy fails mid-stream, the destination must stay absent."""
    manifest, source = _manifest(tmp_path), _source(tmp_path)
    dest = tmp_path / "models" / "Test-GGUF"
    spec = mp.select_model(mp.load_manifest(manifest), "test-model")

    real_open = Path.open

    class Boom:
        """Context manager that fails after the first chunk is written."""

        def __init__(self, handle):
            self._handle = handle

        def __enter__(self):
            return self

        def __exit__(self, *exc_info):
            self._handle.close()
            return False

        def write(self, data):
            self._handle.write(data[:5])
            raise OSError("simulated interruption")

        def __getattr__(self, name):
            return getattr(self._handle, name)

    def flaky_open(self, mode="r", *a, **k):
        handle = real_open(self, mode, *a, **k)
        if "w" in mode:
            return Boom(handle)
        return handle

    monkeypatch.setattr(Path, "open", flaky_open)
    with pytest.raises(OSError):
        mp.import_artifact(source / spec.artifacts[0].name, dest, spec.artifacts[0],
                           dry_run=False, allow_force=False)
    monkeypatch.undo()

    assert not (dest / spec.artifacts[0].name).exists()
    assert not (dest / f".{spec.artifacts[0].name}{mp.STAGING_SUFFIX}").exists()


def test_stale_staging_file_is_not_promoted(tmp_path):
    manifest, source = _manifest(tmp_path), _source(tmp_path)
    dest = tmp_path / "models" / "Test-GGUF"
    dest.mkdir(parents=True)
    stale = dest / f".test-00001-of-00002.gguf{mp.STAGING_SUFFIX}"
    stale.write_bytes(b"half-written")

    assert _run(tmp_path, "--manifest", str(manifest), "--destination", str(dest),
                "--mode", "import", "--source-directory", str(source)) == mp.EXIT_OK
    assert (dest / "test-00001-of-00002.gguf").read_bytes() == SHARD1
    assert not stale.exists()


# ------------------------------------------------------------------------ verify mode


def test_verify_detects_corrupt_shard(tmp_path):
    manifest, source = _manifest(tmp_path), _source(tmp_path)
    dest = tmp_path / "models" / "Test-GGUF"
    _run(tmp_path, "--manifest", str(manifest), "--destination", str(dest),
         "--mode", "import", "--source-directory", str(source))

    target = dest / "test-00002-of-00002.gguf"
    data = bytearray(target.read_bytes())
    data[0] ^= 0xFF  # same size, different bytes
    target.write_bytes(bytes(data))

    assert _run(tmp_path, "--manifest", str(manifest), "--destination", str(dest),
                "--mode", "verify") == mp.EXIT_INTEGRITY


def test_verify_is_read_only(tmp_path):
    manifest, source = _manifest(tmp_path), _source(tmp_path)
    dest = tmp_path / "models" / "Test-GGUF"
    _run(tmp_path, "--manifest", str(manifest), "--destination", str(dest),
         "--mode", "import", "--source-directory", str(source))
    before = {p.name: p.stat().st_mtime_ns for p in dest.iterdir()}

    assert _run(tmp_path, "--manifest", str(manifest), "--destination", str(dest),
                "--mode", "verify") == mp.EXIT_OK
    after = {p.name: p.stat().st_mtime_ns for p in dest.iterdir()}
    assert before == after


def test_verify_missing_destination_fails(tmp_path):
    manifest = _manifest(tmp_path)
    assert _run(tmp_path, "--manifest", str(manifest),
                "--destination", str(tmp_path / "absent"), "--mode", "verify") == mp.EXIT_MISSING_SOURCE


def test_verify_only_flag_overrides_mode(tmp_path):
    manifest, source = _manifest(tmp_path), _source(tmp_path)
    dest = tmp_path / "models" / "Test-GGUF"
    _run(tmp_path, "--manifest", str(manifest), "--destination", str(dest),
         "--mode", "import", "--source-directory", str(source))
    assert _run(tmp_path, "--manifest", str(manifest), "--destination", str(dest),
                "--mode", "inspect", "--verify-only") == mp.EXIT_OK


# ------------------------------------------------------------------------ repair mode


def test_repair_restores_only_damaged_artifact(tmp_path):
    manifest, source = _manifest(tmp_path), _source(tmp_path)
    dest = tmp_path / "models" / "Test-GGUF"
    _run(tmp_path, "--manifest", str(manifest), "--destination", str(dest),
         "--mode", "import", "--source-directory", str(source))
    (dest / "test-00002-of-00002.gguf").write_bytes(b"broken")
    untouched_mtime = (dest / "test-00001-of-00002.gguf").stat().st_mtime_ns

    assert _run(tmp_path, "--manifest", str(manifest), "--destination", str(dest),
                "--mode", "repair", "--source-directory", str(source)) == mp.EXIT_OK
    assert (dest / "test-00002-of-00002.gguf").read_bytes() == SHARD2
    assert (dest / "test-00001-of-00002.gguf").stat().st_mtime_ns == untouched_mtime


def test_repair_without_authorized_download_fails(tmp_path):
    manifest, source = _manifest(tmp_path), _source(tmp_path)
    dest = tmp_path / "models" / "Test-GGUF"
    _run(tmp_path, "--manifest", str(manifest), "--destination", str(dest),
         "--mode", "import", "--source-directory", str(source))
    (dest / "test-00001-of-00002.gguf").write_bytes(b"broken")

    assert _run(tmp_path, "--manifest", str(manifest), "--destination", str(dest),
                "--mode", "repair") == mp.EXIT_UNAUTHORIZED_DOWNLOAD
    assert (dest / "test-00001-of-00002.gguf").read_bytes() == b"broken"


def test_repair_with_nothing_broken_is_a_noop(tmp_path):
    manifest, source = _manifest(tmp_path), _source(tmp_path)
    dest = tmp_path / "models" / "Test-GGUF"
    _run(tmp_path, "--manifest", str(manifest), "--destination", str(dest),
         "--mode", "import", "--source-directory", str(source))
    assert _run(tmp_path, "--manifest", str(manifest), "--destination", str(dest),
                "--mode", "repair") == mp.EXIT_OK


# ------------------------------------------------------------------------ export mode


def test_export_produces_verified_bundle_and_checksums(tmp_path):
    manifest, source = _manifest(tmp_path), _source(tmp_path)
    dest = tmp_path / "models" / "Test-GGUF"
    _run(tmp_path, "--manifest", str(manifest), "--destination", str(dest),
         "--mode", "import", "--source-directory", str(source))

    bundle = tmp_path / "bundle"
    assert _run(tmp_path, "--manifest", str(manifest), "--destination", str(dest),
                "--mode", "export", "--bundle-directory", str(bundle)) == mp.EXIT_OK

    exported = bundle / "Test-GGUF"
    assert (exported / "test-00001-of-00002.gguf").read_bytes() == SHARD1
    sums = (bundle / "SHA256SUMS").read_text(encoding="utf-8")
    assert mp.hashlib.sha256(SHARD1).hexdigest() in sums
    meta = json.loads((bundle / "MANIFEST.json").read_text(encoding="utf-8"))
    assert meta["revision"] == "0123456789abcdef0123456789abcdef01234567"


def test_exported_bundle_reimports_offline_into_fresh_volume(tmp_path):
    """Offline migration: export -> fresh destination -> import -> verify."""
    manifest, source = _manifest(tmp_path), _source(tmp_path)
    origin = tmp_path / "origin" / "Test-GGUF"
    _run(tmp_path, "--manifest", str(manifest), "--destination", str(origin),
         "--mode", "import", "--source-directory", str(source))

    bundle = tmp_path / "bundle"
    _run(tmp_path, "--manifest", str(manifest), "--destination", str(origin),
         "--mode", "export", "--bundle-directory", str(bundle))

    fresh = tmp_path / "fresh" / "Test-GGUF"
    assert _run(tmp_path, "--manifest", str(manifest), "--destination", str(fresh),
                "--mode", "import", "--source-directory", str(bundle / "Test-GGUF")) == mp.EXIT_OK
    assert _run(tmp_path, "--manifest", str(manifest), "--destination", str(fresh),
                "--mode", "verify") == mp.EXIT_OK


def test_export_refuses_incomplete_destination(tmp_path):
    manifest, source = _manifest(tmp_path), _source(tmp_path)
    dest = tmp_path / "models" / "Test-GGUF"
    _run(tmp_path, "--manifest", str(manifest), "--destination", str(dest),
         "--mode", "import", "--source-directory", str(source))
    (dest / "test-00002-of-00002.gguf").write_bytes(b"broken")
    assert _run(tmp_path, "--manifest", str(manifest), "--destination", str(dest),
                "--mode", "export", "--bundle-directory", str(tmp_path / "b")) == mp.EXIT_INTEGRITY


# --------------------------------------------------------------------- inspect / lock


def test_validate_mode_needs_no_destination(tmp_path):
    """Manifest validity must be checkable before any destination exists."""
    manifest = _manifest(tmp_path)
    report_path = tmp_path / "v.json"
    assert mp.main(["--manifest", str(manifest), "--mode", "validate",
                    "--report-path", str(report_path)]) == mp.EXIT_OK
    payload = json.loads(report_path.read_text(encoding="utf-8"))
    assert payload["status"] == "valid"
    assert payload["facts"]["model_directory"] == "Test-GGUF"


def test_inspect_requires_destination(tmp_path):
    manifest = _manifest(tmp_path)
    assert mp.main(["--manifest", str(manifest), "--mode", "inspect"]) == mp.EXIT_USAGE


def test_inspect_reports_absent_without_creating(tmp_path):
    manifest = _manifest(tmp_path)
    dest = tmp_path / "models" / "Test-GGUF"
    assert _run(tmp_path, "--manifest", str(manifest), "--destination", str(dest),
                "--mode", "inspect") == mp.EXIT_OK
    assert not dest.exists()


def test_concurrent_lock_is_rejected(tmp_path):
    lock_dir = tmp_path / ".lock"
    with mp.ModelLock(lock_dir):
        with pytest.raises(mp.ProvisioningError, match="concurrently"):
            with mp.ModelLock(lock_dir):
                pass
    # After release the lock is reusable.
    with mp.ModelLock(lock_dir):
        pass


def test_lock_is_released_after_failure(tmp_path):
    lock_dir = tmp_path / ".lock"
    with pytest.raises(RuntimeError):
        with mp.ModelLock(lock_dir):
            raise RuntimeError("boom")
    assert not lock_dir.exists()


# --------------------------------------------------------------------- cross-platform


def test_paths_work_with_nested_posix_style_directories(tmp_path):
    """No drive-letter or Windows-specific assumption in the engine."""
    manifest, source = _manifest(tmp_path), _source(tmp_path)
    dest = tmp_path / "a" / "b" / "c" / "Test-GGUF"
    assert _run(tmp_path, "--manifest", str(manifest), "--destination", str(dest),
                "--mode", "import", "--source-directory", str(source)) == mp.EXIT_OK
    assert (dest / "test-00002-of-00002.gguf").read_bytes() == SHARD2


def test_insufficient_space_is_detected(tmp_path, monkeypatch):
    manifest, source = _manifest(tmp_path), _source(tmp_path)
    dest = tmp_path / "models" / "Test-GGUF"
    monkeypatch.setattr(mp, "free_bytes", lambda _p: 1)
    assert _run(tmp_path, "--manifest", str(manifest), "--destination", str(dest),
                "--mode", "import", "--source-directory", str(source)) == mp.EXIT_INSUFFICIENT_SPACE
    assert not (dest / "test-00001-of-00002.gguf").exists()


# ------------------------------------------------------------------ gguf split parsing


def _write_gguf(path: Path, *, split_no: int, split_count: int, tensors: int,
                tensors_declared: int, arch: str | None) -> None:
    import struct

    kvs: list[tuple[str, int, bytes]] = []
    if arch is not None:
        key = b"general.architecture"
        kvs.append(("architecture", 8, struct.pack("<Q", len(key)) + key
                    + struct.pack("<I", 8)
                    + struct.pack("<Q", len(arch)) + arch.encode()))
    for name, value in (("split.no", split_no), ("split.count", split_count),
                        ("split.tensors.count", tensors_declared)):
        key = name.encode()
        body = struct.pack("<Q", len(key)) + key + struct.pack("<I", 2) + struct.pack("<H", value)
        kvs.append((name, 2, body))

    blob = b"GGUF" + struct.pack("<I", 3) + struct.pack("<Q", tensors) + struct.pack("<Q", len(kvs))
    for _name, _t, body in kvs:
        blob += body
    path.write_bytes(blob)


def test_gguf_split_metadata_parsed(tmp_path):
    path = tmp_path / "s0.gguf"
    _write_gguf(path, split_no=0, split_count=2, tensors=280, tensors_declared=339, arch="qwen2")
    summary = mp.gguf_summary(path)
    assert summary["architecture"] == "qwen2"
    assert summary["split_no"] == 0
    assert summary["split_count"] == 2
    assert summary["tensor_count"] == 280


def test_gguf_non_gguf_file_rejected(tmp_path):
    path = tmp_path / "bad.gguf"
    path.write_bytes(b"NOPE" + b"\x00" * 32)
    with pytest.raises(mp.ProvisioningError, match="not a GGUF"):
        mp.gguf_summary(path)


def test_split_verification_rejects_mixed_shards(tmp_path):
    spec = mp.ModelSpec(
        model_id="test-model", display_name="t", repository="r",
        revision="0" * 40, license="Apache-2.0", quantization="Q4_K_M",
        model_directory="Test-GGUF", entry_point="s0.gguf",
        artifacts=(mp.Artifact("s0.gguf", 1, "0" * 64), mp.Artifact("s1.gguf", 1, "0" * 64)),
        status="staged", volume_root="/models", split_count=2, total_tensors=339,
        architecture="qwen2",
    )
    s0, s1 = tmp_path / "s0.gguf", tmp_path / "s1.gguf"
    _write_gguf(s0, split_no=0, split_count=2, tensors=280, tensors_declared=339, arch="qwen2")
    # Wrong split number and wrong architecture: a shard from a different model.
    _write_gguf(s1, split_no=0, split_count=2, tensors=280, tensors_declared=339, arch="llama")

    result = mp.verify_split([s0, s1], spec)
    assert not result["ok"]
    assert any("split.no" in p for p in result["problems"])


def test_split_verification_accepts_consistent_pair(tmp_path):
    spec = mp.ModelSpec(
        model_id="m", display_name="t", repository="r", revision="0" * 40,
        license="Apache-2.0", quantization="Q4_K_M", model_directory="d",
        entry_point="s0.gguf",
        artifacts=(mp.Artifact("s0.gguf", 1, "0" * 64), mp.Artifact("s1.gguf", 1, "0" * 64)),
        status="staged", volume_root="/models", split_count=2, total_tensors=339,
        architecture="qwen2",
    )
    s0, s1 = tmp_path / "s0.gguf", tmp_path / "s1.gguf"
    _write_gguf(s0, split_no=0, split_count=2, tensors=280, tensors_declared=339, arch="qwen2")
    _write_gguf(s1, split_no=1, split_count=2, tensors=59, tensors_declared=339, arch=None)
    assert mp.verify_split([s0, s1], spec)["ok"]


# ----------------------------------------------------------------------- reporting


def test_report_is_written_with_operation_identity(tmp_path):
    manifest = _manifest(tmp_path)
    dest = tmp_path / "models" / "Test-GGUF"
    report_path = tmp_path / "r.json"
    mp.main  # ensure module binding
    run_report = mp.Report(mode="inspect", model_id="test-model")
    run_report.log("info", "hello")
    run_report.note("k", "v")
    run_report.finish("verified")
    run_report.write(report_path)
    payload = json.loads(report_path.read_text(encoding="utf-8"))
    assert payload["status"] == "verified"
    assert len(payload["operation_id"]) == 32
    assert payload["facts"]["k"] == "v"
    assert payload["events"][0]["message"] == "hello"
    assert dest.exists() is False
    assert manifest.exists()


def test_failed_run_never_reports_success(tmp_path):
    manifest = _manifest(tmp_path)
    report_path = tmp_path / "fail.json"
    code = mp.main(["--manifest", str(manifest), "--destination",
                    str(tmp_path / "absent"), "--mode", "verify",
                    "--report-path", str(report_path)])
    assert code == mp.EXIT_MISSING_SOURCE
    payload = json.loads(report_path.read_text(encoding="utf-8"))
    assert payload["status"] != "verified"
    assert payload["finished_at"]
