"""Assert the resolved llama.cpp Compose overlay against the deployment requirements.

Reads `docker compose config` output only - no container is created or started.
"""

import subprocess
import sys

import yaml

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
    out = subprocess.run(CMD, capture_output=True, text=True, check=True).stdout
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
    volume_name = str((models or {}).get("source") or "")
    # Compose names a top-level volume either by its key or by an explicit `name:`.
    # The provisioning scripts address the volume by its real Docker name, so the
    # resolved name must be the explicitly pinned one, never a project-prefixed
    # duplicate like oju-video-forge_llama-cpp-models.
    resolved_volume = (cfg.get("volumes") or {}).get(volume_name) or {}
    resolved_name = str(resolved_volume.get("name") or volume_name)
    checks.append((
        "read-only named model volume at /models",
        bool(models)
        and models.get("type") == "volume"
        and models.get("read_only") is True
        and resolved_name == "oju-llama-cpp-models",
        f"{volume_name} -> {resolved_name}",
    ))
    # Exactly one storage method on /models: no bind mount shadowing the volume.
    checks.append((
        "single /models storage method (no bind mount)",
        bool(models) and models.get("type") == "volume",
        str(models.get("type") if models else None),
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
    env = svc.get("environment") or {}
    env_model = str(env.get("LLAMA_CPP_MODEL") or "")
    checks.append((
        "explicit first-shard model path under the volume",
        "/models/qwen2.5-7B-Instruct-GGUF/qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf"
        in joined,
        "",
    ))
    checks.append((
        "single concurrent request (--parallel 1)",
        "--parallel 1" in joined,
        "",
    ))
    # The served model id must equal the identity the application validates against
    # LLAMA_CPP_MODEL. An alias is a name only and never replaces the artifact digest.
    checks.append((
        "explicit --alias matching LLAMA_CPP_MODEL",
        "--alias" in command
        and command[command.index("--alias") + 1] == env_model,
        command[command.index("--alias") + 1] if "--alias" in command else "missing",
    ))

    # Readiness must come from the serving API, not from probing the binary.
    health = svc.get("healthcheck") or {}
    test = [str(part) for part in (health.get("test") or [])]
    checks.append((
        "healthcheck probes the serving API",
        bool(test)
        and not any("llama-server" in part for part in test)
        and any("/health" in part for part in test)
        and any(part.startswith("http://127.0.0.1:8080") for part in test),
        " ".join(test),
    ))
    checks.append((
        "healthcheck start_period covers model load",
        str(health.get("start_period", "")) in {"3m0s", "180s"},
        str(health.get("start_period")),
    ))

    deployed = svc.get("deploy", {}).get("resources", {}).get("reservations", {})
    gpu = [d for d in deployed.get("devices", []) if "gpu" in (d.get("capabilities") or [])]
    checks.append(("GPU device reservation", bool(gpu), str(gpu)))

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
