#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Non-destructive GGUF structural inspection for the two Qwen2.5 Q4_K_M shards.

Parses the GGUF v3 header, every metadata KV (including the 152k-entry tokenizer
array, skipped over without materialising it) and the full tensor-info table of each
shard. Then asserts the two shards form one consistent two-way split.

Read-only: opens each file "rb" and never writes it.
"""

import struct
import sys
from pathlib import Path

TARGET_DIR = Path(r"C:\ProgramData\OJU Video Forge\models\qwen2.5-7B-Instruct-GGUF")

SHARDS = [
    "qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf",
    "qwen2.5-7b-instruct-q4_k_m-00002-of-00002.gguf",
]

SCALAR = {
    0: ("uint8", "B", 1),
    1: ("int8", "b", 1),
    2: ("uint16", "H", 2),
    3: ("int16", "h", 2),
    4: ("uint32", "I", 4),
    5: ("int32", "i", 4),
    6: ("float32", "f", 4),
    7: ("bool", "?", 1),
    10: ("uint64", "Q", 8),
    11: ("int64", "q", 8),
    12: ("float64", "d", 8),
}


class Reader:
    def __init__(self, fh):
        self.fh = fh

    def raw(self, n):
        data = self.fh.read(n)
        if len(data) != n:
            raise EOFError(f"wanted {n} bytes, got {len(data)}")
        return data

    def u32(self):
        return struct.unpack("<I", self.raw(4))[0]

    def u64(self):
        return struct.unpack("<Q", self.raw(8))[0]

    def string(self):
        return self.raw(self.u64()).decode("utf-8")

    def skip_strings(self, count):
        """Consume `count` length-prefixed strings without holding them in memory."""
        for _ in range(count):
            length = self.u64()
            self.fh.seek(length, 1)

    def value(self, vtype):
        if vtype == 8:
            return self.string()
        if vtype == 9:
            item_type = self.u32()
            count = self.u64()
            if item_type == 8:
                self.skip_strings(count)
                return f"<array<string> x{count}>"
            if item_type in SCALAR:
                self.fh.seek(SCALAR[item_type][2] * count, 1)
                return f"<array<{SCALAR[item_type][0]}> x{count}>"
            raise ValueError(f"unsupported GGUF array item type {item_type}")
        if vtype in SCALAR:
            name, fmt, size = SCALAR[vtype]
            return struct.unpack("<" + fmt, self.raw(size))[0]
        raise ValueError(f"unsupported GGUF metadata type {vtype}")


def inspect(name):
    path = TARGET_DIR / name
    print(f"\n=== {name} ===")
    print(f"absolute path : {path}")
    print(f"file size     : {path.stat().st_size}")

    with path.open("rb") as fh:
        reader = Reader(fh)
        magic = reader.raw(4)
        if magic != b"GGUF":
            raise SystemExit(f"{name}: bad magic {magic!r}")
        version = reader.u32()
        tensor_count = reader.u64()
        kv_count = reader.u64()
        print(f"magic         : GGUF")
        print(f"version       : {version}")
        print(f"tensor_count  : {tensor_count}")
        print(f"kv_count      : {kv_count}")
        if version != 3:
            raise SystemExit(f"{name}: unexpected GGUF version {version}")

        metadata = {}
        for _ in range(kv_count):
            key = reader.string()
            metadata[key] = reader.value(reader.u32())

        wanted = [
            "general.architecture",
            "general.name",
            "general.file_type",
            "general.quantization_version",
            "qwen2.block_count",
            "qwen2.embedding_length",
            "qwen2.context_length",
            "tokenizer.ggml.tokens",
            "tokenizer.ggml.token_type",
            "tokenizer.ggml.merges",
            "split.no",
            "split.count",
            "split.tensors.count",
        ]
        print("  metadata:")
        for key in wanted:
            if key in metadata:
                print(f"    {key:32s}: {metadata[key]}")
        print(f"    {'(all keys)' :32s}: {len(metadata)} parsed without desync")

        offsets = []
        for _ in range(tensor_count):
            tname = reader.string()
            n_dims = reader.u32()
            # GGUF v3 tensor dimensions are uint64, not uint32.
            dims = [reader.u64() for _ in range(n_dims)]
            ggml_type = reader.u32()
            offset = reader.u64()
            offsets.append((tname, dims, ggml_type, offset))

        data_start = fh.tell()
        file_size = path.stat().st_size
        payload = file_size - data_start
        print(f"tensor table  : {tensor_count} entries parsed, data starts at {data_start}")
        print(f"  first tensor: {offsets[0][0]} dims={offsets[0][1]} type={offsets[0][2]}")
        print(f"  last  tensor: {offsets[-1][0]} dims={offsets[-1][1]} type={offsets[-1][2]}")
        print(f"  payload     : {payload} bytes in this shard")
        if payload <= 0:
            raise SystemExit(f"{name}: no tensor data after tensor table")

    metadata["_tensor_count"] = tensor_count
    metadata["_tensor_names"] = [o[0] for o in offsets]
    metadata["_data_start"] = data_start
    return metadata


def main():
    metas = [inspect(name) for name in SHARDS]

    print("\n=== split consistency ===")
    no = [m.get("split.no") for m in metas]
    count = [m.get("split.count") for m in metas]
    arch = [m.get("general.architecture") for m in metas]
    names = [m.get("general.name") for m in metas]
    per_shard = [m["_tensor_count"] for m in metas]
    declared = [m.get("split.tensors.count") for m in metas]
    print(f"split.no        : {no}")
    print(f"split.count     : {count}")
    print(f"general.name    : {names}")
    print(f"architecture    : {arch}")
    print(f"tensors/shard   : {per_shard} (sum {sum(per_shard)})")
    print(f"split.tensors   : {declared}")

    shared = set(metas[0]["_tensor_names"]) & set(metas[1]["_tensor_names"])
    print(f"overlapping tensors between shards: {len(shared)}")

    consistent = (
        no == [0, 1]
        and count == [2, 2]
        # Only shard 0 carries general.* identity metadata; shard 1 is a pure
        # continuation, so architecture/name are asserted on shard 0 only.
        and arch[0] == "qwen2"
        and names[0] == "qwen2.5-7b-instruct"
        and arch[1] is None
        and names[1] is None
        and len(set(declared)) == 1
        and declared[0] == sum(per_shard)
        and not shared
    )
    print(f"SPLIT_CONSISTENT={consistent}")
    return 0 if consistent else 2


if __name__ == "__main__":
    sys.exit(main())
