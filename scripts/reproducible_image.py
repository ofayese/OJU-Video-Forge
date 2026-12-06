"""Make a saved Docker image tar reproducible by resetting all timestamps
to a fixed epoch. Image digests are otherwise non-deterministic because
Docker stamps every build with the current wall-clock time:

  * config `created` field
  * config `history[].created` entries (one per build step)
  * layer file mtimes (every file in every layer tar)

These wall-clock stamps prevent pre-signing vulnerability exceptions for
a stable image identity. This script normalizes them all so that two
builds of the same source produce byte-identical OCI layouts (modulo
any genuine content differences in the layer payloads themselves)."""

from __future__ import annotations

import hashlib
import io
import json
import sys
import tarfile

FIXED_MTIME = 0
FIXED_CREATED = "1970-01-01T00:00:00Z"


def _normalize_layer_tar(layer_data: bytes) -> bytes:
    """Re-tar a layer blob with all file mtimes reset to the epoch.

    Preserves file content, ownership, modes, types, and link targets.
    Only mtimes (and derived tar header time fields) are normalized.
    """
    with tarfile.open(fileobj=io.BytesIO(layer_data), mode="r:*") as tar:
        members = tar.getmembers()
        # Pre-read all file data so we don't hold the source tar open
        entries = []
        for member in members:
            data = None
            if member.isfile():
                extracted = tar.extractfile(member)
                if extracted is not None:
                    data = extracted.read()
            entries.append((member, data))

    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.GNU_FORMAT) as out_tar:
        for member, data in entries:
            info = tarfile.TarInfo(name=member.name)
            info.mtime = FIXED_MTIME
            info.mode = member.mode
            info.uid = member.uid
            info.gid = member.gid
            info.uname = member.uname
            info.gname = member.gname
            info.type = member.type
            info.linkname = member.linkname
            if data is not None:
                info.size = len(data)
                out_tar.addfile(info, io.BytesIO(data))
            else:
                info.size = 0
                out_tar.addfile(info)

    return buf.getvalue()


def reprocess_tar(
    input_path: str,
    output_path: str,
    fixed_created: str = FIXED_CREATED,
) -> str:
    """Rewrite an OCI-layout image tar with fully normalized timestamps.

    Normalizes:
      * config `created`
      * config `history[].created` for every build step
      * layer file mtimes (each layer tar is re-tarred with epoch mtimes)

    Returns the deterministic image digest (top-level manifest digest).
    """
    with tarfile.open(input_path, "r") as tar:
        members = tar.getmembers()

        # ---- Read index.json -> top-level manifest digest ----
        index = json.loads(tar.extractfile("index.json").read().decode("utf-8"))
        top_digest = index["manifests"][0]["digest"].split(":")[-1]

        # ---- Read top-level blob (image index) -> manifest digest ----
        top_blob_name = f"blobs/sha256/{top_digest}"
        top_blob = json.loads(tar.extractfile(top_blob_name).read().decode("utf-8"))

        manifest_digest = None
        for entry in top_blob.get("manifests", []):
            if entry.get("mediaType") == "application/vnd.oci.image.manifest.v1+json":
                manifest_digest = entry["digest"].split(":")[-1]
                break
        if manifest_digest is None:
            raise ValueError("no OCI image manifest found in top-level blob")

        # ---- Read image manifest blob -> config digest + layers ----
        manifest_blob_name = f"blobs/sha256/{manifest_digest}"
        manifest = json.loads(tar.extractfile(manifest_blob_name).read().decode("utf-8"))
        config_digest = manifest["config"]["digest"].split(":")[-1]

        # ---- Read config blob -> normalize timestamps ----
        config_blob_name = f"blobs/sha256/{config_digest}"
        config = json.loads(tar.extractfile(config_blob_name).read().decode("utf-8"))
        config["created"] = fixed_created
        for entry in config.get("history", []):
            entry["created"] = fixed_created

        # ---- Normalize each layer: reset mtimes, recompute digests ----
        new_layers = []
        normalized_layer_map = {}  # new_digest -> normalized bytes
        for layer in manifest.get("layers", []):
            layer_digest = layer["digest"].split(":")[-1]
            layer_blob_name = f"blobs/sha256/{layer_digest}"
            layer_data = tar.extractfile(layer_blob_name).read()
            normalized_layer = _normalize_layer_tar(layer_data)
            new_layer_digest = hashlib.sha256(normalized_layer).hexdigest()
            new_layers.append({
                "digest": f"sha256:{new_layer_digest}",
                "size": len(normalized_layer),
                "mediaType": layer.get("mediaType", "application/vnd.oci.image.layer.v1.tar"),
            })
            normalized_layer_map[new_layer_digest] = normalized_layer

        # ---- Update config rootfs.diff_ids with new layer digests ----
        rootfs = config.setdefault("rootfs", {})
        rootfs["diff_ids"] = [l["digest"] for l in new_layers]

        # ---- Compute new config bytes ----
        new_config_bytes = json.dumps(config, sort_keys=True).encode("utf-8")
        new_config_digest = hashlib.sha256(new_config_bytes).hexdigest()

        # ---- Update manifest with new config digest + new layers ----
        manifest["config"]["digest"] = f"sha256:{new_config_digest}"
        manifest["config"]["size"] = len(new_config_bytes)
        manifest["layers"] = [
            {"digest": l["digest"], "size": l["size"], "mediaType": l.get("mediaType", "application/vnd.oci.image.layer.v1.tar")}
            for l in new_layers
        ]
        new_manifest_bytes = json.dumps(manifest, separators=(",", ":")).encode("utf-8")
        new_manifest_digest = hashlib.sha256(new_manifest_bytes).hexdigest()

        # ---- Update top-level blob ----
        for entry in top_blob.get("manifests", []):
            if entry.get("mediaType") == "application/vnd.oci.image.manifest.v1+json":
                entry["digest"] = f"sha256:{new_manifest_digest}"
                entry["size"] = len(new_manifest_bytes)
                break
        new_top_bytes = json.dumps(top_blob, separators=(",", ":")).encode("utf-8")
        new_top_digest = hashlib.sha256(new_top_bytes).hexdigest()

        # ---- Update index.json ----
        index["manifests"][0]["digest"] = f"sha256:{new_top_digest}"
        index["manifests"][0]["size"] = len(new_top_bytes)
        new_index_bytes = json.dumps(index, separators=(",", ":")).encode("utf-8")

        # ---- Write new tar ----
        with tarfile.open(output_path, "w") as out_tar:
            for member in members:
                name = member.name
                if name in (config_blob_name, manifest_blob_name, top_blob_name):
                    continue
                if name == "index.json":
                    info = tarfile.TarInfo(name=name)
                    info.size = len(new_index_bytes)
                    info.mtime = FIXED_MTIME
                    out_tar.addfile(info, io.BytesIO(new_index_bytes))
                    continue
                if name == top_blob_name:
                    info = tarfile.TarInfo(name=name)
                    info.size = len(new_top_bytes)
                    info.mtime = FIXED_MTIME
                    out_tar.addfile(info, io.BytesIO(new_top_bytes))
                    continue
                if name == manifest_blob_name:
                    info = tarfile.TarInfo(name=name)
                    info.size = len(new_manifest_bytes)
                    info.mtime = FIXED_MTIME
                    out_tar.addfile(info, io.BytesIO(new_manifest_bytes))
                    continue
                # Layer blobs: replaced by normalized versions below
                # Skip ALL old blobs/sha256/ entries except config/manifest/top-level
                if name.startswith("blobs/sha256/"):
                    continue
                src = tar.extractfile(member)
                if src:
                    data = src.read()
                    info = tarfile.TarInfo(name=name)
                    info.size = len(data)
                    info.mtime = FIXED_MTIME
                    out_tar.addfile(info, io.BytesIO(data))

            # Write new config blob
            info = tarfile.TarInfo(name=f"blobs/sha256/{new_config_digest}")
            info.size = len(new_config_bytes)
            info.mtime = FIXED_MTIME
            out_tar.addfile(info, io.BytesIO(new_config_bytes))

            # Write new manifest blob
            info = tarfile.TarInfo(name=f"blobs/sha256/{new_manifest_digest}")
            info.size = len(new_manifest_bytes)
            info.mtime = FIXED_MTIME
            out_tar.addfile(info, io.BytesIO(new_manifest_bytes))

            # Write new top-level blob
            info = tarfile.TarInfo(name=f"blobs/sha256/{new_top_digest}")
            info.size = len(new_top_bytes)
            info.mtime = FIXED_MTIME
            out_tar.addfile(info, io.BytesIO(new_top_bytes))

            # Write normalized layer blobs
            for layer in new_layers:
                dgst = layer["digest"].split(":")[-1]
                normalized_data = normalized_layer_map[dgst]
                info = tarfile.TarInfo(name=f"blobs/sha256/{dgst}")
                info.size = len(normalized_data)
                info.mtime = FIXED_MTIME
                out_tar.addfile(info, io.BytesIO(normalized_data))

    return new_top_digest


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(f"Usage: {sys.argv[0]} <input.tar> <output.tar>", file=sys.stderr)
        sys.exit(2)
    digest = reprocess_tar(sys.argv[1], sys.argv[2])
    print(digest)
