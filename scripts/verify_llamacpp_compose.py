"""Assert the resolved llama.cpp Compose overlay against the deployment requirements.

Reads `docker compose config` output only - no container is created or started.
"""

import os
import subprocess
import sys

import yaml

MODEL_DIR = os.environ.get(
    "LLAMA_CPP_MODEL_DIR",
    r"C:\ProgramData\OJU Video Forge\models\qwen2.5-7B-Instruct-GGUF",
)

CMD = [
    "docker",
    "compose",
    "--env-file",
    ".env.development.example",
    "--profile",
    "gpu",
    "-f",
    "compose.yaml",
    "-f",
    "compose.dev.yaml",
    "-f",
    "compose.llamacpp.yaml",
    "config",
]


def main():
    env = {**os.environ, "LLAMA_CPP_MODEL_DIR": MODEL_DIR}
    out = subprocess.run(CMD, capture_output=True, text=True, check=True, env=env).stdout
    cfg = yaml.safe_load(out)
    svc = cfg["services"]["llama-cpp"]
    checks = []

    image = svc["image"]
    checks.append(("official pinned image by digest", image.startswith(
        "ghcr.io/ggml-org/llama.cpp@") and "@sha256:" in image, image))

    ports = svc.get("ports") or []
    checks.append(("no published host ports", ports == [], str(ports)))

    expose = [str(e) for e in (svc.get("expose") or [])]
    checks.append(("internal port 8080 exposed", "8080" in expose, str(expose)))

    nets = svc.get("networks") or {}
    checks.append((
        "private inference networks only",
        set(nets) <= {"inference", "agent-inference"} and all(
            cfg["networks"][n].get("internal") is True for n in nets),
        str(sorted(nets)),
    ))

    vols = {v["target"]: v for v in svc.get("volumes", []) if isinstance(v, dict)}
    models = vols.get("/models")
    checks.append((
        "read-only host bind mount of verified GGUF dir",
        bool(models)
        and models.get("type") == "bind"
        and models.get("read_only") is True
        and bool(models.get("source"))
        and "qwen2.5-7B-Instruct-GGUF" in str(models.get("source")),
        str(models),
    ))
    # A named volume on the same target would silently shadow the bind mount.
    checks.append((
        "single /models storage method (no named volume)",
        "llama-cpp-models" not in (svc.get("volumes") or [])
        and "llama-cpp-models" not in (cfg.get("volumes") or {}),
        "",
    ))

    # The VM exposes ~4.8 GiB; a limit above it can never be admitted.
    def _mb(value):
        text = str(value or "").strip().lower()
        for suffix, scale in (("gib", 1024), ("mb", 1), ("mib", 1), ("g", 1024), ("m", 1)):
            if text.endswith(suffix):
                return float(text[: -len(suffix)]) * scale
        if text.isdigit():
            return int(text) / (1024 * 1024)  # docker compose resolves to bytes
        return None

    limit_mb = _mb(svc.get("mem_limit"))
    checks.append((
        "mem_limit within Docker VM memory (<4860m)",
        limit_mb is not None and limit_mb <= 4096,
        f"{svc.get('mem_limit')} = {limit_mb:.0f}m" if limit_mb else str(svc.get("mem_limit")),
    ))

    command = svc.get("command") or []
    joined = " ".join(str(c) for c in command)
    checks.append((
        "explicit first-shard model path",
        "qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf" in joined,
        "",
    ))
    checks.append((
        "single concurrent request (--parallel 1)",
        "--parallel 1" in joined,
        "",
    ))

    deployed = svc.get("deploy", {}).get("resources", {}).get("reservations", {})
    gpu = [d for d in deployed.get("devices", []) if "gpu" in (d.get("capabilities") or [])]
    checks.append(("GPU device reservation", bool(gpu), str(gpu)))

    env = svc.get("environment") or {}
    required = {"LLAMA_CPP_MODEL", "LLAMA_CPP_MODEL_DIGEST"}
    checks.append((
        "required env present",
        required <= set(env),
        str(sorted(required & set(env))),
    ))

    deps = svc.get("depends_on") or {}
    checks.append(("no Ollama dependency", "ollama" not in deps, str(list(deps))))

    hardened = (
        svc.get("read_only") is True
        and "ALL" in (svc.get("cap_drop") or [])
        and any("no-new-privileges" in s for s in (svc.get("security_opt") or []))
    )
    checks.append(("hardened (read-only, cap_drop ALL, no-new-privileges)", hardened, ""))

    ok = True
    for name, passed, detail in checks:
        status = "PASS" if passed else "FAIL"
        ok = ok and passed
        print(f"[{status}] {name}" + (f"  ({detail})" if detail else ""))

    app_env = cfg["services"]["api"].get("environment") or {}
    print("\napi LLAMA_CPP_ENABLED resolved to:",
          repr(app_env.get("LLAMA_CPP_ENABLED")))
    default_ok = str(app_env.get("LLAMA_CPP_ENABLED", "false")).lower() == "false"
    print(f"[{'PASS' if default_ok else 'FAIL'}] llama.cpp disabled by default in compose")
    print(f"\nOVERLAY_OK={ok and default_ok}")
    return 0 if ok and default_ok else 2


if __name__ == "__main__":
    sys.exit(main())
