"""Gerenciador simples de tarefas em segundo plano (em memória, serializadas)."""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime

log = logging.getLogger(__name__)


def _now() -> str:
    return datetime.now(UTC).isoformat()


@dataclass
class Job:
    id: str
    kind: str
    label: str
    status: str = "queued"  # queued|running|done|error
    step: str = ""
    total: int = 0
    done: int = 0
    message: str = ""
    error: str | None = None
    started_at: str = field(default_factory=_now)
    finished_at: str | None = None
    step_started_at: str | None = None
    history: list[dict] = field(default_factory=list)  # etapas concluídas
    meta: dict = field(default_factory=dict)

    def set_step(self, step: str, total: int = 0) -> None:
        self._close_step()
        self.step, self.total, self.done = step, total, 0
        self.step_started_at = _now()

    def _close_step(self) -> None:
        if self.step:
            self.history.append({"step": self.step, "done": self.done, "total": self.total})
            self.step = ""

    def tick(self, n: int = 1) -> None:
        self.done += n

    def to_dict(self) -> dict:
        return asdict(self)


class JobManager:
    def __init__(self) -> None:
        self.jobs: dict[str, Job] = {}
        self.lock = asyncio.Lock()
        self._tasks: set[asyncio.Task] = set()

    def start(self, kind: str, label: str, fn: Callable[[Job], Awaitable[None]], meta: dict | None = None) -> Job:
        for j in self.jobs.values():
            if j.kind == kind and j.status == "queued":
                # ainda não começou: a mesma execução vai pegar o trabalho novo também
                j.meta.setdefault("list_ids", [])
                for lid in (meta or {}).get("list_ids", []):
                    if lid not in j.meta["list_ids"]:
                        j.meta["list_ids"].append(lid)
                return j
        job = Job(id=uuid.uuid4().hex[:10], kind=kind, label=label, meta=dict(meta or {}))
        self.jobs[job.id] = job

        async def runner() -> None:
            async with self.lock:
                job.status = "running"
                try:
                    await fn(job)
                    job.status = "done"
                except Exception as e:  # noqa: BLE001
                    log.exception("job %s falhou", kind)
                    job.status = "error"
                    job.error = f"{type(e).__name__}: {e}"
                finally:
                    job._close_step()
                    job.finished_at = _now()

        task = asyncio.create_task(runner())
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return job

    def recent(self, limit: int = 15) -> list[Job]:
        return sorted(self.jobs.values(), key=lambda j: j.started_at, reverse=True)[:limit]


jobs = JobManager()
