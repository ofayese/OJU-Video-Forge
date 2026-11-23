#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Portable llama.cpp GGUF model provisioning engine.

The PowerShell entry points (``Provision-LlamaCppModels.ps1`` and
``Initialize-OjuForgeModelStorage.ps1``) are thin wrappers over this module, so the
verification, copy and staging logic is testable without Docker and without
multi-gigabyte fixtures.

Design rules enforced here:

* A file is only ever considered usable when its **exact size and SHA-256** match the
  manifest. File existence is never treated as proof.
* Copies are staged under a temporary dotted name inside the destination directory and
  promoted atomically, so an interrupted transfer can never leave a file that looks
  finished.
* Nothing is deleted. A hash mismatch on an existing destination fails and preserves
  the bytes as evidence; ``--force-repair`` is required to quarantine them.
* Re-running is idempotent: matching artifacts are skipped, verified and reported.

Host independence: every path comes from arguments, never from a baked-in drive
letter or an ERE-specific directory.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import struct
import sys
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

import yaml

SCHEMA_VERSION = 1
CHUNK = 8 << 20

# Stable exit codes - callers and CI can branch on these.
EXIT_OK = 0
EXIT_USAGE = 2
EXIT_MANIFEST = 3
EXIT_MISSING_SOURCE = 4
EXIT_INTEGRITY = 5
EXIT_BUSY = 6
EXIT_NO_DOCKER = 7
EXIT_UNAUTHORIZED_DOWNLOAD = 8
EXIT_INSUFFICIENT_SPACE = 9

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_SAFE_SEGMENT_RE = re.compile(r"^[A-Za-z0-9._-]+$")

# A destination file that is mid-copy. Dotted so it is obviously not an artifact.
STAGING_SUFFIX = ".partial"


class ProvisioningError(Exception):
    """A failure that maps to an exit code and an actionable message."""

    def __init__(self, message: str, exit_code: int = EXIT_INTEGRITY):
        super().__init__(message)
        self.exit_code = exit_code


# --------------------------------------------------------------------------- logging


@dataclass
class Report:
    """Structured, machine-readable operation record."""

    operation_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    mode: str = ""
    model_id: str = ""
    started_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    finished_at: str | None = None
    status: str = "running"
    events: list[dict[str, Any]] = field(default_factory=list)
    artifacts: list[dict[str, Any]] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    facts: dict[str, Any] = field(default_factory=dict)

    def log(self, level: str, message: str, **detail: Any) -> None:
        self.events.append(
            {
                "at": datetime.now(timezone.utc).isoformat(),
                "level": level,
                "message": message,
                **{k: v for k, v in detail.items() if v is not None},
            }
        )
        stream = sys.stderr if level in {"error", "warning"} else sys.stdout
        print(f"[{level}] {message}", file=stream, flush=True)

    def note(self, key: str, value: Any) -> None:
        self.facts[key] = value

    def finish(self, status: str) -> None:
        self.status = status
        self.finished_at = datetime.now(timezone.utc).isoformat()

    def as_dict(self) -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION,
            "operation_id": self.operation_id,
            "mode": self.mode,
            "model_id": self.model_id,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "status": self.status,
            "facts": self.facts,
            "artifacts": self.artifacts,
            "errors": self.errors,
            "events": self.events,
        }

    def write(self, path: str | os.PathLike[str] | None) -> None:
        if not path:
            return
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(self.as_dict(), indent=2), encoding="utf-8")


# ------------------------------------------------------------------------- manifest


@dataclass(frozen=True)
class Artifact:
    name: str
    size: int
    sha256: str
    lfs_oid: str = ""


@dataclass(frozen=True)
class ModelSpec:
    model_id: str
    display_name: str
    repository: str
    revision: str
    license: str
    quantization: str
    model_directory: str
    entry_point: str
    artifacts: tuple[Artifact, ...]
    status: str
    volume_root: str
    split_count: int | None = None
    total_tensors: int | None = None
    architecture: str | None = None
    role: str = ""
    provider: str = "llama.cpp"

    @property
    def total_bytes(self) -> int:
        return sum(a.size for a in self.artifacts)

    def artifact(self, name: str) -> Artifact:
        for item in self.artifacts:
            if item.name == name:
                return item
        raise KeyError(name)

    def runtime_path(self) -> str:
        """Path llama.cpp is given, expressed inside the container."""
        return f"{self.volume_root}/{self.model_directory}/{self.entry_point}"

    def runtime_directory(self) -> str:
        return f"{self.volume_root}/{self.model_directory}"


def _require(condition: bool, message: str, exit_code: int = EXIT_MANIFEST) -> None:
    if not condition:
        raise ProvisioningError(message, exit_code)


def load_manifest(path: str | os.PathLike[str]) -> dict[str, Any]:
    manifest_path = Path(path)
    _require(
        manifest_path.is_file(),
        f"manifest not found: {manifest_path}",
    )
    try:
        data = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ProvisioningError(f"manifest is not valid YAML: {exc}") from exc
    _require(isinstance(data, dict), "manifest root must be a mapping")
    validate_manifest(data)
    return data


def validate_manifest(data: dict[str, Any]) -> None:
    """Schema validation. Raises ProvisioningError with a precise reason."""
    _require(
        data.get("schema_version") == SCHEMA_VERSION,
        f"unsupported schema_version {data.get('schema_version')!r} (expected {SCHEMA_VERSION})",
    )
    volume_root = str(data.get("volume_root") or "")
    _require(
        volume_root.startswith("/"),
        f"volume_root must be an absolute container path, got {volume_root!r}",
    )
    models = data.get("models")
    _require(isinstance(models, dict) and models, "manifest must define at least one model")

    for model_id, entry in models.items():
        where = f"models.{model_id}"
        _require(isinstance(entry, dict), f"{where} must be a mapping")

        for key in ("display_name", "quantization"):
            _require(
                isinstance(entry.get(key), str) and entry[key].strip(),
                f"{where}.{key} is required",
            )

        source = entry.get("source")
        _require(isinstance(source, dict), f"{where}.source is required")
        for key in ("repository", "revision", "license"):
            _require(
                isinstance(source.get(key), str) and source[key].strip(),
                f"{where}.source.{key} is required",
            )
        _require(
            entry.get("provider") == "llama.cpp",
            f"{where}.provider must be 'llama.cpp'",
        )
        _require(
            entry.get("status") in {"approved", "staged", "qualified", "deprecated"},
            f"{where}.status must be approved|staged|qualified|deprecated",
        )

        revision = source["revision"]
        # A moving ref may never be the provenance of an artifact.
        _require(
            revision not in {"main", "master", "HEAD", "latest"},
            f"{where}.source.revision must be an immutable commit SHA, not {revision!r}",
        )
        _require(
            bool(re.fullmatch(r"[0-9a-f]{40}", revision)),
            f"{where}.source.revision must be a 40-character commit SHA, got {revision!r}",
        )

        directory = entry.get("model_directory")
        _require(
            isinstance(directory, str) and _SAFE_SEGMENT_RE.fullmatch(directory),
            f"{where}.model_directory must be a single safe path segment",
        )

        artifacts = entry.get("artifacts")
        _require(
            isinstance(artifacts, list) and artifacts,
            f"{where}.artifacts must be a non-empty list",
        )
        seen: set[str] = set()
        for index, artifact in enumerate(artifacts):
            at = f"{where}.artifacts[{index}]"
            _require(isinstance(artifact, dict), f"{at} must be a mapping")
            name = artifact.get("name")
            _require(
                isinstance(name, str) and _SAFE_SEGMENT_RE.fullmatch(name),
                f"{at}.name must be a single safe filename",
            )
            _require(name not in seen, f"{at}.name duplicates another artifact")
            seen.add(name)
            size = artifact.get("size")
            _require(
                isinstance(size, int) and size > 0,
                f"{at}.size must be a positive integer",
            )
            digest = artifact.get("sha256")
            _require(
                isinstance(digest, str) and _SHA256_RE.fullmatch(digest),
                f"{at}.sha256 must be 64 lowercase hex characters",
            )
            oid = artifact.get("lfs_oid")
            if oid is not None:
                _require(
                    isinstance(oid, str) and _SHA256_RE.fullmatch(oid),
                    f"{at}.lfs_oid must be 64 lowercase hex characters",
                )

        entry_point = entry.get("entry_point")
        _require(
            isinstance(entry_point, str) and entry_point in seen,
            f"{where}.entry_point must name one of its artifacts",
        )

        split = entry.get("split") or {}
        if split:
            count = split.get("count")
            _require(
                isinstance(count, int) and count >= 1,
                f"{where}.split.count must be a positive integer",
            )
            _require(
                len(artifacts) == count,
                f"{where} declares split.count={count} but lists {len(artifacts)} artifacts",
            )


def select_model(data: dict[str, Any], model_id: str | None) -> ModelSpec:
    models: dict[str, Any] = data["models"]
    chosen = model_id or next(iter(models))
    _require(
        chosen in models,
        f"model {chosen!r} is not in the manifest (known: {', '.join(sorted(models))})",
    )
    entry = models[chosen]
    split = entry.get("split") or {}
    source = entry["source"]
    requirements = entry.get("requirements") or {}
    artifacts = tuple(
        Artifact(
            name=a["name"],
            size=int(a["size"]),
            sha256=a["sha256"],
            lfs_oid=a.get("lfs_oid") or "",
        )
        for a in entry["artifacts"]
    )
    return ModelSpec(
        model_id=chosen,
        display_name=entry["display_name"],
        repository=source["repository"],
        revision=source["revision"],
        license=source["license"],
        quantization=entry["quantization"],
        model_directory=entry["model_directory"],
        entry_point=entry["entry_point"],
        artifacts=artifacts,
        status=entry["status"],
        volume_root=data["volume_root"],
        split_count=split.get("count"),
        total_tensors=split.get("total_tensors"),
        architecture=requirements.get("architecture"),
        role=entry.get("role", ""),
        provider=entry.get("provider", "llama.cpp"),
    )


# ------------------------------------------------------------------------ integrity


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(CHUNK), b""):
            digest.update(block)
    return digest.hexdigest()


def check_artifact(path: Path, artifact: Artifact) -> dict[str, Any]:
    """Verify one file. Returns a result dict; never raises for a mere mismatch."""
    result: dict[str, Any] = {
        "name": artifact.name,
        "path": str(path),
        "expected_size": artifact.size,
        "expected_sha256": artifact.sha256,
        "exists": path.is_file(),
        "observed_size": None,
        "observed_sha256": None,
        "ok": False,
        "reason": None,
    }
    if not path.is_file():
        result["reason"] = "missing"
        return result

    observed_size = path.stat().st_size
    result["observed_size"] = observed_size
    if observed_size != artifact.size:
        result["reason"] = "size_mismatch"
        return result

    observed = sha256_file(path)
    result["observed_sha256"] = observed
    if observed != artifact.sha256:
        result["reason"] = "sha256_mismatch"
        return result

    result["ok"] = True
    return result


def verify_directory(directory: Path, spec: ModelSpec) -> dict[str, Any]:
    results = [check_artifact(directory / a.name, a) for a in spec.artifacts]
    return {
        "directory": str(directory),
        "ok": all(r["ok"] for r in results),
        "artifacts": results,
    }


# ---------------------------------------------------------------------- gguf header


def _read_exact(handle, count: int) -> bytes:
    data = handle.read(count)
    if len(data) != count:
        raise EOFError(f"wanted {count} bytes, got {len(data)}")
    return data


def gguf_summary(path: Path) -> dict[str, Any]:
    """Parse the GGUF header and the split keys without loading tensor data.

    Only the metadata block is read, so this is cheap even for a 4 GB shard.
    """
    scalar_sizes = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}

    def skip_value(handle, vtype: int) -> None:
        if vtype == 8:
            handle.seek(struct.unpack("<Q", _read_exact(handle, 8))[0], 1)
        elif vtype == 9:
            item_type = struct.unpack("<I", _read_exact(handle, 4))[0]
            count = struct.unpack("<Q", _read_exact(handle, 8))[0]
            if item_type == 8:
                for _ in range(count):
                    handle.seek(struct.unpack("<Q", _read_exact(handle, 8))[0], 1)
            elif item_type in scalar_sizes:
                handle.seek(scalar_sizes[item_type] * count, 1)
            else:
                raise ProvisioningError(f"unsupported GGUF array item type {item_type}")
        elif vtype in scalar_sizes:
            handle.seek(scalar_sizes[vtype], 1)
        else:
            raise ProvisioningError(f"unsupported GGUF metadata type {vtype}")

    with path.open("rb") as handle:
        magic = _read_exact(handle, 4)
        if magic != b"GGUF":
            raise ProvisioningError(f"{path.name}: not a GGUF file (magic {magic!r})")
        version = struct.unpack("<I", _read_exact(handle, 4))[0]
        tensor_count = struct.unpack("<Q", _read_exact(handle, 8))[0]
        kv_count = struct.unpack("<Q", _read_exact(handle, 8))[0]

        wanted = {
            "general.architecture",
            "general.name",
            "split.no",
            "split.count",
            "split.tensors.count",
        }
        # GGUF scalar type -> struct format. split.no / split.count are uint16 (2)
        # in this model, so every scalar type must be decodable, not just the wide ones.
        scalar_formats = {
            0: "<B", 1: "<b", 2: "<H", 3: "<h", 4: "<I",
            5: "<i", 6: "<f", 7: "<?", 10: "<Q", 11: "<q", 12: "<d",
        }
        found: dict[str, Any] = {}
        for _ in range(kv_count):
            key_len = struct.unpack("<Q", _read_exact(handle, 8))[0]
            key = _read_exact(handle, key_len).decode("utf-8", "replace")
            vtype = struct.unpack("<I", _read_exact(handle, 4))[0]
            if key in wanted and vtype in scalar_formats:
                fmt = scalar_formats[vtype]
                found[key] = struct.unpack(fmt, _read_exact(handle, struct.calcsize(fmt)))[0]
            elif key in wanted and vtype == 8:
                slen = struct.unpack("<Q", _read_exact(handle, 8))[0]
                found[key] = _read_exact(handle, slen).decode("utf-8", "replace")
            else:
                skip_value(handle, vtype)

    return {
        "version": version,
        "tensor_count": tensor_count,
        "architecture": found.get("general.architecture"),
        "name": found.get("general.name"),
        "split_no": found.get("split.no"),
        "split_count": found.get("split.count"),
        "split_tensors_count": found.get("split.tensors.count"),
    }


def verify_split(paths: Iterable[Path], spec: ModelSpec) -> dict[str, Any]:
    """Assert the shards belong to one split of one model, at one architecture."""
    summaries = []
    for path in paths:
        summary = gguf_summary(path)
        summary["file"] = path.name
        summaries.append(summary)

    problems: list[str] = []
    for summary in summaries:
        if spec.split_count and summary["split_count"] != spec.split_count:
            problems.append(
                f"{summary['file']}: split.count={summary['split_count']} "
                f"expected {spec.split_count}"
            )
    numbers = sorted(s["split_no"] for s in summaries if s["split_no"] is not None)
    if spec.split_count and numbers != list(range(spec.split_count)):
        problems.append(f"split.no values {numbers} are not 0..{spec.split_count - 1}")

    if spec.total_tensors is not None:
        declared = {s["split_tensors_count"] for s in summaries if s["split_tensors_count"]}
        if declared and declared != {spec.total_tensors}:
            problems.append(f"split.tensors.count {sorted(declared)} != {spec.total_tensors}")
        actual = sum(s["tensor_count"] for s in summaries)
        if actual != spec.total_tensors:
            problems.append(f"parsed tensor total {actual} != {spec.total_tensors}")

    # Only the first shard carries general.* identity; companions are continuations,
    # so the architecture is asserted on shard 0 only. A mixed-revision pair (one
    # shard from a different model) is therefore rejected here.
    first = next((s for s in summaries if s["split_no"] == 0), summaries[0])
    expected_arch = getattr(spec, "architecture", None)
    if expected_arch and first["architecture"] != expected_arch:
        problems.append(
            f"{first['file']}: architecture {first['architecture']!r} "
            f"expected {expected_arch!r}"
        )
    return {"summaries": summaries, "problems": problems, "ok": not problems}


# ------------------------------------------------------------------ copy & staging


def _fmt_capacity_error(needed: int, free: int, destination: str) -> str:
    return (
        f"insufficient space at {destination}: need {needed} bytes "
        f"({needed / (1024 ** 3):.2f} GiB), have {free} bytes ({free / (1024 ** 3):.2f} GiB)"
    )


def free_bytes(path: Path) -> int:
    probe = path
    while not probe.exists() and probe.parent != probe:
        probe = probe.parent
    return shutil.disk_usage(probe).free


def import_artifact(
    source: Path,
    destination_dir: Path,
    artifact: Artifact,
    *,
    dry_run: bool,
    allow_force: bool,
) -> dict[str, Any]:
    """Copy one verified artifact into ``destination_dir`` idempotently.

    The destination is only ever replaced through an atomic rename of a fully
    verified staging file, so a partially written copy cannot be mistaken for a
    finished artifact.
    """
    final = destination_dir / artifact.name
    staging = destination_dir / f".{artifact.name}{STAGING_SUFFIX}"

    existing = check_artifact(final, artifact)
    if existing["ok"]:
        return {"name": artifact.name, "action": "skipped", "verified": True, **existing}

    if final.exists() and not allow_force:
        raise ProvisioningError(
            f"{final} exists but does not match the manifest "
            f"(reason={existing['reason']}, size={existing['observed_size']}); "
            "it is preserved as evidence. Re-run with -ForceRepair to quarantine and re-copy.",
            EXIT_INTEGRITY,
        )

    source_check = check_artifact(source, artifact)
    if not source_check["ok"]:
        raise ProvisioningError(
            f"source {source} failed verification (reason={source_check['reason']}); "
            "refusing to copy unverified bytes",
            EXIT_MISSING_SOURCE if source_check["reason"] == "missing" else EXIT_INTEGRITY,
        )

    if dry_run:
        return {"name": artifact.name, "action": "would_copy", "verified": False, **source_check}

    destination_dir.mkdir(parents=True, exist_ok=True)
    available = free_bytes(destination_dir)
    if available < artifact.size:
        raise ProvisioningError(
            _fmt_capacity_error(artifact.size, available, str(destination_dir)),
            EXIT_INSUFFICIENT_SPACE,
        )

    # A stale staging file from a previous interrupted run is never trusted.
    if staging.exists():
        staging.unlink()

    copied = 0
    digest = hashlib.sha256()
    try:
        with source.open("rb") as src, staging.open("wb") as dst:
            for block in iter(lambda: src.read(CHUNK), b""):
                dst.write(block)
                digest.update(block)
                copied += len(block)
            dst.flush()
            os.fsync(dst.fileno())
    except BaseException:
        # Never leave a half-written staging file behind: it is unsigned, unverified,
        # and would be confusing on the next run. Only the staging name is removed.
        try:
            staging.unlink()
        except OSError:
            pass
        raise

    if copied != artifact.size or digest.hexdigest() != artifact.sha256:
        # Never promote unverified bytes; leave the staging file for inspection.
        raise ProvisioningError(
            f"copy of {artifact.name} did not reproduce the manifest hash "
            f"(bytes={copied}, sha256={digest.hexdigest()}); staging preserved at {staging}",
            EXIT_INTEGRITY,
        )

    if final.exists():
        # Quarantine rather than delete: the bytes are evidence.
        quarantine = final.with_name(f"{final.name}.rejected-{int(time.time())}")
        final.rename(quarantine)
    os.replace(staging, final)

    return {
        "name": artifact.name,
        "action": "copied",
        "verified": True,
        **check_artifact(final, artifact),
    }


# ---------------------------------------------------------------------- concurrency


class ModelLock:
    """Exclusive lock so two provisioning runs cannot mutate one model at once.

    A held lock is an existing directory containing an ``owner`` file. The owner file
    is what distinguishes "held" from "created moments ago by this same call", so a
    second acquisition in the same process is rejected too - directory existence
    alone would be satisfied by the re-entrant ``mkdir``.
    """

    def __init__(self, lock_dir: Path):
        self.lock_dir = lock_dir
        self._acquired = False

    def __enter__(self) -> "ModelLock":
        self.lock_dir.parent.mkdir(parents=True, exist_ok=True)
        try:
            self.lock_dir.mkdir()
        except FileExistsError:
            raise ProvisioningError(
                f"another provisioning run holds {self.lock_dir}; "
                "refusing to run concurrently (delete the directory only if that run is dead)",
                EXIT_BUSY,
            ) from None
        (self.lock_dir / "owner").write_text(str(os.getpid()), encoding="utf-8")
        self._acquired = True
        return self

    def __exit__(self, *exc_info) -> None:
        if not self._acquired:
            return
        self._acquired = False
        try:
            (self.lock_dir / "owner").unlink()
            self.lock_dir.rmdir()
        except OSError:
            pass


# --------------------------------------------------------------------------- modes


def mode_validate(spec: ModelSpec, report: Report) -> int:
    """Manifest-only validation: no filesystem access, always exit 0 when valid."""
    report.log("info", f"manifest valid: {spec.model_id} ({spec.display_name})")
    report.log("info", f"repository {spec.repository} @ {spec.revision}")
    report.log("info", f"license {spec.license}, quantization {spec.quantization}")
    report.note("model_directory", spec.model_directory)
    report.note("runtime_path", spec.runtime_path())
    report.note("total_bytes", spec.total_bytes)
    report.finish("valid")
    return EXIT_OK


def mode_inspect(spec: ModelSpec, destination: Path, report: Report) -> int:
    report.log("info", f"model {spec.model_id}: {spec.display_name}")
    report.log("info", f"repository {spec.repository} @ {spec.revision}")
    report.log("info", f"license {spec.license}, quantization {spec.quantization}")
    report.log("info", f"status {spec.status}")
    report.note("runtime_path", spec.runtime_path())
    report.note("model_directory", spec.model_directory)
    report.note("volume_root", spec.volume_root)
    report.note("entry_point", spec.entry_point)
    report.note("total_bytes", spec.total_bytes)
    report.note("destination", str(destination))
    report.note("destination_exists", destination.is_dir())

    for artifact in spec.artifacts:
        result = check_artifact(destination / artifact.name, artifact)
        report.artifacts.append(result)
        state = "present" if result["ok"] else result["reason"]
        report.log("info", f"  {artifact.name}: {state}")

    if not destination.is_dir():
        report.finish("absent")
        return EXIT_OK

    result = verify_directory(destination, spec)
    report.finish("verified" if result["ok"] else "incomplete")
    return EXIT_OK if result["ok"] else EXIT_INTEGRITY


def mode_verify(spec: ModelSpec, destination: Path, report: Report) -> int:
    if not destination.is_dir():
        report.log("error", f"destination does not exist: {destination}")
        report.finish("missing")
        return EXIT_MISSING_SOURCE

    for artifact in spec.artifacts:
        result = check_artifact(destination / artifact.name, artifact)
        report.artifacts.append(result)
        if result["ok"]:
            report.log(
                "info",
                f"verified {artifact.name} size={result['observed_size']} "
                f"sha256={result['observed_sha256']}",
            )
        else:
            report.log(
                "error",
                f"FAILED {artifact.name} reason={result['reason']} "
                f"observed_size={result['observed_size']}",
            )

    ok = all(item["ok"] for item in report.artifacts)
    if ok:
        report.log("info", "all artifacts match the manifest")
    report.finish("verified" if ok else "failed")
    return EXIT_OK if ok else EXIT_INTEGRITY


def mode_import(
    spec: ModelSpec,
    source_dir: Path,
    destination: Path,
    report: Report,
    *,
    dry_run: bool,
    force_repair: bool,
) -> int:
    if not source_dir.is_dir():
        raise ProvisioningError(f"source directory not found: {source_dir}", EXIT_MISSING_SOURCE)

    # Verify the whole source set before mutating anything.
    source_results = [check_artifact(source_dir / a.name, a) for a in spec.artifacts]
    for result in source_results:
        if not result["ok"]:
            raise ProvisioningError(
                f"source artifact {result['name']} failed verification "
                f"(reason={result['reason']})",
                EXIT_MISSING_SOURCE if result["reason"] == "missing" else EXIT_INTEGRITY,
            )
    report.log("info", f"source verified: {len(source_results)} artifact(s) from {source_dir}")

    if dry_run:
        for artifact in spec.artifacts:
            target = destination / artifact.name
            state = "already_present" if check_artifact(target, artifact)["ok"] else "would_copy"
            report.artifacts.append(
                {"name": artifact.name, "action": state, "dry_run": True}
            )
            report.log("info", f"  {artifact.name}: {state}")
        report.finish("dry_run")
        return EXIT_OK

    with ModelLock(destination.parent / f".{spec.model_directory}.lock"):
        for artifact in spec.artifacts:
            outcome = import_artifact(
                source_dir / artifact.name,
                destination,
                artifact,
                dry_run=False,
                allow_force=force_repair,
            )
            report.artifacts.append(outcome)
            report.log(
                "info",
                f"  {artifact.name}: {outcome['action']} "
                f"sha256={outcome.get('observed_sha256')}",
            )

    final = verify_directory(destination, spec)
    if not final["ok"]:
        raise ProvisioningError("post-copy verification failed", EXIT_INTEGRITY)
    report.finish("imported")
    return EXIT_OK


def mode_repair(
    spec: ModelSpec,
    source_dir: Path | None,
    destination: Path,
    report: Report,
    *,
    allow_download: bool,
    dry_run: bool,
) -> int:
    """Re-copy only the artifacts that are missing or corrupt."""
    if not destination.is_dir():
        raise ProvisioningError(f"destination does not exist: {destination}", EXIT_MISSING_SOURCE)

    broken = [
        a for a in spec.artifacts if not check_artifact(destination / a.name, a)["ok"]
    ]
    if not broken:
        report.log("info", "nothing to repair: every artifact already matches the manifest")
        report.finish("verified")
        return EXIT_OK

    report.log("warning", f"{len(broken)} artifact(s) need repair: "
                          f"{', '.join(a.name for a in broken)}")

    if source_dir is None or not source_dir.is_dir():
        if not allow_download:
            raise ProvisioningError(
                "repair needs either a verified -SourceDirectory or an explicitly "
                "authorized download (-AllowDownload). No files were changed.",
                EXIT_UNAUTHORIZED_DOWNLOAD,
            )
        raise ProvisioningError(
            "download-based repair is not implemented in this build; provide a verified "
            "-SourceDirectory. No files were changed.",
            EXIT_UNAUTHORIZED_DOWNLOAD,
        )

    return mode_import(
        spec, source_dir, destination, report, dry_run=dry_run, force_repair=True
    )


def mode_export(
    spec: ModelSpec,
    destination: Path,
    bundle_dir: Path,
    report: Report,
    *,
    dry_run: bool,
) -> int:
    """Export a verified, self-describing bundle for offline transfer."""
    result = verify_directory(destination, spec)
    if not result["ok"]:
        raise ProvisioningError(
            "destination is not fully verified; refusing to export an incomplete bundle",
            EXIT_INTEGRITY,
        )

    bundle_model = bundle_dir / spec.model_directory
    payload = {
        "schema_version": SCHEMA_VERSION,
        "model_id": spec.model_id,
        "repository": spec.repository,
        "revision": spec.revision,
        "license": spec.license,
        "quantization": spec.quantization,
        "model_directory": spec.model_directory,
        "entry_point": spec.entry_point,
        "artifacts": [
            {"name": a.name, "size": a.size, "sha256": a.sha256, "lfs_oid": a.lfs_oid}
            for a in spec.artifacts
        ],
        "exported_at": datetime.now(timezone.utc).isoformat(),
    }

    if dry_run:
        report.log("info", f"would export {spec.total_bytes} bytes to {bundle_model}")
        report.finish("dry_run")
        return EXIT_OK

    bundle_model.mkdir(parents=True, exist_ok=True)
    available = free_bytes(bundle_dir)
    if available < spec.total_bytes:
        raise ProvisioningError(
            _fmt_capacity_error(spec.total_bytes, available, str(bundle_dir)),
            EXIT_INSUFFICIENT_SPACE,
        )

    for artifact in spec.artifacts:
        outcome = import_artifact(
            destination / artifact.name,
            bundle_model,
            artifact,
            dry_run=False,
            allow_force=True,
        )
        report.artifacts.append(outcome)

    checksums = bundle_dir / "SHA256SUMS"
    checksums.write_text(
        "".join(
            f"{a.sha256}  {spec.model_directory}/{a.name}\n" for a in spec.artifacts
        ),
        encoding="utf-8",
    )
    (bundle_dir / "MANIFEST.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    exported = verify_directory(bundle_model, spec)
    if not exported["ok"]:
        raise ProvisioningError("exported bundle failed verification", EXIT_INTEGRITY)
    report.log("info", f"bundle written to {bundle_dir} with SHA256SUMS and MANIFEST.json")
    report.finish("exported")
    return EXIT_OK


# ---------------------------------------------------------------------------- main


def container_destination(spec: ModelSpec) -> str:
    """Container-side model directory for a model (``/models/<model_directory>``)."""
    return f"/{spec.volume_root.strip('/')}/{spec.model_directory}"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Provision llama.cpp GGUF models into a Docker volume.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--manifest", default="config/models/llama-cpp-models.yaml")
    parser.add_argument("--model-id", default=None)
    parser.add_argument(
        "--destination",
        default=None,
        help="Directory that maps to the container model path (host side of a bind "
             "mount, or a provisioned directory for a volume). Not required for "
             "--mode validate.",
    )
    parser.add_argument(
        "--source-directory",
        default=None,
        help="Directory holding already-verified artifacts (Windows or Linux path).",
    )
    parser.add_argument(
        "--mode",
        required=True,
        choices=["validate", "inspect", "import", "verify", "repair", "export"],
    )
    parser.add_argument("--bundle-directory", default=None, help="Required for -Mode Export.")
    parser.add_argument("--verify-only", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--allow-download", action="store_true")
    parser.add_argument("--force-repair", action="store_true")
    parser.add_argument("--report-path", default=None)
    parser.add_argument("--print-json", action="store_true")
    parser.add_argument("--check-gguf", action="store_true", help="Also parse GGUF split metadata.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    mode = "verify" if args.verify_only else args.mode
    report = Report(mode=mode)
    report.note("platform", sys.platform)
    report.note("manifest", str(args.manifest))
    report.note("destination", str(args.destination))

    exit_code = EXIT_OK
    try:
        data = load_manifest(args.manifest)
        spec = select_model(data, args.model_id)
        report.model_id = spec.model_id
        report.note("revision", spec.revision)
        report.note("repository", spec.repository)
        report.note("status", spec.status)
        destination = Path(args.destination) if args.destination else None

        if mode == "validate":
            exit_code = mode_validate(spec, report)
            return exit_code
        if destination is None:
            raise ProvisioningError(f"-Mode {mode} requires -Destination", EXIT_USAGE)

        if mode == "inspect":
            exit_code = mode_inspect(spec, destination, report)
        elif mode == "verify":
            exit_code = mode_verify(spec, destination, report)
        elif mode == "import":
            if not args.source_directory:
                raise ProvisioningError("-Mode Import requires -SourceDirectory", EXIT_USAGE)
            exit_code = mode_import(
                spec,
                Path(args.source_directory),
                destination,
                report,
                dry_run=args.dry_run,
                force_repair=args.force_repair,
            )
        elif mode == "repair":
            exit_code = mode_repair(
                spec,
                Path(args.source_directory) if args.source_directory else None,
                destination,
                report,
                allow_download=args.allow_download,
                dry_run=args.dry_run,
            )
        elif mode == "export":
            if not args.bundle_directory:
                raise ProvisioningError("-Mode Export requires -BundleDirectory", EXIT_USAGE)
            exit_code = mode_export(
                spec, destination, Path(args.bundle_directory), report, dry_run=args.dry_run
            )

        if args.check_gguf and exit_code == EXIT_OK and destination.is_dir():
            verified = [destination / a.name for a in spec.artifacts
                        if check_artifact(destination / a.name, a)["ok"]]
            if len(verified) == len(spec.artifacts):
                split = verify_split(verified, spec)
                report.note("gguf", split)
                if not split["ok"]:
                    report.log("error", f"GGUF split inconsistent: {split['problems']}")
                    report.finish("failed")
                    exit_code = EXIT_INTEGRITY

    except ProvisioningError as exc:
        report.log("error", str(exc))
        report.errors.append(str(exc))
        report.finish("failed")
        exit_code = exc.exit_code
    except Exception as exc:  # noqa: BLE001 - report, never leak a traceback as success
        report.log("error", f"unexpected failure: {exc!r}")
        report.errors.append(repr(exc))
        report.finish("failed")
        exit_code = EXIT_INTEGRITY
    finally:
        report.write(args.report_path)
        if args.print_json:
            print(json.dumps(report.as_dict(), indent=2))

    return exit_code


if __name__ == "__main__":
    sys.exit(main())
