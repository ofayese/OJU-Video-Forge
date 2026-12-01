import importlib.util
import struct
from pathlib import Path

spec = importlib.util.spec_from_file_location("insp", r"scripts\inspect-qwen-gguf.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

p = Path(
    r"C:\ProgramData\OJU Video Forge\models\qwen2.5-7B-Instruct-GGUF"
    r"\qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf"
)
fh = p.open("rb")
r = m.Reader(fh)
r.raw(4)
print("ver", r.u32())
tc = r.u64()
kv = r.u64()
print("tc", tc, "kv", kv)
for _ in range(kv):
    k = r.string()
    r.value(r.u32())
print("pos after kv", fh.tell())
print("size", p.stat().st_size)
for i in range(tc):
    try:
        tname = r.string()
        nd = r.u32()
        dims = [r.u32() for _ in range(nd)]
        t = r.u32()
        off = r.u64()
    except Exception as e:
        print("FAIL at tensor", i, "pos", fh.tell(), type(e).__name__, e)
        break
    if i < 3 or i > tc - 3:
        print(i, tname, dims, t, off)
else:
    print("all tensors parsed, data start", fh.tell())
fh.close()
