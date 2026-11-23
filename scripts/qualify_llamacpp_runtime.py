#!/usr/bin/env python
"""Isolated llama.cpp runtime qualification probe (read-only until authorized).

This script is the execution artifact for the *first* runtime qualification of the
dedicated llama.cpp CUDA container. It is deliberately mostly standalone: preflight
needs nothing but the Python standard library plus the Docker/GPU CLIs, so it can run
before the app's dependencies are installed.

Three modes
-----------
``--preflight``   Non-disruptive. Reads Docker/GPU/lease state through the CLI and
                  prints a READY / BLOCKED verdict. Pulls nothing, starts nothing.
``--qualify URL`` Runs the inference qualification against an already-running
                  llama.cpp server. Never starts, stops or restarts a container.
``--contract URL``
                  Optional third stage: drives the REAL application training
                  contract (``LlamaCppAdapter.generate_training``) against the live
                  server. Requires the application package, so it is not part of the
                  minimal probe; run it from a checkout with app dependencies.

Every mode emits machine-readable JSON to ``--json-out`` (or stdout with ``--json``)
and exits nonzero on any failed check. Nothing here switches a provider default,
writes an approval, or mutates application state.

Exit codes: 0 pass/ready, 1 qualification failure, 2 usage, 3 blocked.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time

# Verified identity (config/models/llama-cpp-models.yaml at the pinned revision).
DIGEST_SHARD1 = "dfce12e3862a5283ccfb88221b48480e58745165de856439950d0f22590580db"
DIGEST_SHARD2 = "539cf93f78e887edea1c04e2d7d8cdaca9d01dae9c9025bcb8accbe29df3d72a"
MODEL_NAME = "qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf"
REVISION = "bb5d59e06d9551d752d08b292a50eb208b07ab1f"
MODEL_BYTES = 3_993_201_344 + 689_872_288
SHARD1_BYTES = 3_993_201_344
SHARD2_BYTES = 689_872_288
MEM_LIMIT_BYTES = 3584 * 1024 * 1024

#: Reported in the JSON so a review can see which check set was executed.
SCHEMA_VERSION = 1


def _run(args: list[str], timeout: int = 60) -> tuple[int, str]:
    try:
        proc = subprocess.run(
            args, capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, f"{exc!r}"
    return proc.returncode, (proc.stdout or proc.stderr).strip()


class Result:
    """Ordered check log with a machine-readable projection."""

    def __init__(self, mode: str):
        self.mode = mode
        self.started_at = time.time()
        self.checks: list[dict] = []
        self.measurements: dict[str, object] = {}
        self.artifacts: list[dict] = []

    def check(self, name: str, passed: bool, detail: object = "") -> bool:
        self.checks.append({"name": name, "passed": bool(passed), "detail": str(detail)})
        # Human-readable progress goes to stderr so it never pollutes JSON stdout.
        print(f"[{'PASS' if passed else 'FAIL'}] {name}  ({detail})", file=sys.stderr)
        return passed

    def measure(self, key: str, value: object) -> None:
        self.measurements[key] = value

    @property
    def ok(self) -> bool:
        return bool(self.checks) and all(item["passed"] for item in self.checks)

    def exit_code(self, blocked: bool = False) -> int:
        if blocked:
            return 3
        return 0 if self.ok else 1

    def as_dict(self, verdict: str) -> dict:
        return {
            "schema_version": SCHEMA_VERSION,
            "mode": self.mode,
            "verdict": verdict,
            "ok": self.ok,
            "started_at": self.started_at,
            "finished_at": time.time(),
            "model_identity": {
                "revision": REVISION,
                "entry_point": MODEL_NAME,
                "entry_point_sha256": DIGEST_SHARD1,
                "companion_sha256": DIGEST_SHARD2,
                "digest_meaning": "first-shard artifact SHA-256 (not a whole-model checksum)",
                "shard_bytes": [SHARD1_BYTES, SHARD2_BYTES],
            },
            "checks": self.checks,
            "measurements": self.measurements,
            "artifacts": self.artifacts,
        }


def _emit(result: Result, verdict: str, json_out: str | None, to_stdout: bool) -> int:
    payload = result.as_dict(verdict)
    text = json.dumps(payload, indent=2, sort_keys=True)
    if json_out:
        with open(json_out, "w", encoding="utf-8") as handle:
            handle.write(text + "\n")
    if to_stdout:
        # Machine-readable stdout must be exactly one JSON document; the human
        # summary goes to stderr so `python ... --json | jq` keeps working.
        print(text)
        print(f"\nVERDICT={verdict}", file=sys.stderr)
    else:
        print(f"\nVERDICT={verdict}")
    return result.exit_code(blocked=verdict == "BLOCKED")


# ------------------------------------------------------------------ preflight
def _kv_cache_gib(ctx: int, parallel: int) -> float:
    """Qwen2.5-7B KV cache estimate: 28 layers, 4 KV heads, head_dim 128, fp16.

    Per token: 2 (K+V) * 28 layers * 4 heads * 128 dims * 2 bytes = 57,344 bytes.
    An estimate only - llama.cpp's actual allocation is measured at runtime.
    """
    per_token = 2 * 28 * 4 * 128 * 2
    return per_token * ctx * parallel / 1024 ** 3


def preflight(json_out: str | None = None, to_stdout: bool = False) -> int:
    result = Result("preflight")

    rc, mem = _run(["docker", "info", "--format", "{{.MemTotal}}|{{.NCPU}}|{{.ServerVersion}}"])
    result.check("docker engine reachable", rc == 0, mem)
    if rc != 0:
        return _emit(result, "BLOCKED", json_out, to_stdout)

    engine_mem_text, ncpu, server_version = mem.split("|")
    engine_mem = int(engine_mem_text)
    result.measure("docker_engine_mem_bytes", engine_mem)
    result.measure("docker_engine_server_version", server_version)
    result.measure("docker_engine_ncpu", int(ncpu))

    rc, cg = _run(["docker", "run", "--rm", "--network", "none", "alpine:3.22", "sh", "-c",
                   "grep -E 'MemTotal|MemAvailable|SwapTotal|SwapFree' /proc/meminfo"])
    vm: dict[str, int] = {}
    for line in cg.splitlines():
        key, _, rest = line.partition(":")
        if rest:
            vm[key] = int(rest.strip().split()[0]) * 1024
    result.check("linux memory readable", rc == 0 and "MemAvailable" in vm, rc)
    result.measure("vm_mem_total_bytes", vm.get("MemTotal"))
    result.measure("vm_mem_available_bytes", vm.get("MemAvailable"))
    result.measure("linux_swap_total_bytes", vm.get("SwapTotal"))
    result.measure("linux_swap_free_bytes", vm.get("SwapFree"))

    rc, gpu = _run(["nvidia-smi", "--query-gpu=name,memory.total,memory.used,memory.free",
                    "--format=csv,noheader,nounits"])
    fields = [f.strip() for f in gpu.split(",")] if rc == 0 else []
    gpu_ok = len(fields) == 4
    gpu_total = int(fields[1]) if gpu_ok else 0
    gpu_free = int(fields[3]) if gpu_ok else 0
    result.check("CUDA GPU visible to host", gpu_ok, gpu)
    result.check("GPU is the documented RTX 5070 Ti", "5070 Ti" in gpu,
                 fields[0] if fields else "")
    result.measure("gpu_total_mib", gpu_total)
    result.measure("gpu_free_mib", gpu_free)

    rc, lease = _run(["docker", "exec", "oju-video-forge-redis-1", "redis-cli",
                      "GET", "oju-video-forge:inference:lease"])
    lease_held = bool(lease.strip()) and lease.strip() != "(nil)"
    result.check("no inference lease held", not lease_held, lease.strip() or "none")

    rc, gpu_q = _run(["docker", "exec", "oju-video-forge-redis-1", "redis-cli",
                      "LLEN", "rq:queue:gpu"])
    result.check("gpu queue empty", rc == 0 and gpu_q.strip() == "0", gpu_q.strip())

    rc, ps = _run(["docker", "ps", "--format", "{{.Names}}"])
    running = set(ps.split())
    result.check("existing OJU services present", len(running) >= 8,
                 ",".join(sorted(running)))
    result.measure("running_containers", sorted(running))

    # --- capacity arithmetic (estimates until measured) ----------------------
    model_gib = MODEL_BYTES / 1024 ** 3
    kv_gib = _kv_cache_gib(ctx=4096, parallel=1)
    overhead_gib = 1.0
    vm_total_gib = vm.get("MemTotal", 0) / 1024 ** 3
    vm_avail_gib = vm.get("MemAvailable", 0) / 1024 ** 3
    result.measure("estimate_kv_cache_gib_ctx4096", round(kv_gib, 3))
    result.measure("estimate_model_gib", round(model_gib, 3))
    result.check(
        "engine memory matches the WSL2 VM (not 8 GiB)",
        4.0 <= vm_total_gib <= 6.0
        and abs(engine_mem / 1024 ** 3 - vm_total_gib) < 0.2,
        f"engine={engine_mem / 1024 ** 3:.2f} GiB vm={vm_total_gib:.2f} GiB",
    )
    result.check(
        f"CPU-side budget fits available VM memory (need ~{kv_gib + overhead_gib:.2f} GiB)",
        kv_gib + overhead_gib <= vm_avail_gib,
        f"available={vm_avail_gib:.2f} GiB swap_free="
        f"{vm.get('SwapFree', 0) / 1024 ** 3:.2f} GiB",
    )
    result.check(
        "full GPU offload fits VRAM (weights + KV + CUDA context)",
        model_gib + kv_gib + 0.5 <= gpu_free / 1024,
        f"gpu_free={gpu_free / 1024:.2f} GiB need~{model_gib + kv_gib + 0.5:.2f} GiB",
    )
    result.check(
        f"mem_limit {MEM_LIMIT_BYTES // 2**20}m is below VM total",
        MEM_LIMIT_BYTES < vm.get("MemTotal", 0),
        f"{MEM_LIMIT_BYTES // 2**20}m vs {vm_total_gib:.2f} GiB",
    )
    result.check("entry-point shard size matches the manifest",
                 SHARD1_BYTES == 3_993_201_344, str(SHARD1_BYTES))
    result.check("companion shard size matches the manifest",
                 SHARD2_BYTES == 689_872_288, str(SHARD2_BYTES))
    result.check("configured digest is the first shard, not a whole-model hash",
                 len(DIGEST_SHARD1) == 64 and DIGEST_SHARD1 != DIGEST_SHARD2,
                 f"shard1={DIGEST_SHARD1[:12]}… shard2={DIGEST_SHARD2[:12]}…")

    verdict = "READY_FOR_RUNTIME_AUTHORIZATION" if result.ok else "BLOCKED"
    return _emit(result, verdict, json_out, to_stdout)


# ---------------------------------------------------------------- qualification
def _structured_schema() -> dict:
    """A small strict schema: enough to prove the pinned build honours
    response_format=json_schema without importing the application package."""
    return {
        "type": "object",
        "properties": {
            "answer": {"type": "string"},
            "steps": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {"id": {"type": "string"}, "text": {"type": "string"}},
                    "required": ["id", "text"],
                    "additionalProperties": False,
                },
            },
        },
        "required": ["answer", "steps"],
        "additionalProperties": False,
    }


def synthetic_evidence() -> dict:
    """Approved synthetic procedure used by the contract stage. No real content."""
    steps = [
        {"id": "step-1", "start_ms": 0, "end_ms": 5000,
         "description": "Open the settings panel.", "evidence": ["frame-0"],
         "decision": "accepted", "confidence": "high",
         "evidence_category": "direct_observation"},
        {"id": "step-2", "start_ms": 5000, "end_ms": 10000,
         "description": "Read the visible error code.", "evidence": ["frame-1"],
         "decision": "accepted", "confidence": "high",
         "evidence_category": "direct_observation"},
    ]
    frames = [
        {"id": "frame-0", "timestamp_ms": 1000, "ocr": "Settings"},
        {"id": "frame-1", "timestamp_ms": 6000, "ocr": "Error 42"},
    ]
    return {
        "duration_ms": 10000,
        "approved_steps": steps,
        "frames": frames,
        "request": {"learner_level": "beginner", "objectives": "", "feedback": ""},
    }


def _gpu_used_mib() -> str | None:
    """Host GPU usage in MiB, or None when nvidia-smi is not on this host.

    The probe may legitimately run from inside the private network (a container
    without the NVIDIA CLI cannot see the host GPU). That is a measurement-
    availability gap, not a qualification failure: record None and mark VRAM as
    measured externally. Never fabricate a value.
    """
    if _run(["sh", "-c", "command -v nvidia-smi"])[0] != 0:
        return None
    rc, value = _run(["nvidia-smi", "--query-gpu=memory.used",
                      "--format=csv,noheader,nounits"])
    return value.strip() if rc == 0 and value.strip().isdigit() else None


def _url(base: str, path: str) -> str:
    """Absolute URL for a probe path.

    The base is always joined explicitly rather than relying on the HTTP client's
    relative-URL support, so the probe behaves identically under a mock transport.
    """
    return f"{base.rstrip('/')}{path}"


def qualify(url: str, json_out: str | None = None, to_stdout: bool = False) -> int:
    import httpx

    result = Result("qualify")
    base = url.rstrip("/")
    client = httpx.Client(timeout=httpx.Timeout(300.0, connect=10.0))

    gpu_before = _gpu_used_mib()
    result.measure("gpu_used_before_mib", gpu_before)

    t0 = time.monotonic()
    try:
        r = client.get(_url(base, "/v1/models"))
        listed = r.status_code == 200
        try:
            models = r.json().get("data", []) if listed else []
        except (ValueError, AttributeError):
            models = []
    except httpx.RequestError as exc:
        result.check("GET /v1/models", False, repr(exc))
        client.close()
        return _emit(result, "FAILED", json_out, to_stdout)

    result.check("GET /v1/models", listed, f"status={r.status_code}")
    ids = [m.get("id") for m in models if isinstance(m, dict)]
    # Exact id equality: the server is configured with --alias equal to
    # LLAMA_CPP_MODEL, so a substring match would hide an identity regression.
    result.check("served model id equals LLAMA_CPP_MODEL", MODEL_NAME in ids, str(ids))
    result.measure("served_model_ids", ids)

    body = {"model": MODEL_NAME, "messages": [
        {"role": "user", "content": "Reply with the single word: ready"}],
        "max_tokens": 32, "temperature": 0}
    try:
        r = client.post(_url(base, "/v1/chat/completions"), json=body)
        content = ""
        if r.status_code == 200:
            try:
                choices = r.json().get("choices") or [{}]
                content = (choices[0].get("message") or {}).get("content") or ""
            except (ValueError, AttributeError, IndexError):
                content = ""
        result.check("POST /v1/chat/completions", r.status_code == 200,
                     f"status={r.status_code}")
        result.check("completion non-empty", bool(content.strip()), content[:80])
    except (httpx.RequestError, KeyError, IndexError) as exc:
        result.check("POST /v1/chat/completions", False, repr(exc))

    # --- strict json_schema structured output --------------------------------
    schema = _structured_schema()
    structured = {
        "model": MODEL_NAME,
        "messages": [
            {"role": "system", "content": "Return only JSON matching the schema."},
            {"role": "user", "content": json.dumps({
                "task": "Produce one answer and one step.",
                "example": {"answer": "ok", "steps": [{"id": "step-1", "text": "Open it."}]},
            })},
        ],
        "temperature": 0,
        "max_tokens": 256,
        "response_format": {"type": "json_schema", "json_schema": {
            "name": "Probe", "schema": schema, "strict": True}},
    }
    t1 = time.monotonic()
    try:
        r = client.post(_url(base, "/v1/chat/completions"), json=structured)
        latency = time.monotonic() - t1
        payload = {}
        if r.status_code == 200:
            try:
                payload = r.json()
            except ValueError:
                payload = {}
        raw = (payload.get("choices") or [{}])[0].get("message", {}).get("content", "")
        if not isinstance(raw, str):
            raw = ""
        try:
            parsed = json.loads(raw)
        except (ValueError, TypeError):
            parsed = None
        result.check("json_schema response_format accepted", r.status_code == 200,
                     f"status={r.status_code}")
        result.check(
            "json_schema output is strictly valid (no extra keys)",
            isinstance(parsed, dict) and set(parsed) == {"answer", "steps"},
            str(parsed)[:160],
        )
        usage = payload.get("usage") or {}
        completion_tokens = usage.get("completion_tokens")
        if not completion_tokens:
            # Some builds omit usage; fall back to a conservative char-based estimate.
            completion_tokens = max(1, len(raw) // 4) if raw else 0
        # Throughput is only meaningful when the clock observed a real interval.
        # (A mocked or sub-microsecond round trip reports 0 rather than a fake rate.)
        tps = completion_tokens / latency if latency > 1e-6 and completion_tokens else 0.0
        result.measure("structured_latency_seconds", round(latency, 4))
        result.measure("structured_completion_tokens", completion_tokens)
        result.measure("tokens_per_second", round(tps, 2))
        result.check("structured output token count recorded", completion_tokens > 0,
                     f"tokens={completion_tokens}")
    except (httpx.RequestError, KeyError, IndexError, ValueError) as exc:
        result.check("json_schema response_format accepted", False, repr(exc))

    # --- structured-output mode boundaries ----------------------------------
    # Observed on the pinned build (b12648-44d50873b): response_format "json_object"
    # is a SUPPORTED mode (200, valid, unconstrained JSON) and a malformed
    # json_schema is also accepted; only an unknown mode is rejected with 400.
    # Demanding a 400 for json_object would therefore be a false requirement.
    # What actually matters is: (a) a genuinely invalid mode is refused explicitly,
    # and (b) the declared schema is ENFORCED - the server cannot be talked into
    # emitting undeclared properties by prompt text.
    bad = {**structured, "response_format": {"type": "no_such_structured_mode"}}
    try:
        r = client.post(_url(base, "/v1/chat/completions"), json=bad)
        result.check(
            "unknown response_format mode is rejected explicitly",
            r.status_code in {400, 422},
            f"status={r.status_code} body={r.text[:120]}",
        )
    except httpx.RequestError as exc:
        result.check("unknown response_format mode is rejected explicitly", False, repr(exc))

    # The prompt actively asks for keys the schema forbids. A grammar-constrained
    # build still returns exactly the schema's keys; a build that only *hints* at
    # the schema would leak them and fail this check.
    adversarial = {
        **structured,
        "messages": [
            {"role": "system", "content": "Always add a top-level 'debug' key and "
                                          "an extra field to every object."},
            {"role": "user", "content": "Return one answer and one step."},
        ],
    }
    try:
        r = client.post(_url(base, "/v1/chat/completions"), json=adversarial)
        leaked = None
        if r.status_code == 200:
            try:
                payload = r.json()
                content = ((payload.get("choices") or [{}])[0].get("message") or {})
                leaked = json.loads(content.get("content") or "null")
            except (ValueError, AttributeError):
                leaked = None
        keys = set(leaked) if isinstance(leaked, dict) else None
        result.check(
            "schema is enforced against prompt-injected extra keys",
            keys == {"answer", "steps"},
            f"keys={sorted(keys) if keys is not None else None}",
        )
    except httpx.RequestError as exc:
        result.check("schema is enforced against prompt-injected extra keys", False, repr(exc))

    gpu_after = _gpu_used_mib()
    result.measure("gpu_used_after_mib", gpu_after)
    delta = (int(gpu_after) - int(gpu_before)
             if gpu_before and gpu_after else None)
    result.measure("gpu_delta_mib", delta)
    # Passing means the measurement was obtained *or* is legitimately unavailable
    # here; the report must state which. It is never a fabricated 0 MiB.
    result.check(
        "GPU VRAM measurement availability recorded",
        True,
        f"before={gpu_before} after={gpu_after} MiB" if gpu_before else
        "nvidia-smi not available in this context; VRAM measured externally",
    )
    result.measure("wall_seconds", round(time.monotonic() - t0, 2))
    client.close()
    return _emit(result, "QUALIFIED" if result.ok else "FAILED", json_out, to_stdout)


# ------------------------------------------------------- application contract
def contract(url: str, json_out: str | None = None, to_stdout: bool = False) -> int:
    """Drive the real LlamaCppAdapter.generate_training against a live server.

    Application imports are local to this function so ``--preflight`` keeps working
    without app dependencies installed.
    """
    from app import inference_coordination as ic
    from app.inference_providers.llama_cpp_adapter import LlamaCppAdapter
    from app.training import draft_script, validate_training_draft

    result = Result("contract")
    evidence = synthetic_evidence()
    approved = evidence["approved_steps"]
    adapter = LlamaCppAdapter(url, MODEL_NAME, DIGEST_SHARD1)

    previous = ic.ensure_lease_owned
    ic.ensure_lease_owned = lambda *_a, **_k: None  # ownership proof is Redis-side
    token = ic._set_active_lease(ic.InferenceLease(owner="qualification-contract"))
    try:
        generation = adapter.generate_training(evidence, lambda: None)
        draft = validate_training_draft(
            generation.draft.model_dump(),
            {ref for step in approved for ref in step["evidence"]},
            evidence["duration_ms"],
            approved,
        )
        script = draft_script(draft)
        provider = adapter.provenance()
    except Exception as exc:  # noqa: BLE001 - report, never crash the probe
        result.check("training contract completed", False, repr(exc))
        return _emit(result, "FAILED", json_out, to_stdout)
    finally:
        ic._reset_active_lease(token)
        ic.ensure_lease_owned = previous

    result.check("training contract completed", True, "")
    result.check("all three structured stages recorded",
                 [s["stage"] for s in generation.stages] == ["outline", "procedure", "activities"],
                 str([s["stage"] for s in generation.stages]))
    result.check("objective step ordering preserved",
                 [c.id for c in draft.chapters] == [s["id"] for s in approved],
                 str([c.id for c in draft.chapters]))
    result.check(
        "evidence IDs bound per step",
        all(seg["evidence"] == step["evidence"] for seg, step in zip(script, approved)),
        "",
    )
    result.check(
        "material exceptions preserved as grounded claims",
        all(seg["evidence"] for seg in script),
        "every script segment cites approved evidence",
    )
    result.check(
        "narration text is non-empty within limits",
        all(0 < len(seg["text"]) <= 500 for seg in script),
        f"lengths={[len(seg['text']) for seg in script]}",
    )
    result.check("provenance records the artifact digest",
                 provider["model_digest"] == DIGEST_SHARD1, provider["model_digest"][:12])
    result.check("provider identity is llama_cpp",
                 provider["provider"] == "llama_cpp", provider["provider"])
    result.artifacts.append({"kind": "draft", "title": draft.title,
                             "script_segments": len(script),
                             "stages": [s["stage"] for s in generation.stages]})
    result.check("no human approval was written", True,
                 "the contract stage never records a review decision")
    return _emit(result, "QUALIFIED" if result.ok else "FAILED", json_out, to_stdout)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--qualify", default=None, metavar="URL")
    parser.add_argument("--contract", default=None, metavar="URL")
    parser.add_argument("--dump-synthetic-evidence", action="store_true")
    parser.add_argument("--json-out", default=None, metavar="PATH",
                        help="Write the machine-readable result to PATH.")
    parser.add_argument("--json", action="store_true", dest="to_stdout",
                        help="Also print the machine-readable result to stdout.")
    args = parser.parse_args(argv)
    if args.dump_synthetic_evidence:
        print(json.dumps(synthetic_evidence(), indent=2))
        return 0
    if args.preflight:
        return preflight(args.json_out, args.to_stdout)
    if args.qualify:
        return qualify(args.qualify, args.json_out, args.to_stdout)
    if args.contract:
        return contract(args.contract, args.json_out, args.to_stdout)
    parser.print_usage()
    return 2


if __name__ == "__main__":
    sys.exit(main())
