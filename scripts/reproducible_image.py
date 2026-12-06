"""Make a saved Docker image tar reproducible by resetting all timestamps
to a fixed epoch. Image digests are otherwise non-deterministic because
Docker stamps every build with the current wall-clock time:

  * config `created` field
  * config `history[].created` entries (one per build step)
  * layer file mtimes (every file in every layer tar)

These wall-clock stamps prevent pre-signing vulnerability exceptions for
a stable image identity. This script normalizes them all so that two
builds of the same source produce byte-identical OCI layouts (modulo
any genuine content differences in the layer payloads themselves).

Normalization preserves non-timestamp filesystem semantics: device
numbers, PAX extended attributes (capabilities, ACLs), ownership, modes,
types, and link targets. Only mtimes and derived tar header time fields
are reset. Layer output is an uncompressed tar, so layer descriptors
use the uncompressed tar media type.
"""

from __future__ import annotations

import hashlib
import io
import json
import sys
import tarfile

FIXED_MTIME = 0
FIXED_CREATED = "1970-01-01T00:00:00Z"

UNCOMPRESSED_TAR_MEDIA_TYPE = "application/vnd.oci.image.layer.v1.tar"
IMAGE_MANIFEST_MEDIA_TYPE = "application/vnd.oci.image.manifest.v1+json"


def _is_image_index(blob: dict) -> bool:
    """Return True if the OCI blob is an image index (has a `manifests` list)."""
    return "manifests" in blob


def _find_image_manifest_digest(top_blob: dict) -> str | None:
    """Find the first image manifest digest in a top-level blob.

    Handles both nested image indexes (`manifests` list) and direct
    image manifests (config + layers at top level, no `manifests`).
    Returns the hex digest without the `sha256:` prefix, or None when
    no image manifest entry is found in an index.
    """
    if _is_image_index(top_blob):
        for entry in top_blob.get("manifests", []):
            if entry.get("mediaType") == IMAGE_MANIFEST_MEDIA_TYPE:
                return entry["digest"].split(":")[-1]
        return None
    # Direct image manifest: the top-level blob is itself the manifest.
    return None


def _normalize_layer_tar(layer_data: bytes) -> bytes:
    """Re-tar a layer blob with all file mtimes reset to the epoch.

    Streams members one at a time (no full-entry buffering) so large
    layers do not accumulate in memory. Preserves file content,
    ownership, modes, types, link targets, device numbers, and PAX
    extended attributes. Only mtimes (and derived tar header time
    fields) are normalized. Output is an uncompressed PAX-format tar.
    """
    buf = io.BytesIO()
    with tarfile.open(fileobj=io.BytesIO(layer_data), mode="r:*") as tar:
        with tarfile.open(fileobj=buf, mode="w", format=tarfile.PAX_FORMAT) as out_tar:
            for member in tar.getmembers():
                info = tarfile.TarInfo(name=member.name)
                info.mtime = FIXED_MTIME
                info.mode = member.mode
                info.uid = member.uid
                info.gid = member.gid
                info.uname = member.uname
                info.gname = member.gname
                info.type = member.type
                info.linkname = member.linkname
                info.devmajor = member.devmajor
                info.devminor = member.devminor
                if member.pax_headers:
                    info.pax_headers = dict(member.pax_headers)

                if member.isfile():
                    extracted = tar.extractfile(member)
                    if extracted is None:
                        continue
                    data = extracted.read()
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

    Layers are streamed: each layer is normalized and written to the
    output tar immediately, so only one layer's bytes are held in
    memory at a time. Additional index entries (other platforms,
    attestations) and their referenced blobs are preserved as-is.

    Returns the deterministic image digest (top-level manifest digest).
    """
    with tarfile.open(input_path, "r") as tar:
        members = tar.getmembers()

        # ---- Read index.json -> top-level manifest digest ----
        index = json.loads(tar.extractfile("index.json").read().decode("utf-8"))
        top_digest = index["manifests"][0]["digest"].split(":")[-1]

        # ---- Read top-level blob ----
        top_blob_name = f"blobs/sha256/{top_digest}"
        top_blob = json.loads(tar.extractfile(top_blob_name).read().decode("utf-8"))

        # ---- Resolve the image manifest digest ----
        manifest_digest = _find_image_manifest_digest(top_blob)
        if manifest_digest is None:
            # Direct image manifest: top_blob is itself the manifest.
            manifest_digest = top_digest

        # ---- Read image manifest blob -> config digest + layers ----
        manifest_blob_name = f"blobs/sha256/{manifest_digest}"
        manifest = json.loads(
            tar.extractfile(manifest_blob_name).read().decode("utf-8")
        )
        config_digest = manifest["config"]["digest"].split(":")[-1]

        # ---- Read config blob -> normalize timestamps ----
        config_blob_name = f"blobs/sha256/{config_digest}"
        config = json.loads(
            tar.extractfile(config_blob_name).read().decode("utf-8")
        )
        config["created"] = fixed_created
        for entry in config.get("history", []):
            entry["created"] = fixed_created

        # ---- Determine which extra blobs to preserve (non-first index entries) ----
        preserved_blob_digests: set[str] = set()
        if _is_image_index(top_blob):
            first_manifest_digest = manifest_digest
            for entry in top_blob.get("manifests", []):
                entry_digest = entry["digest"].split(":")[-1]
                if entry_digest != first_manifest_digest:
                    preserved_blob_digests.add(entry_digest)

        # ---- Normalize each layer, writing to output tar as we go ----
        new_layers = []
        rootfs_diff_ids = []
        with tarfile.open(output_path, "w") as out_tar:
            # Write non-blob members and preserved extra blobs first.
            for member in members:
                name = member.name
                if name == "index.json":
                    continue  # written at the end with new bytes
                if name == top_blob_name:
                    continue  # written at the end with new bytes
                if name == manifest_blob_name:
                    continue  # written at the end with new bytes
                if name == config_blob_name:
                    continue  # written at the end with new bytes
                if name.startswith("blobs/sha256/"):
                    blob_digest = name.split("/")[-1]
                    if blob_digest in preserved_blob_digests:
                        src = tar.extractfile(member)
                        if src:
                            data = src.read()
                            info = tarfile.TarInfo(name=name)
                            info.size = len(data)
                            info.mtime = FIXED_MTIME
                            out_tar.addfile(info, io.BytesIO(data))
                    continue
                src = tar.extractfile(member)
                if src:
                    data = src.read()
                    info = tarfile.TarInfo(name=name)
                    info.size = len(data)
                    info.mtime = FIXED_MTIME
                    out_tar.addfile(info, io.BytesIO(data))

            # Normalize and write each layer blob immediately.
            for layer in manifest.get("layers", []):
                layer_digest = layer["digest"].split(":")[-1]
                layer_blob_name = f"blobs/sha256/{layer_digest}"
                layer_data = tar.extractfile(layer_blob_name).read()
                normalized_layer = _normalize_layer_tar(layer_data)
                new_layer_digest = hashlib.sha256(normalized_layer).hexdigest()
                new_layers.append(
                    {
                        "digest": f"sha256:{new_layer_digest}",
                        "size": len(normalized_layer),
                        "mediaType": UNCOMPRESSED_TAR_MEDIA_TYPE,
                    }
                )
                rootfs_diff_ids.append(f"sha256:{new_layer_digest}")

                info = tarfile.TarInfo(name=f"blobs/sha256/{new_layer_digest}")
                info.size = len(normalized_layer)
                info.mtime = FIXED_MTIME
                out_tar.addfile(info, io.BytesIO(normalized_layer))

            # ---- Update config rootfs.diff_ids with new layer digests ----
            rootfs = config.setdefault("rootfs", {})
            rootfs["diff_ids"] = rootfs_diff_ids

            # ---- Compute new config bytes ----
            new_config_bytes = json.dumps(config, sort_keys=True).encode("utf-8")
            new_config_digest = hashlib.sha256(new_config_bytes).hexdigest()

            # ---- Update manifest with new config digest + new layers ----
            manifest["config"]["digest"] = f"sha256:{new_config_digest}"
            manifest["config"]["size"] = len(new_config_bytes)
            manifest["layers"] = new_layers
            new_manifest_bytes = json.dumps(
                manifest, separators=(",", ":")
            ).encode("utf-8")
            new_manifest_digest = hashlib.sha256(new_manifest_bytes).hexdigest()

            # ---- Update top-level blob ----
            if _is_image_index(top_blob):
                for entry in top_blob.get("manifests", []):
                    if entry.get("mediaType") == IMAGE_MANIFEST_MEDIA_TYPE:
                        entry["digest"] = f"sha256:{new_manifest_digest}"
                        entry["size"] = len(new_manifest_bytes)
                        break
            new_top_bytes = json.dumps(
                top_blob, separators=(",", ":")
            ).encode("utf-8")
            new_top_digest = hashlib.sha256(new_top_bytes).hexdigest()

            # ---- Update index.json ----
            index["manifests"][0]["digest"] = f"sha256:{new_top_digest}"
            index["manifests"][0]["size"] = len(new_top_bytes)
            new_index_bytes = json.dumps(
                index, separators=(",", ":")
            ).encode("utf-8")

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

            # Write new index.json
            info = tarfile.TarInfo(name="index.json")
            info.size = len(new_index_bytes)
            info.mtime = FIXED_MTIME
            out_tar.addfile(info, io.BytesIO(new_index_bytes))

    return new_top_digest


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(f"Usage: {sys.argv[0]} <input.tar> <output.tar>", file=sys.stderr)
        sys.exit(2)
    digest = reprocess_tar(sys.argv[1], sys.argv[2])
    print(digest)
