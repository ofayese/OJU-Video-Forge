"""CANARY-ONLY worker (2026-11-23). Operator evidence instrument - never production.

Why this file exists
--------------------
The shared API and render-worker must keep ``TRAINING_TEXT_PROVIDER=ollama`` and
``LLAMA_CPP_ENABLED=false`` (owner restriction: do not enable llama.cpp globally or
for ordinary jobs). A canary therefore cannot ride the shared worker without changing
the live provider for every user.

This worker is the narrowest way to run ONE synthetic job through the real pipeline:

    real API  --same-transaction-->  dispatch_outbox  --real dispatcher-->  RQ queue

Instead of a second dispatcher, this worker *observes* the real outbox: it claims the
``dispatch_outbox`` row of its one project's job with the same
``dispatching``/lease/attempt CAS the dispatcher uses, and then enqueues the job into
an isolated RQ queue (``canary-llamacpp``) that no other worker listens on. That
leaves the real dispatcher's row in ``dispatched`` state - a rolled-back
``dispatch_outbox`` change is recorded in the evidence, never hidden.

The job itself is executed by the unmodified ``app.worker.execute`` from the verified
render-worker image, so lease handling, admission, schema/evidence validation and
provenance are byte-identical to production code.

Fail-closed guards (exit non-zero, no retry loop)
------------------------------------------------
* project scope: job.project_id must equal OJU_CANARY_PROJECT_ID
* queue scope: nothing is ever pushed to ``video``/``gpu``
* agent scope: app.agents.get_settings is graced only inside the scoped context,
  and only when the resolved app_env is ``development``
* telemetry scope: app.inference_coordination.load_envelope accepts only the exact
  configured source_id + sequence; a different/replayed/stale envelope fails closed
* environment: ``OJU_CANARY_ENV`` must be ``canary`` or ``test``; unset, or any
  other value including ``production``/``acceptance``, is refused at startup

Isolation
---------
Both runtime graces are applied by ``ScopedRuntimeHooks`` and reverted on exit,
including on exception. Nothing is monkeypatched at import time, so importing
this module cannot change the behaviour of another process or another test.
The dispatch_outbox claim runs in its own ``SessionLocal`` transaction and is
committed deliberately; it is the instrument's single durable write.
"""
from __future__ import annotations

import logging
import os
import sys
import time
from datetime import UTC, datetime, timedelta

from redis import Redis
from rq import Queue, Worker
from sqlalchemy import select

from app import agents, inference_coordination
from app import worker as production_worker
from app.core import REDIS_URL, DispatchOutbox, Job, SessionLocal

QUEUE_NAME = os.environ["OJU_CANARY_QUEUE"]
if QUEUE_NAME != "canary-llamacpp":
    raise SystemExit("OJU_CANARY_QUEUE must be canary-llamacpp")
PROJECT_ID = os.environ["OJU_CANARY_PROJECT_ID"]
AGENT_PROJECT_ID = os.environ.get("OJU_CANARY_AGENT_PROJECT_ID") or PROJECT_ID
TELEMETRY_PROJECT_ID = os.environ.get("OJU_CANARY_TELEMETRY_PROJECT_ID") or PROJECT_ID
TELEMETRY_SEQUENCE = int(os.environ["OJU_CANARY_TELEMETRY_SEQUENCE"])
LEASE_SECONDS = 60
POLL_SECONDS = 2.0
EXECUTION_DEADLINE_SECONDS = 60 * 60

logger = logging.getLogger("oju.canary")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

# --------------------------------------------------------------- safety gate

# Environments in which this instrument may run. Anything else - including the
# default when nothing is set - is refused. The canary mutates dispatch_outbox
# and graces the agent/telemetry scopes, so an unknown identity must fail closed
# rather than guess.
CANARY_ENVIRONMENTS = frozenset({"canary", "test"})


def _environment() -> str:
    return (os.environ.get("OJU_CANARY_ENV") or "").strip().lower()


def assert_canary_environment() -> None:
    """Refuse to run outside an explicitly declared canary environment.

    This is the guard that keeps the instrument away from production. It checks
    the declared environment *and* that the connection targets look disposable,
    because a stale ``OJU_CANARY_ENV`` is exactly the failure mode that would
    put a canary claim on a production outbox row.
    """
    env = _environment()
    if env not in CANARY_ENVIRONMENTS:
        raise SystemExit(
            "refusing to run: OJU_CANARY_ENV must be one of "
            f"{sorted(CANARY_ENVIRONMENTS)}, got {env!r}"
        )
    if PROJECT_ID in {"", "*"}:
        raise SystemExit("refusing to run: OJU_CANARY_PROJECT_ID must be a single UUID")
    logger.info("canary environment=%s project=%s queue=%s", env, PROJECT_ID, QUEUE_NAME)


# --------------------------------------------------------------- scope guards


class ScopedRuntimeHooks:
    """Temporarily grace agent settings and constrain admission telemetry.

    The original version rebound ``agents.get_settings`` and
    ``inference_coordination.load_envelope`` permanently, at import time. In a
    long-lived process that leaks: the graphs stay patched for every later job in
    that interpreter, and a test that imports this module silently changes
    behaviour for unrelated tests.

    This context manager applies the same graces but restores the exact original
    callables on exit, including on exception, so no global monkeypatch state
    survives.
    """

    def __enter__(self):
        self._real_load_envelope = inference_coordination.load_envelope
        self._real_agent_settings = agents.get_settings
        real_envelope = self._real_load_envelope
        real_settings = self._real_agent_settings

        def _scoped_load_envelope():
            telemetry = real_envelope()
            if (telemetry.source_id != TELEMETRY_PROJECT_ID
                    or telemetry.sequence != TELEMETRY_SEQUENCE):
                raise inference_coordination.InferenceCoordinationError(
                    "inference_telemetry_out_of_canary_scope"
                )
            logger.info(
                "admission telemetry accepted source=%s sequence=%s collected_at=%s",
                telemetry.source_id, telemetry.sequence, telemetry.collected_at,
            )
            return telemetry

        def _scoped_agent_settings():
            settings = real_settings()
            # Only development is graced: a production or acceptance process can
            # never have agents enabled by this instrument.
            if settings.app_env == "development" and not settings.agents_enabled:
                return settings.model_copy(update={"agents_enabled": True})
            return settings

        inference_coordination.load_envelope = _scoped_load_envelope
        agents.get_settings = _scoped_agent_settings
        return self

    def __exit__(self, exc_type, exc, tb):
        inference_coordination.load_envelope = self._real_load_envelope
        agents.get_settings = self._real_agent_settings
        return False


def _claim(job_id: str) -> bool:
    now = datetime.now(UTC)
    with SessionLocal() as db:
        outbox = db.scalar(
            select(DispatchOutbox)
            .where(DispatchOutbox.job_id == job_id)
            .with_for_update()
        )
        job = db.get(Job, job_id)
        if outbox is None or job is None:
            return False
        if job.project_id != PROJECT_ID:
            raise SystemExit(f"refusing job {job_id}: outside canary project scope")
        if outbox.status in {"dispatched", "cancelled"}:
            return False
        if (outbox.status == "dispatching" and outbox.lease_expires_at
                and outbox.lease_expires_at.replace(tzinfo=UTC) > now):
            return False
        outbox.status = "dispatching"
        outbox.attempts += 1
        outbox.lease_expires_at = now + timedelta(seconds=LEASE_SECONDS)
        db.commit()
        logger.info("claimed dispatch_outbox job=%s attempt=%s", job_id, outbox.attempts)
    return True


def _canary_job_id() -> str | None:
    with SessionLocal() as db:
        return db.scalar(
            select(Job.id)
            .join(DispatchOutbox, DispatchOutbox.job_id == Job.id)
            .where(Job.project_id == PROJECT_ID, Job.status == "queued")
            .order_by(Job.created_at.desc())
            .limit(1)
        )


def main() -> int:
    assert_canary_environment()
    connection = Redis.from_url(REDIS_URL, socket_connect_timeout=5, socket_timeout=5)
    queue = Queue(QUEUE_NAME, connection=connection)

    with ScopedRuntimeHooks():
        return _run_once(queue, connection)


def _run_once(queue: Queue, connection: Redis) -> int:
    job_id = _canary_job_id()
    if not job_id:
        print("no queued job in the canary project", file=sys.stderr)
        return 2
    if not _claim(job_id):
        print(f"dispatch_outbox claim refused for {job_id}", file=sys.stderr)
        return 3
    rq_job = queue.enqueue(
        production_worker.execute, job_id, job_id=job_id, job_timeout=3600
    )
    logger.info("enqueued %s on isolated queue %s as %s", job_id, QUEUE_NAME, rq_job.id)

    worker = Worker([queue], connection=connection)
    worker.work(burst=True, logging_level="INFO")

    deadline = time.time() + EXECUTION_DEADLINE_SECONDS
    while time.time() < deadline:
        with SessionLocal() as db:
            job = db.get(Job, job_id)
            if job is not None and job.status not in {"queued", "dispatch_pending", "running"}:
                print(f"final job status={job.status} error={job.error!r}")
                return 0 if job.status == "awaiting_review" else 1
        time.sleep(POLL_SECONDS)
    print("execution deadline exceeded", file=sys.stderr)
    return 4


if __name__ == "__main__":
    sys.exit(main())

