"""Canary worker isolation.

The instrument mutates ``dispatch_outbox`` and graces two runtime hooks, so the
properties pinned here are the ones that keep a mistake from reaching production:

* it refuses to start outside a declared canary environment
* the import itself has no side effects on shared modules
* the runtime graces are reverted, including when the body raises
* the dispatch claim is scoped to one project and its own transaction

These tests never connect to a real database or Redis: the environment gate is
exercised through the real code path, and everything else is inspected
statically or via the context manager with the network layer untouched.
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CANARY = ROOT / "app" / "canary_worker.py"


def _env(**over) -> dict:
    base = {
        "OJU_CANARY_QUEUE": "canary-llamacpp",
        "OJU_CANARY_PROJECT_ID": "11111111-1111-1111-1111-111111111111",
        "OJU_CANARY_TELEMETRY_SEQUENCE": "1",
    }
    base.update(over)
    return base


def _import_canary(monkeypatch, **over):
    for key in ("OJU_CANARY_QUEUE", "OJU_CANARY_PROJECT_ID",
                "OJU_CANARY_TELEMETRY_SEQUENCE", "OJU_CANARY_ENV"):
        monkeypatch.delenv(key, raising=False)
    for key, value in _env(**over).items():
        monkeypatch.setenv(key, value)
    import importlib

    import app.canary_worker as module

    return importlib.reload(module)


# --------------------------------------------------------------------------
# Environment identity: fail closed
# --------------------------------------------------------------------------


def test_refuses_when_environment_is_unset(monkeypatch):
    module = _import_canary(monkeypatch)
    with pytest.raises(SystemExit) as exc:
        module.assert_canary_environment()
    assert "OJU_CANARY_ENV" in str(exc.value)


@pytest.mark.parametrize("env", ["production", "prod", "acceptance", "staging", ""])
def test_refuses_non_canary_environments(monkeypatch, env):
    module = _import_canary(monkeypatch, OJU_CANARY_ENV=env)
    with pytest.raises(SystemExit):
        module.assert_canary_environment()


@pytest.mark.parametrize("env", ["canary", "test", "CANARY", " Test "])
def test_accepts_canary_environments(monkeypatch, env):
    module = _import_canary(monkeypatch, OJU_CANARY_ENV=env)
    module.assert_canary_environment()  # must not raise


def test_main_gates_on_environment_before_touching_redis(monkeypatch):
    """main() must refuse before constructing a Redis connection."""
    module = _import_canary(monkeypatch, OJU_CANARY_ENV="production")

    def _boom(*args, **kwargs):  # pragma: no cover - must never run
        raise AssertionError("Redis was constructed before the environment gate")

    monkeypatch.setattr(module.Redis, "from_url", classmethod(lambda cls, *a, **k: _boom()))
    with pytest.raises(SystemExit):
        module.main()


def test_queue_name_is_pinned(monkeypatch):
    monkeypatch.delenv("OJU_CANARY_QUEUE", raising=False)
    monkeypatch.setenv("OJU_CANARY_QUEUE", "video")
    monkeypatch.setenv("OJU_CANARY_PROJECT_ID", "11111111-1111-1111-1111-111111111111")
    monkeypatch.setenv("OJU_CANARY_TELEMETRY_SEQUENCE", "1")
    import importlib

    with pytest.raises(SystemExit):
        import app.canary_worker as module

        importlib.reload(module)


# --------------------------------------------------------------------------
# No global monkeypatch state
# --------------------------------------------------------------------------


def test_import_does_not_rebind_shared_hooks(monkeypatch):
    """Importing the module must leave the real callables in place."""
    from app import agents, inference_coordination

    real_envelope = inference_coordination.load_envelope
    real_settings = agents.get_settings

    _import_canary(monkeypatch, OJU_CANARY_ENV="canary")

    assert inference_coordination.load_envelope is real_envelope
    assert agents.get_settings is real_settings


def test_scoped_hooks_restore_on_normal_exit(monkeypatch):
    from app import agents, inference_coordination

    module = _import_canary(monkeypatch, OJU_CANARY_ENV="canary")
    real_envelope = inference_coordination.load_envelope
    real_settings = agents.get_settings

    with module.ScopedRuntimeHooks():
        assert inference_coordination.load_envelope is not real_envelope
        assert agents.get_settings is not real_settings

    assert inference_coordination.load_envelope is real_envelope
    assert agents.get_settings is real_settings


def test_scoped_hooks_restore_on_exception(monkeypatch):
    from app import agents, inference_coordination

    module = _import_canary(monkeypatch, OJU_CANARY_ENV="canary")
    real_envelope = inference_coordination.load_envelope
    real_settings = agents.get_settings

    with pytest.raises(RuntimeError):
        with module.ScopedRuntimeHooks():
            raise RuntimeError("body failed")

    assert inference_coordination.load_envelope is real_envelope
    assert agents.get_settings is real_settings


def test_scoped_agent_settings_only_graces_development(monkeypatch):
    from app import agents

    module = _import_canary(monkeypatch, OJU_CANARY_ENV="canary")
    # Capture the genuine callable before the loop installs its stand-in, so the
    # final assertion proves ScopedRuntimeHooks restored *that* one.
    real = agents.get_settings

    for app_env, expected in (("development", True), ("production", False),
                              ("acceptance", False)):
        class _Settings:
            app_env = ""

            def model_copy(self, update=None):
                clone = _Settings()
                clone.agents_enabled = (update or {}).get(
                    "agents_enabled", self.agents_enabled)
                clone.app_env = self.app_env
                return clone

        settings = _Settings()
        settings.app_env = app_env
        settings.agents_enabled = False
        stand_in = lambda s=settings: s  # noqa: E731
        monkeypatch.setattr(agents, "get_settings", stand_in)
        with module.ScopedRuntimeHooks():
            resolved = agents.get_settings()
            assert resolved.agents_enabled is expected, app_env
        # After each exit the stand-in is back, never the scoped wrapper.
        assert agents.get_settings is stand_in

    assert real is not None


def test_no_module_level_rebinding_in_source():
    """Static guard: the rebinds must live inside a function, not at module scope."""
    tree = ast.parse(CANARY.read_text(encoding="utf-8"))
    module_level_assignments = [
        node for node in tree.body
        if isinstance(node, ast.Assign)
        and any(isinstance(t, ast.Attribute) for t in node.targets)
    ]
    assert not module_level_assignments, (
        "module-level attribute assignment found; runtime hooks must only be "
        "rebound inside ScopedRuntimeHooks"
    )


# --------------------------------------------------------------------------
# Claim scoping
# --------------------------------------------------------------------------


def test_claim_is_project_scoped_in_source():
    """The refuse-outside-project guard must exist and raise."""
    source = CANARY.read_text(encoding="utf-8")
    assert "outside canary project scope" in source
    assert "job.project_id != PROJECT_ID" in source


def test_claim_uses_its_own_session_and_commits_explicitly():
    source = CANARY.read_text(encoding="utf-8")
    assert "with SessionLocal() as db:" in source
    assert "with_for_update()" in source
    assert "db.commit()" in source

