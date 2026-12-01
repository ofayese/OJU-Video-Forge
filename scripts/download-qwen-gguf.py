#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Qwen2.5-7B-Instruct-Q4_K_M GGUF Acquisition Script."""

import os
from pathlib import Path

try:
    import requests
except ImportError:
    print("Installing requests...")
    os.system("pip install requests -q")
    import requests  # noqa: F401 - verify the installation succeeded


# Configuration
REPO_ID = "Qwen/Qwen2.5-7B-Instruct-GGUF"
REVISION = "main"
TARGET_DIR = Path(r"C:\ProgramData\OJU Video Forge\models\qwen2.5-7B-Instruct-GGUF")

# Target shards (Q4_K_M quantization)
Q4_K_M_SHARDS = [
    "qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf",
    "qwen2.5-7b-instruct-q4_k_m-00002-of-00002.gguf",
]

# Print configuration summary
print("=" * 80)
print("Qwen2.5-7B-Instruct-Q4_K_M GGUF Acquisition System")
print("=" * 80)
print()
print(f"Repository: {REPO_ID}")
print(f"Revision: {REVISION}")
print(f"Target Directory: {TARGET_DIR}")
print(f"Shards to download ({len(Q4_K_M_SHARDS)}):")
for shard in Q4_K_M_SHARDS:
    print(f"  - {shard}")

# Ensure target directory exists
if not TARGET_DIR.exists():
    print("Creating target directory...")
    TARGET_DIR.mkdir(parents=True, exist_ok=True)

print("✓ Target directory verified and ready")
