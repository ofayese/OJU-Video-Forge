import hashlib
import json
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from app import worker
from app.comfyui import RetrievedOutput, Submission
from app.config import Settings


def generation_spec(**changes):
    spec = {
        "prompt": "a synthetic test prompt",
        "negative_prompt": "",
        "seed": 42,
        "width": 512,
        "height": 288,
        "frames": 33,
        "fps": 16,
    }
    spec.update(changes)
    return spec


class FakeLock:
    def __init__(self):
        self.acquired = False
        self.released = False
        self.acquire_calls = []

    def acquire(self, *, blocking, blocking_timeout=None):
        assert blocking is True
        self.acquire_calls.append(blocking_timeout)
        self.acquired = True
        return True

    def release(self):
        self.released = True


class FakeRedis:
    def __init__(self):
        self.lock_value = FakeLock()
        self.closed = False

    def lock(self, name, *, timeout):
        assert name == worker.GPU_LOCK_NAME
        assert timeout == worker.GPU_LOCK_SECONDS
        return self.lock_value

    def close(self):
        self.closed = True


class FakeAdapter:
    def __init__(self, _url, _registry, output_dir, **_kwargs):
        self.output_dir = output_dir
        self.submitted_inputs = None

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        pass

    def submit(self, workflow_id, inputs):
        assert workflow_id == "wan22_t2v"
        self.submitted_inputs = inputs
        return Submission("prompt-1", workflow_id, "a" * 64)

    def wait_for_completion(self, prompt_id, *, timeout, on_poll=None):
        assert prompt_id == "prompt-1"
        assert timeout == worker.GPU_WAIT_SECONDS
        # The worker passes its job heartbeat so a slow GPU run keeps its liveness
        # signal; mirror one poll iteration so the contract is exercised.
        if on_poll is not None:
            on_poll()

    def retrieve_outputs(self, _submission):
        output_path = self.output_dir / "output.mp4"
        output_path.write_bytes(b"synthetic MP4")
        probe = {
            "format": {
                "format_name": "mov,mp4,m4a,3gp,3g2,mj2",
                "duration": str(33 / 16),
            },
            "streams": [
                {
                    "codec_type": "video",
                    "width": 512,
                    "height": 288,
                    "codec_name": "h264",
                    "avg_frame_rate": "16/1",
                }
            ],
        }
        return [
            RetrievedOutput(
                local_path=output_path,
                source_filename="output.mp4",
                source_subfolder="",
                size_bytes=output_path.stat().st_size,
                sha256=hashlib.sha256(output_path.read_bytes()).hexdigest(),
                workflow_id="wan22_t2v",
                workflow_sha256="a" * 64,
                prompt_id="prompt-1",
                comfyui_base_url="http://comfyui:8188",
                retrieved_at=datetime.now(UTC),
                media_probe=probe,
            )
        ]


def test_worker_serializes_and_registers_verified_output(monkeypatch, tmp_path):
    graph = {
        "1": {
            "class_type": "TestNode",
            "inputs": {
                name: ("" if name == "positive_prompt" else 0)
                for name in worker.GPU_INPUTS
            },
        }
    }
    workflow_path = tmp_path / "workflow.json"
    workflow_path.write_text(json.dumps(graph), encoding="utf-8")
    mapping = {name: ["1", name] for name in worker.GPU_INPUTS}
    monkeypatch.setattr(worker, "WORKFLOW", workflow_path)
    monkeypatch.setenv("WAN_NODE_MAPPING", json.dumps(mapping))
    monkeypatch.setattr(worker, "get_settings", lambda: Settings(comfyui_enabled=True))

    redis_client = FakeRedis()
    monkeypatch.setattr(worker.Redis, "from_url", lambda _url: redis_client)
    monkeypatch.setattr(worker, "_cancel_requested", lambda _job_id: False)
    adapter_instances = []

    def fake_adapter(*args, **kwargs):
        instance = FakeAdapter(*args, **kwargs)
        adapter_instances.append(instance)
        return instance

    monkeypatch.setattr(worker, "ComfyUIAdapter", fake_adapter)
    job = SimpleNamespace(
        id="job-1",
        project_id="project-1",
        operation="wan22_t2v",
        spec=generation_spec(),
    )
    output_dir = tmp_path / "artifacts" / job.id
    output_dir.mkdir(parents=True)

    artifact = worker._generate_wan22(job, output_dir, "artifact-1")

    assert artifact == "job-1/generated.mp4"
    assert (output_dir / "generated.mp4").read_bytes() == b"synthetic MP4"
    provenance = json.loads((output_dir / "provenance.json").read_text(encoding="utf-8"))
    assert provenance["generation"] == {
        "seed": 42, "width": 512, "height": 288, "frames": 33, "fps": 16,
    }
    assert provenance["prompt_sha256"] == hashlib.sha256(
        b"a synthetic test prompt"
    ).hexdigest()
    assert provenance["output"]["local_filename"] == "generated.mp4"
    assert provenance["model"]["id"] == worker.WAN_MODEL_ID
    assert provenance["model"]["revision"] == worker.WAN_MODEL_REVISION
    assert provenance["workflow"]["version"] == worker.WAN_WORKFLOW_VERSION
    assert provenance["project_id"] == "project-1"
    assert provenance["artifact_id"] == "artifact-1"
    assert provenance["status"] == "verified"
    assert adapter_instances[0].submitted_inputs["positive_prompt"] == "a synthetic test prompt"
    assert adapter_instances[0].submitted_inputs["negative_prompt"] == ""
    assert redis_client.lock_value.acquired and redis_client.lock_value.released
    assert redis_client.closed
    assert not (output_dir / ".comfyui").exists()
    # The lock acquisition loop passes blocking_timeout to acquire() (not lock()).
    assert all(bt is not None for bt in redis_client.lock_value.acquire_calls)


@pytest.mark.parametrize(
    "spec",
    [
        generation_spec(width=True),
        generation_spec(width=513),
        generation_spec(width=272),
        generation_spec(frames=32),
        generation_spec(fps=12),
        generation_spec(prompt=" "),
        generation_spec(negative_prompt="x" * 1001),
    ],
)
def test_worker_rejects_invalid_generation_settings(spec):
    with pytest.raises(ValueError):
        worker._validate_generation_spec(spec)


class CancellingFakeLock:
    """A lock that blocks on acquire and then raises on cancellation."""

    def __init__(self, acquire_delay: float = 0.05):
        self.acquired = False
        self.released = False
        self.acquire_delay = acquire_delay

    def acquire(self, *, blocking, blocking_timeout=None):
        if blocking_timeout is not None:
            import time as _time
            _time.sleep(min(blocking_timeout, self.acquire_delay))
        return self.acquired

    def release(self):
        self.released = True


class CancellingFakeRedis:
    """A Redis whose lock never becomes available."""

    def __init__(self):
        self.lock_value = CancellingFakeLock()
        self.closed = False

    def lock(self, name, *, timeout):
        return self.lock_value

    def close(self):
        self.closed = True


def test_gpu_lock_wait_interrupts_on_cancellation(monkeypatch, tmp_path):
    """Cancellation requested during GPU lock wait raises JobCancelledError.

    Verifies that a healthy job waiting for the GPU lock stops waiting
    promptly when cancelled, rather than blocking until the GPU_WAIT_SECONDS
    deadline.
    """
    import app.worker as worker_module
    from app.worker import JobCancelledError

    calls = {"n": 0}

    def cancel_check(_job_id):
        calls["n"] += 1
        return calls["n"] >= 3  # cancel after the third check

    monkeypatch.setattr(worker_module, "_cancel_requested", cancel_check)

    redis_client = CancellingFakeRedis()
    monkeypatch.setattr(worker_module.Redis, "from_url", lambda _url: redis_client)

    monkeypatch.setattr(worker_module, "WORKFLOW", _make_workflow_path(worker_module, tmp_path))
    monkeypatch.setenv("WAN_NODE_MAPPING", json.dumps({name: ["1", name] for name in worker_module.GPU_INPUTS}))
    monkeypatch.setattr(worker_module, "get_settings", lambda: Settings(comfyui_enabled=True))

    def fake_adapter(*args, **kwargs):
        raise AssertionError("ComfyUIAdapter should not be reached when cancelled")

    monkeypatch.setattr(worker_module, "ComfyUIAdapter", fake_adapter)

    job = SimpleNamespace(
        id="job-cancel-lock",
        project_id="project-1",
        operation="wan22_t2v",
        spec=generation_spec(),
    )
    output_dir = tmp_path / "artifacts" / job.id
    output_dir.mkdir(parents=True)

    with pytest.raises(JobCancelledError):
        worker_module._generate_wan22(job, output_dir, "artifact-1")


def test_comfyui_polling_interrupts_on_cancellation(monkeypatch, tmp_path):
    """Cancellation requested during ComfyUI polling raises JobCancelledError.

    Verifies that a healthy job polling ComfyUI stops polling when cancelled,
    rather than waiting for the full GPU_WAIT_SECONDS timeout.
    """
    import app.worker as worker_module
    from app.worker import JobCancelledError

    calls = {"n": 0}

    def cancel_check(_job_id):
        calls["n"] += 1
        return calls["n"] >= 3  # cancel after the third check

    monkeypatch.setattr(worker_module, "_cancel_requested", cancel_check)

    # Mock Redis to return an available lock immediately
    class ImmediateFakeLock:
        def acquire(self, *, blocking, blocking_timeout=None):
            return True
        def release(self):
            pass

    class ImmediateFakeRedis:
        def lock(self, name, *, timeout):
            return ImmediateFakeLock()
        def close(self):
            pass

    monkeypatch.setattr(worker_module.Redis, "from_url", lambda _url: ImmediateFakeRedis())

    monkeypatch.setattr(worker_module, "WORKFLOW", _make_workflow_path(worker_module, tmp_path))
    monkeypatch.setenv("WAN_NODE_MAPPING", json.dumps({name: ["1", name] for name in worker_module.GPU_INPUTS}))
    monkeypatch.setattr(worker_module, "get_settings", lambda: Settings(comfyui_enabled=True))

    poll_count = {"n": 0}

    class FakeHeartbeat:
        def __init__(self):
            self.call_count = 0

        def tick(self):
            self.call_count += 1
            poll_count["n"] += 1
            if self.call_count >= 3:
                raise JobCancelledError()

        def __call__(self):
            self.tick()

    heartbeat = FakeHeartbeat()

    class CancellingFakeAdapter:
        def __init__(self, _url, _registry, output_dir, **_kwargs):
            self.output_dir = output_dir

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            pass

        def submit(self, workflow_id, inputs):
            from app.comfyui import Submission
            return Submission("prompt-1", workflow_id, "a" * 64)

        def wait_for_completion(self, prompt_id, *, timeout, on_poll=None):
            # Call on_poll repeatedly until cancellation raises
            while True:
                if on_poll is not None:
                    on_poll()

        def retrieve_outputs(self, _submission):
            raise AssertionError("retrieve_outputs should not be reached")

    monkeypatch.setattr(worker_module, "ComfyUIAdapter", CancellingFakeAdapter)

    job = SimpleNamespace(
        id="job-cancel-poll",
        project_id="project-1",
        operation="wan22_t2v",
        spec=generation_spec(),
    )
    output_dir = tmp_path / "artifacts" / job.id
    output_dir.mkdir(parents=True)

    with pytest.raises(JobCancelledError):
        worker_module._generate_wan22(job, output_dir, "artifact-1", heartbeat=heartbeat)

    assert poll_count["n"] >= 3, (
        f"Expected polling to continue until cancellation, got {poll_count['n']} polls"
    )


def _make_workflow_path(worker_module, tmp_path):
    graph = {
        "1": {
            "class_type": "TestNode",
            "inputs": {
                name: ("" if name == "positive_prompt" else 0)
                for name in worker_module.GPU_INPUTS
            },
        }
    }
    path = tmp_path / "workflow.json"
    path.write_text(json.dumps(graph), encoding="utf-8")
    return path
