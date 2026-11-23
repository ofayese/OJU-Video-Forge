import struct
from pathlib import Path

path = Path(
    r"C:\ProgramData\OJU Video Forge\models\qwen2.5-7B-Instruct-GGUF"
    r"\qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf"
)

SCALAR = {0: ("u8", "B", 1), 1: ("i8", "b", 1), 2: ("u16", "H", 2), 3: ("i16", "h", 2),
          4: ("u32", "I", 4), 5: ("i32", "i", 4), 6: ("f32", "f", 4), 7: ("bool", "?", 1),
          10: ("u64", "Q", 8), 11: ("i64", "q", 8), 12: ("f64", "d", 8)}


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
        return self.raw(n).decode("utf-8", "replace")


with path.open("rb") as fh:
    r = R(fh)
    r.raw(4)
    ver = r.u32()
    tensors = r.u64()
    kv = r.u64()
    print("ver", ver, "tensors", tensors, "kv", kv)
    for i in range(kv):
        pos = fh.tell()
        key = r.string()
        vt = r.u32()
        if vt == 8:
            v = r.string()
            print(f"{i:2d} @{pos:<8} {key:44s} str({len(v)})")
        elif vt == 9:
            it = r.u32()
            cnt = r.u64()
            if it == 8:
                for _ in range(cnt):
                    fh.seek(r.u64(), 1)
            elif it in SCALAR:
                fh.seek(SCALAR[it][2] * cnt, 1)
            else:
                print(f"{i:2d} @{pos:<8} {key:44s} ARRAY it={it} cnt={cnt} <-- unknown item")
                break
            print(f"{i:2d} @{pos:<8} {key:44s} array it={it} cnt={cnt}")
        elif vt in SCALAR:
            v = struct.unpack("<" + SCALAR[vt][1], r.raw(SCALAR[vt][2]))[0]
            print(f"{i:2d} @{pos:<8} {key:44s} {SCALAR[vt][0]} {v}")
        else:
            print(f"{i:2d} @{pos:<8} {key:44s} UNKNOWN type {vt}")
            break
    end = fh.tell()
    print("end of kv block @", end)
    fh.seek(end)
    head = fh.read(48)
    print("next 48 bytes:", head.hex(" "))
    print("as ascii     :", "".join(chr(b) if 32 <= b < 127 else "." for b in head))
