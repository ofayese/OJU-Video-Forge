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
    for _ in range(kv):
        key = r.string()
        vt = r.u32()
        if vt == 8:
            r.string()
        elif vt == 9:
            it = r.u32()
            cnt = r.u64()
            if it == 8:
                for _ in range(cnt):
                    ln = r.u64()
                    fh.seek(ln, 1)
            elif it in SCALAR:
                fh.seek(SCALAR[it][2] * cnt, 1)
        else:
            print('unexpected vt', vt, 'at kv', _)
            break
    pos = fh.tell()
    print("pos after kv:", pos)
    fh.seek(pos)
    head = fh.read(40)
    print("bytes:", head.hex(" "))
    print("ascii:", "".join(chr(b) if 32 <= b < 127 else "." for b in head))
    print("first u64 =", struct.unpack("<Q", head[:8])[0])
    print("header parse expectation: tensor_count should follow")
    # re-read from KV end as if it were the tensor table
    fh.seek(pos)
    try:
        name_len = r.u64()
        print("tensor name len would be", name_len)
    except Exception as e:
        print("err", e)
