import struct
from pathlib import Path

path = Path(
    r"C:\ProgramData\OJU Video Forge\models\qwen2.5-7B-Instruct-GGUF"
    r"\qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf"
)

VT = {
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


class R:
    def __init__(self, fh):
        self.fh = fh

    def raw(self, n):
        d = self.fh.read(n)
        assert len(d) == n, (n, len(d))
        return d

    def u32(self):
        return struct.unpack("<I", self.raw(4))[0]

    def u64(self):
        return struct.unpack("<Q", self.raw(8))[0]

    def string(self):
        n = self.u64()
        return self.raw(n).decode("utf-8")


with path.open("rb") as fh:
    r = R(fh)
    print("magic", r.raw(4))
    print("version", r.u32())
    print("tensors", r.u64())
    kv = r.u64()
    print("kv", kv)
    for i in range(kv):
        start = fh.tell()
        key = r.string()
        vt = r.u32()
        if vt == 8:
            val = r.string()
            print(f"{i:2d} {key:38s} type=str len={len(val)}")
        elif vt == 9:
            it = r.u32()
            cnt = r.u64()
            if cnt > 64:
                print(f"{i:2d} {key:38s} type=array item={it} count={cnt}  <-- large, stopping")
                break
            vals = []
            for _ in range(cnt):
                vals.append(r.string() if it == 8 else "?")
            print(f"{i:2d} {key:38s} type=array item={it} count={cnt} {vals[:6]}")
        elif vt in VT:
            name, fmt, size = VT[vt]
            val = struct.unpack("<" + fmt, r.raw(size))[0]
            print(f"{i:2d} {key:38s} type={name} {val}")
        else:
            print(f"{i:2d} {key:38s} UNKNOWN type={vt} at {start}")
            break
    print("pos after kv", fh.tell())

    for i in range(3):
        tname = r.string()
        nd = r.u32()
        dims = [r.u32() for _ in range(nd)]
        t = r.u32()
        off = r.u64()
        print("tensor", i, tname, dims, t, off)
