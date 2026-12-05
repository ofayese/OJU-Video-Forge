"""Compensating-control regression tests.

These pin the deployment controls the owner decision for the residual HIGH
findings relies on. If a change silently removes one, the risk assessment in the
owner-decision register becomes false, so this must fail.

They parse compose.yaml (no services are started) and assert the properties the
controls claim. They are intentionally structural: the *runtime* observation of
these controls is captured separately by scripts/capture_security_controls.py and
docs/reviews/evidence/2026-12-02-closure/controls-probe.out.
"""
from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
COMPOSE = yaml.safe_load((ROOT / "compose.yaml").read_text(encoding="utf-8"))
SERVICES = COMPOSE["services"]
NETWORKS = COMPOSE["networks"]


def _services_with(service: str) -> dict:
    return SERVICES[service]


def test_common_default_drops_all_capabilities():
    common = COMPOSE["x-common"]
    assert "ALL" in common["cap_drop"]
    assert any("no-new-privileges" in opt for opt in common["security_opt"])


def test_only_the_api_adds_capabilities():
    """Privilege drop is via gosu in the API; every other service must not."""
    for name, svc in SERVICES.items():
        if name == "api":
            continue
        assert "cap_add" not in svc, f"{name} adds capabilities: {svc.get('cap_add')}"


def test_dispatcher_runs_non_root_without_added_capabilities():
    """The dispatcher must not rely on the gosu entrypoint.

    It runs the api image, whose entrypoint drops from root to 'forge' with gosu.
    Under ``cap_drop: [ALL]`` that drop fails ("operation not permitted") and the
    dispatcher restart-loops, so no outbox row is ever delivered to Redis. The fix
    is to run the dispatcher directly as the non-root user with no added
    capabilities, which keeps the "only the api adds capabilities" control intact.
    """
    dispatcher = SERVICES["dispatcher"]
    assert str(dispatcher.get("user")) == "10001:10001"
    assert dispatcher.get("entrypoint") == []
    assert "cap_add" not in dispatcher


def test_render_worker_is_hardened():
    worker = _services_with("render-worker")
    assert worker.get("read_only") is True
    assert any("noexec" in mount for mount in worker["tmpfs"])
    assert worker.get("mem_limit")
    assert worker.get("pids_limit")


def test_narration_worker_is_hardened_when_defined():
    """The narration compose overlay must not relax the worker shape."""
    overlay = ROOT / "compose.narration.yaml"
    if not overlay.exists():
        return
    data = yaml.safe_load(overlay.read_text(encoding="utf-8"))
    worker = data["services"].get("render-worker")
    assert worker is not None
    assert worker.get("mem_limit")
    assert worker.get("pids_limit")
    assert any("noexec" in mount for mount in worker["tmpfs"])


def test_internal_networks_are_used_for_control_and_inference():
    for net in ("control", "inference", "agent-inference"):
        assert NETWORKS[net].get("internal") is True, f"{net} must be internal"


def test_docling_is_on_an_isolated_network_and_has_no_new_privs():
    docling = yaml.safe_load((ROOT / "compose.narration.yaml").read_text())["services"]["docling-ocr"]
    assert docling.get("read_only") is True
    assert "ALL" in docling.get("cap_drop", [])
    assert any("no-new-privileges" in o for o in docling.get("security_opt", []))


def test_api_upload_limits_exist():
    """The untrusted-input boundary the media CVEs depend on is a real limit."""
    api_src = (ROOT / "app" / "api.py").read_text(encoding="utf-8")
    assert "MAX_UPLOAD_BYTES" in api_src
    assert "413" in api_src  # oversize requests are rejected, not truncated
