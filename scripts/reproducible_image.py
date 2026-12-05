"""Make a saved Docker image tar reproducible by resetting the config `created`
timestamp to a fixed epoch. Image digests are otherwise non-deterministic
because Docker stamps every build with the current wall-clock time, which
prevents pre-signing vulnerability exceptions for a stable image identity."""

from __future__ import annotations

import hashlib
import io
import json
import sys
import tarfile


def reprocess_tar(input_path: str, output_path: str, fixed_created: str = "1970-01-01T00:00:00Z") -> str:
    """Rewrite an OCI-layout image tar so the config `created` field is fixed.

    Returns the deterministic image digest (top-level manifest digest).
    """
    with tarfile.open(input_path, "r") as tar:
        members = tar.getmembers()

        # Read index.json -> top-level manifest digest
        index = json.loads(tar.extractfile("index.json").read().decode("utf-8"))
        top_digest = index["manifests"][0]["digest"].split(":")[-1]

        # Read top-level blob (image index) -> actual manifest digest
        top_blob_name = f"blobs/sha256/{top_digest}"
        top_blob = json.loads(tar.extractfile(top_blob_name).read().decode("utf-8"))

        manifest_digest = None
        for entry in top_blob.get("manifests", []):
            if entry.get("mediaType") == "application/vnd.oci.image.manifest.v1+json":
                manifest_digest = entry["digest"].split(":")[-1]
                break
        if manifest_digest is None:
            raise ValueError("no OCI image manifest found in top-level blob")

        # Read image manifest blob -> config digest
        manifest_blob_name = f"blobs/sha256/{manifest_digest}"
        manifest = json.loads(tar.extractfile(manifest_blob_name).read().decode("utf-8"))
        config_digest = manifest["config"]["digest"].split(":")[-1]

        # Read config blob -> reset `created`
        config_blob_name = f"blobs/sha256/{config_digest}"
        config = json.loads(tar.extractfile(config_blob_name).read().decode("utf-8"))
        config["created"] = fixed_created

        # Compute new blobs
        new_config_bytes = json.dumps(config, sort_keys=True).encode("utf-8")
        new_config_digest = hashlib.sha256(new_config_bytes).hexdigest()

        manifest["config"]["digest"] = f"sha256:{new_config_digest}"
        new_manifest_bytes = json.dumps(manifest, separators=(",", ":")).encode("utf-8")
        new_manifest_digest = hashlib.sha256(new_manifest_bytes).hexdigest()

        for entry in top_blob["manifests"]:
            if entry.get("mediaType") == "application/vnd.oci.image.manifest.v1+json":
                entry["digest"] = f"sha256:{new_manifest_digest}"
                entry["size"] = len(new_manifest_bytes)
        new_top_bytes = json.dumps(top_blob, separators=(",", ":")).encode("utf-8")
        new_top_digest = hashlib.sha256(new_top_bytes).hexdigest()

        index["manifests"][0]["digest"] = f"sha256:{new_top_digest}"
        index["manifests"][0]["size"] = len(new_top_bytes)
        new_index_bytes = json.dumps(index, separators=(",", ":")).encode("utf-8")

        # Write new tar
        with tarfile.open(output_path, "w") as out_tar:
            for member in members:
                name = member.name
                if name in (config_blob_name, manifest_blob_name, top_blob_name):
                    continue
                if name == "index.json":
                    info = tarfile.TarInfo(name=name)
                    info.size = len(new_index_bytes)
                    info.mtime = 0
                    out_tar.addfile(info, io.BytesIO(new_index_bytes))
                    continue
                if name == top_blob_name:
                    info = tarfile.TarInfo(name=name)
                    info.size = len(new_top_bytes)
                    info.mtime = 0
                    out_tar.addfile(info, io.BytesIO(new_top_bytes))
                    continue
                if name == manifest_blob_name:
                    info = tarfile.TarInfo(name=name)
                    info.size = len(new_manifest_bytes)
                    info.mtime = 0
                    out_tar.addfile(info, io.BytesIO(new_manifest_bytes))
                    continue
                src = tar.extractfile(member)
                if src:
                    data = src.read()
                    info = tarfile.TarInfo(name=name)
                    info.size = len(data)
                    info.mtime = member.mtime
                    out_tar.addfile(info, io.BytesIO(data))

            info = tarfile.TarInfo(name=f"blobs/sha256/{new_config_digest}")
            info.size = len(new_config_bytes)
            info.mtime = 0
            out_tar.addfile(info, io.BytesIO(new_config_bytes))

            info = tarfile.TarInfo(name=f"blobs/sha256/{new_manifest_digest}")
            info.size = len(new_manifest_bytes)
            info.mtime = 0
            out_tar.addfile(info, io.BytesIO(new_manifest_bytes))

            info = tarfile.TarInfo(name=f"blobs/sha256/{new_top_digest}")
            info.size = len(new_top_bytes)
            info.mtime = 0
            out_tar.addfile(info, io.BytesIO(new_top_bytes))

    return new_top_digest


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(f"Usage: {sys.argv[0]} <input.tar> <output.tar>", file=sys.stderr)
        sys.exit(2)
    digest = reprocess_tar(sys.argv[1], sys.argv[2])
    print(digest)
