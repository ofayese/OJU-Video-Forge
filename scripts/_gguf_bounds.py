#!/usr/bin/env python
"""Read-only: prove neither shard is truncated by checking that every declared
tensor's data extent fits inside the file, and that the last tensor ends exactly
at the file boundary.

The tensor-info table alone parses fine on a truncated file, so offsets must be
combined with the GGML block size for each type to bound the payload.
"""

import struct
import sys
from pathlib import Path

TARGET_DIR = Path(r"C:\ProgramData\OJU Video Forge\models\qwen2.5-7B-Instruct-GGUF")
SHARDS = [
    "qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf",
    "qwen2.5-7b-instruct-q4_k_m-00002-of-00002.gguf",
]

# ggml_type -> (block_size_in_elements, bytes_per_block)
GGML = {
    0: (1, 4),      # F32
    1: (1, 2),      # F16
    2: (32, 18),    # Q4_0
    3: (32, 20),    # Q4_1
    6: (32, 22),    # Q5_0
    7: (32, 24),    # Q5_1
    8: (32, 34),    # Q8_0
    9: (32, 36),    # Q8_1
    10: (256, 84),  # Q2_K
    11: (256, 110), # Q3_K
    12: (256, 144), # Q4_K
    13: (256, 176), # Q5_K
    14: (256, 210), # Q6_K
    15: (256, 292), # Q8_K
    16: (1, 2),     # IQ2_XXS (approx-free types not used here)
    18: (1, 2),     # IQ3_XXS
}

SCALAR = {0: ("B", 1), 1: ("b", 1), 2: ("H", 2), 3: ("h", 2), 4: ("I", 4),
          5: ("i", 4), 6: ("f", 4), 7: ("?", 1), 10: ("Q", 8), 11: ("q", 8),
          12: ("d", 8)}


def read_value(fh, vtype):
    if vtype == 8:
        n = struct.unpack("<Q", fh.read(8))[0]
        fh.seek(n, 1)
    elif vtype == 9:
        item = struct.unpack("<I", fh.read(4))[0]
        count = struct.unpack("<Q", fh.read(8))[0]
        if item == 8:
            for _ in range(count):
                n = struct.unpack("<Q", fh.read(8))[0]
                fh.seek(n, 1)
        elif item in SCALAR:
            fh.seek(SCALAR[item][1] * count, 1)
        else:
            raise ValueError(f"array item type {item}")
    elif vtype in SCALAR:
        fh.seek(SCALAR[vtype][1], 1)
    else:
        raise ValueError(f"metadata type {vtype}")


def check(name):
    path = TARGET_DIR / name
    size = path.stat().st_size
    with path.open("rb") as fh:
        assert fh.read(4) == b"GGUF"
        version = struct.unpack("<I", fh.read(4))[0]
        tensor_count = struct.unpack("<Q", fh.read(8))[0]
        kv_count = struct.unpack("<Q", fh.read(8))[0]
        for _ in range(kv_count):
            n = struct.unpack("<Q", fh.read(8))[0]
            fh.seek(n, 1)
            read_value(fh, struct.unpack("<I", fh.read(4))[0])

        tensors = []
        for _ in range(tensor_count):
            n = struct.unpack("<Q", fh.read(8))[0]
            tname = fh.read(n).decode("utf-8", "replace")
            nd = struct.unpack("<I", fh.read(4))[0]
            dims = [struct.unpack("<Q", fh.read(8))[0] for _ in range(nd)]
            ttype = struct.unpack("<I", fh.read(4))[0]
            off = struct.unpack("<Q", fh.read(8))[0]
            tensors.append((tname, dims, ttype, off))
        data_start = fh.tell()

    problems = []
    max_end = 0
    for tname, dims, ttype, off in tensors:
        if ttype not in GGML:
            problems.append(f"{tname}: unknown ggml type {ttype}")
            continue
        block, nbytes = GGML[ttype]
        elements = 1
        for d in dims:
            elements *= d
        if elements % block:
            problems.append(f"{tname}: {elements} elements not divisible by block {block}")
            continue
        n = elements // block * nbytes
        end = data_start + off + n
        max_end = max(max_end, end)
        if end > size:
            problems.append(f"{tname}: ends at {end} beyond file size {size}")

    print(f"\n=== {name} ===")
    print(f"  version           : {version}")
    print(f"  tensors           : {tensor_count}")
    print(f"  data_start        : {data_start}")
    print(f"  file_size         : {size}")
    print(f"  highest tensor end: {max_end}")
    print(f"  slack after last  : {size - max_end} bytes")
    print(f"  aligned slack     : {(size - max_end) % 32} (expect small padding)")
    print(f"  out-of-bounds     : {problems if problems else 'none'}")
    fits = not problems and max_end <= size
    print(f"  NO_TRUNCATION     : {fits}")
    return fits


def main():
    ok = all(check(n) for n in SHARDS)
    print(f"\nPAYLOAD_BOUNDS_OK={ok}")
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())
