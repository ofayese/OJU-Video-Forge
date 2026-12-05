import os

for fn in ("getxattr", "setxattr", "listxattr"):
    print(f"   os.{fn}: {'present' if hasattr(os, fn) else 'absent'}")
try:
    import posix1e  # noqa: F401
    print("   pylibacl(posix1e): importable")
except Exception as exc:
    print(f"   pylibacl(posix1e): not importable ({type(exc).__name__})")
