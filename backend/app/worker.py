"""Background worker: ``python -m app.worker``.

Each job runs in its own child process, so a crash, a memory blow-up or a
timeout ends that job and not the worker. The parent sends heartbeats; when
they stop, any other worker puts the job back in the queue.
"""

from __future__ import annotations

import logging
import multiprocessing
import os
import signal
import socket
import time
import uuid
from datetime import timedelta
from multiprocessing.process import BaseProcess

from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError

from datasentinel_engine.errors import EngineError

from . import logs
from .config import get_settings
from .db import get_engine, session_factory
from .errors import ApiError
from .models import Analysis, Job, RunStatus, utcnow
from .queue import wait_for_signal
from .services.analyses import execute

log = logging.getLogger("datasentinel.worker")


def _child(analysis_id: uuid.UUID) -> None:
    logs.configure(get_settings().log_level)
    with session_factory()() as session:
        try:
            execute(session, analysis_id)
        except (EngineError, ApiError) as error:
            session.rollback()
            _finish(analysis_id, RunStatus.FAILED, error.code, error.message)
        except MemoryError:
            session.rollback()
            _finish(analysis_id, RunStatus.FAILED, "out_of_memory", "The analysis needs more memory than is available.")
        except Exception:
            session.rollback()
            log.exception("analysis failed", extra={"analysis_id": str(analysis_id)})
            _finish(
                analysis_id, RunStatus.FAILED, "internal_error", "The analysis failed unexpectedly. See the worker log."
            )


def _finish(analysis_id: uuid.UUID, status: RunStatus, code: str | None, message: str | None) -> None:
    with session_factory()() as session:
        session.execute(
            update(Analysis)
            .where(Analysis.id == analysis_id, Analysis.status.in_([RunStatus.QUEUED, RunStatus.RUNNING]))
            # The stage stays: it tells where a failed run stopped.
            .values(status=status.value, error_code=code, error_message=message, completed_at=utcnow())
        )
        session.execute(
            update(Job)
            .where(Job.analysis_id == analysis_id, Job.status.in_([RunStatus.QUEUED, RunStatus.RUNNING]))
            .values(status=status.value)
        )
        session.commit()


def _stop(process: BaseProcess) -> None:
    process.terminate()
    process.join(5)
    if process.is_alive():
        process.kill()
        process.join()


class Worker:
    def __init__(self) -> None:
        self.name = f"{socket.gethostname()}:{os.getpid()}"
        self.stopping = False
        # A fork server starts children fast without copying the parent's
        # database connections or threads.
        self.processes = multiprocessing.get_context("forkserver")
        self.processes.set_forkserver_preload(["app.services.analyses"])

    def recover(self) -> int:
        """Requeue jobs whose worker went silent; give up after the last attempt."""
        settings = get_settings()
        limit = utcnow() - timedelta(seconds=settings.job_stale_seconds)
        with session_factory()() as session:
            stale = session.scalars(
                select(Job)
                .where(Job.status == RunStatus.RUNNING, Job.heartbeat_at < limit)
                .with_for_update(skip_locked=True)
            ).all()
            exhausted = [j.analysis_id for j in stale if j.attempts >= settings.job_max_attempts]
            for job in stale:
                if job.analysis_id not in exhausted:
                    job.status, job.worker = RunStatus.QUEUED.value, None
                    session.execute(
                        update(Analysis)
                        .where(Analysis.id == job.analysis_id)
                        .values(status=RunStatus.QUEUED.value, stage=None)
                    )
                log.warning("recovered job", extra={"analysis_id": str(job.analysis_id), "attempts": job.attempts})
            session.commit()
        for analysis_id in exhausted:
            _finish(
                analysis_id, RunStatus.FAILED, "worker_lost",
                f"The worker stopped {settings.job_max_attempts} times while running this analysis.",
            )  # fmt: skip
        return len(stale)

    def claim(self) -> uuid.UUID | None:
        """Take the oldest queued job. SKIP LOCKED keeps workers apart."""
        with session_factory()() as session:
            job = session.scalar(
                select(Job)
                .where(Job.status == RunStatus.QUEUED)
                .order_by(Job.created_at)
                .limit(1)
                .with_for_update(skip_locked=True)
            )
            if job is None:
                return None
            now = utcnow()
            job.status, job.worker, job.heartbeat_at = RunStatus.RUNNING.value, self.name, now
            job.attempts += 1
            session.execute(
                update(Analysis)
                .where(Analysis.id == job.analysis_id)
                .values(status=RunStatus.RUNNING.value, started_at=now)
            )
            session.commit()
            return job.analysis_id

    def _beat(self, analysis_id: uuid.UUID) -> bool | None:
        """Record a heartbeat. Returns whether cancellation was requested, or
        None when the job is no longer ours: erased, or taken over."""
        with session_factory()() as session:
            requested = session.scalar(
                update(Job)
                .where(Job.analysis_id == analysis_id, Job.worker == self.name)
                .values(heartbeat_at=utcnow())
                .returning(Job.cancel_requested)
            )
            session.commit()
            return requested

    def run_once(self) -> bool:
        """Claim and run one job. Returns False when the queue is empty."""
        analysis_id = self.claim()
        if analysis_id is None:
            return False
        settings = get_settings()
        process = self.processes.Process(target=_child, args=(analysis_id,), daemon=True)
        started = time.monotonic()
        process.start()
        next_beat = started + 2
        outcome: tuple[RunStatus, str | None, str | None] | None = None
        while process.is_alive():
            process.join(0.2)
            now = time.monotonic()
            if now - started > settings.job_timeout_seconds:
                outcome = (
                    RunStatus.FAILED,
                    "timeout",
                    f"The analysis took longer than {settings.job_timeout_seconds} seconds.",
                )
            elif now >= next_beat:
                next_beat = now + 2
                try:
                    cancelled = self._beat(analysis_id)
                    if cancelled:
                        outcome = (RunStatus.CANCELLED, None, None)
                    elif cancelled is None:
                        log.warning("job was taken away", extra={"analysis_id": str(analysis_id)})
                        _stop(process)
                        return True
                except SQLAlchemyError:
                    log.warning("heartbeat failed", extra={"analysis_id": str(analysis_id)})
            if outcome:
                _stop(process)
        if outcome is None and process.exitcode != 0:
            log.error("job process died", extra={"analysis_id": str(analysis_id), "exit_code": process.exitcode})
            outcome = (
                RunStatus.FAILED, "process_died",
                "The analysis process was stopped by the system, most likely because it ran out of memory.",
            )  # fmt: skip
        if outcome:
            _finish(analysis_id, *outcome)
        return True

    def run_forever(self) -> None:
        log.info("worker started", extra={"worker": self.name})
        next_recovery = 0.0
        while not self.stopping:
            try:
                if time.monotonic() >= next_recovery:
                    self.recover()
                    next_recovery = time.monotonic() + 15
                if not self.run_once():
                    wait_for_signal(3)
            except SQLAlchemyError:
                log.exception("database error; retrying")
                time.sleep(3)
        log.info("worker stopped", extra={"worker": self.name})

    def stop(self, *_: object) -> None:
        """Finish the current job, then leave."""
        self.stopping = True


def main() -> None:
    logs.configure(get_settings().log_level)
    worker = Worker()
    signal.signal(signal.SIGTERM, worker.stop)
    signal.signal(signal.SIGINT, worker.stop)
    try:
        worker.run_forever()
    finally:
        get_engine().dispose()


if __name__ == "__main__":
    main()
