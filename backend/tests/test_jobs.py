"""In-process job runner: one job at a time, in order, and recovery of unfinished documents after a restart."""
import threading
from dataclasses import replace

import pytest

from app import jobs
from app.core.config import settings


@pytest.fixture(autouse=True)
def fresh_executor(monkeypatch):
    monkeypatch.setattr(jobs, "_executor", None)
    monkeypatch.setattr(jobs, "settings", replace(settings, jobs_mode="inline"))
    yield
    if jobs._executor is not None:
        jobs._executor.shutdown(wait=True)


def test_jobs_run_one_at_a_time_in_order(monkeypatch):
    ran, running, overlap = [], [0], [False]
    done = threading.Event()

    def fake_run(doc_id):
        running[0] += 1
        overlap[0] = overlap[0] or running[0] > 1
        ran.append(doc_id)
        running[0] -= 1
        if doc_id == 3:
            done.set()

    monkeypatch.setattr(jobs, "_run", fake_run)
    for i in (1, 2, 3):
        jobs.enqueue(i)
    assert done.wait(5)
    assert ran == [1, 2, 3] and not overlap[0]


def test_a_crashing_job_is_recorded_and_does_not_stop_the_queue(monkeypatch):
    """_run itself must never raise, otherwise one bad document would hide the next one."""
    import app.services as services
    import sys, types

    calls = []
    fake_repo = types.SimpleNamespace(set_status=lambda doc_id, status, error=None, **kw: calls.append((doc_id, status, error)))
    fake_db = types.ModuleType("app.db")
    fake_db.repo = fake_repo
    monkeypatch.setitem(sys.modules, "app.db", fake_db)
    monkeypatch.setitem(sys.modules, "app.db.repo", fake_repo)

    def boom(*a, **k):
        raise RuntimeError("no API key")

    monkeypatch.setattr(services, "process_document", boom)
    monkeypatch.setitem(sys.modules, "app.extraction.llm", types.SimpleNamespace(GeminiClient=lambda: object()))
    monkeypatch.setitem(sys.modules, "app.extraction.embeddings", types.SimpleNamespace(embed=lambda t: []))
    jobs._run(7)
    assert calls and calls[0][0] == 7 and calls[0][1] == "failed" and "no API key" in calls[0][2]


class FakeStore:
    def __init__(self, docs):
        self.docs = docs
        self.statuses, self.events = [], []

    def list_documents(self, status=None, limit=50, offset=0):
        return [d for d in self.docs if d["status"] == status]

    def set_status(self, doc_id, status, error=None, page_count=None, pages_done=None):
        self.statuses.append((doc_id, status, pages_done))

    def add_event(self, doc_id, stage, status, ms=None, detail=None):
        self.events.append((doc_id, stage, detail))


def test_recover_requeues_unfinished_documents_oldest_first(monkeypatch):
    queued = []
    monkeypatch.setattr(jobs, "enqueue", lambda i: queued.append(i))
    store = FakeStore([{"id": 5, "status": "processing"}, {"id": 2, "status": "queued"},
                       {"id": 9, "status": "done"}, {"id": 7, "status": "queued"}])
    assert jobs.recover_pending(store) == [2, 5, 7]
    assert queued == [2, 5, 7]
    assert (5, "queued", 0) in store.statuses
    assert all(e[1] == "recover" for e in store.events)


def test_recover_does_nothing_in_celery_mode(monkeypatch):
    monkeypatch.setattr(jobs, "settings", replace(settings, jobs_mode="celery"))
    store = FakeStore([{"id": 1, "status": "queued"}])
    assert jobs.recover_pending(store) == []
    assert store.statuses == []
