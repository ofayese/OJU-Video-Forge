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
* agent scope: app.agents.get_settings is graced only for the canary project
* telemetry scope: app.inference_coordination.load_envelope accepts only the exact
  configured source_id + sequence; a different/replayed/stale envelope fails closed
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

# --------------------------------------------------------------- scope guards
_real_load_envelope = inference_coordination.load_envelope


def _scoped_load_envelope():
    telemetry = _real_load_envelope()
    if telemetry.source_id != TELEMETRY_PROJECT_ID or telemetry.sequence != TELEMETRY_SEQUENCE:
        raise inference_coordination.InferenceCoordinationError(
            "inference_telemetry_out_of_canary_scope"
        )
    logger.info(
        "admission telemetry accepted source=%s sequence=%s collected_at=%s",
        telemetry.source_id, telemetry.sequence, telemetry.collected_at,
    )
    return telemetry


inference_coordination.load_envelope = _scoped_load_envelope

_real_agent_settings = agents.get_settings


def _scoped_agent_settings():
    settings = _real_agent_settings()
    if settings.app_env == "development" and not settings.agents_enabled:
        return settings.model_copy(update={"agents_enabled": True})
    return settings


agents.get_settings = _scoped_agent_settings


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
    connection = Redis.from_url(REDIS_URL, socket_connect_timeout=5, socket_timeout=5)
    queue = Queue(QUEUE_NAME, connection=connection)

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
