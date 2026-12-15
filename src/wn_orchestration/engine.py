"""Public API. Only the coordinator writes snapshots."""

from __future__ import annotations

import heapq
import inspect
import os
import threading
from collections import Counter
from collections.abc import Callable, Collection, Mapping
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import dataclass

from .model import (
    Plan,
    StateError,
    Task,
    TaskError,
    WorkflowError,
    decode,
    digest,
    identifier,
    parse,
)
from .storage import Store, definition, read_file


@dataclass(frozen=True)
class Context:
    workflow: str
    task: str
    attempt: int
    cancelled: threading.Event


Action = Callable[[Context], None]
Registry = Mapping[str, Action]
_BUILTINS = {"record", "noop"}


def _plan(filename: str, actions: Registry) -> Plan:
    for name, handler in actions.items():
        if (
            identifier(name) in _BUILTINS
            or not callable(handler)
            or inspect.iscoroutinefunction(handler)
            or inspect.isgeneratorfunction(handler)
            or inspect.isasyncgenfunction(handler)
        ):
            raise WorkflowError("invalid registration or reserved action name")
    return parse(definition(filename), _BUILTINS.union(actions))


def validate(filename: str, *, actions: Registry | None = None) -> tuple[tuple[str, ...], ...]:
    """Validate the entire document without starting a run."""
    return _plan(filename, actions or {}).layers


def _initial(plan: Plan) -> dict:
    return {
        "schema": 2,
        "workflow": plan.id,
        "sha256": plan.digest,
        "tasks": {key: {"status": "pending", "attempts": 0} for key in plan.tasks},
    }


def _restore(plan: Plan, store: Store) -> dict:
    store.check()
    try:
        saved = decode(read_file(store.state))
    except WorkflowError as error:
        raise StateError("invalid checkpoint JSON, restore a known-good copy") from error
    schema = saved.get("schema")
    fields = {"schema", "workflow", "sha256", "tasks"}
    if type(schema) is not int or schema not in (1, 2):
        raise StateError("unsupported checkpoint schema")
    if schema == 2:
        fields.add("checkpoint_sha256")
    if saved.keys() != fields:
        raise StateError("invalid checkpoint fields")
    if saved["workflow"] != plan.id or saved["sha256"] != plan.digest:
        raise StateError("definition changed, use the original workflow or run in a new workspace")
    rows = saved["tasks"]
    if not isinstance(rows, dict) or rows.keys() != plan.tasks.keys():
        raise StateError("checkpoint task identities do not match")
    for row in rows.values():
        if not isinstance(row, dict) or row.keys() != {"status", "attempts"}:
            raise StateError("invalid task record")
        count = row["attempts"]
        if (
            row["status"] not in ("pending", "running", "completed", "failed")
            or type(count) is not int
            or not 0 <= count <= 1_000_000
            or (count == 0 and row["status"] != "pending")
            or (schema == 1 and count and row["status"] == "pending")
        ):
            raise StateError("invalid task lifecycle")
    for key, task in plan.tasks.items():
        if rows[key]["status"] != "pending" and any(
            rows[p]["status"] != "completed" for p in task.parents
        ):
            raise StateError("checkpoint contradicts dependencies")
    if schema == 2:
        payload = {key: value for key, value in saved.items() if key != "checkpoint_sha256"}
        if digest(payload) != saved["checkpoint_sha256"]:
            raise StateError("checkpoint checksum mismatch, restore a known-good copy")
    return saved


def status(filename: str, workspace: str = "wn-run", *, actions: Registry | None = None) -> dict:
    """Read the last atomic snapshot without taking the writer lock."""
    return _restore(_plan(filename, actions or {}), Store(workspace))


def _invoke(store: Store, task: Task, context: Context, registry: Registry) -> None:
    if context.cancelled.is_set():
        raise InterruptedError("dispatch cancelled")
    if task.action == "record":
        store.record(task.id, context.attempt)
    elif task.action != "noop":
        result = registry[task.action](context)
        if result is not None:
            if inspect.iscoroutine(result):
                result.close()
            raise TypeError("actions must complete synchronously and return None")
    context.cancelled.wait(task.delay_ms / 1000)


def summarize(snapshot: dict) -> dict:
    """Summarize the last recorded states. Running does not imply a live writer."""
    rows = snapshot["tasks"]
    counts = Counter(row["status"] for row in rows.values())
    return {
        "workflow": snapshot["workflow"],
        "total": len(rows),
        "attempts": sum(row["attempts"] for row in rows.values()),
        **{key: counts[key] for key in ("pending", "running", "completed", "failed")},
        "failed_tasks": sorted(key for key, row in rows.items() if row["status"] == "failed"),
    }


def _invalidate(plan: Plan, rows: dict, targets: Collection[str]) -> None:
    changed = {identifier(name) for name in targets}
    missing = changed.difference(rows)
    if missing:
        raise WorkflowError(f"unknown rerun task {min(missing)!r}")
    for layer in plan.layers:
        for key in layer:
            if key in changed:
                rows[key]["status"] = "pending"
                changed.update(plan.children[key])


def _dispatch(plan: Plan, store: Store, saved: dict, workers: int, registry: Registry) -> None:
    rows = saved["tasks"]
    rank = {key: i for i, layer in enumerate(plan.layers) for key in layer}
    remaining = {
        key: sum(rows[parent]["status"] != "completed" for parent in task.parents)
        for key, task in plan.tasks.items()
        if rows[key]["status"] != "completed"
    }
    if not remaining:
        return
    ready = [(rank[key], key) for key, count in remaining.items() if count == 0]
    heapq.heapify(ready)
    jobs = {}
    failures = []
    stop = threading.Event()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        try:
            while jobs or (ready and not failures):
                if ready and not failures and len(jobs) < workers:
                    slots = min(len(ready), workers - len(jobs))
                    batch = [heapq.heappop(ready)[1] for _ in range(slots)]
                    for key in batch:
                        rows[key]["status"] = "running"
                        rows[key]["attempts"] += 1
                    store.commit(saved)
                    for key in batch:
                        context = Context(plan.id, key, rows[key]["attempts"], stop)
                        jobs[pool.submit(_invoke, store, plan.tasks[key], context, registry)] = key
                # A bounded wait keeps Ctrl+C responsive on Windows too.
                done, _ = wait(jobs, timeout=0.1, return_when=FIRST_COMPLETED)
                for future in sorted(done, key=jobs.get):
                    key = jobs.pop(future)
                    if future.exception() is not None:
                        rows[key]["status"] = "failed"
                        failures.append(key)
                        continue
                    rows[key]["status"] = "completed"
                    for child in plan.children[key]:
                        remaining[child] -= 1
                        if remaining[child] == 0:
                            heapq.heappush(ready, (rank[child], child))
                if done:
                    store.commit(saved)
            if failures:
                raise TaskError("failed tasks: " + ", ".join(sorted(failures)))
        finally:
            stop.set()


def execute(
    filename: str,
    workspace: str = "wn-run",
    *,
    resume: bool = False,
    workers: int | None = 1,
    actions: Registry | None = None,
    rerun: Collection[str] = (),
) -> dict:
    """Resume unfinished work, optionally invalidating named tasks and their descendants."""
    if type(resume) is not bool:
        raise WorkflowError("resume must be a boolean")
    if workers is None:
        workers = min(8, getattr(os, "process_cpu_count", os.cpu_count)() or 1)
    if type(workers) is not int or not 1 <= workers <= 8:
        raise WorkflowError("workers must be between 1 and 8 or auto")
    if isinstance(rerun, str) or not isinstance(rerun, Collection) or (rerun and not resume):
        raise WorkflowError("rerun requires resume=True and a collection of task IDs")
    registry = dict(actions or {})
    plan = _plan(filename, registry)
    store = Store(workspace)
    with store.writer(create=not resume):
        if resume:
            saved = _restore(plan, store)
            if rerun:
                _invalidate(plan, saved["tasks"], rerun)
            # Check all planned work before persisting invalidation or starting any sibling.
            for key, row in saved["tasks"].items():
                if row["status"] != "completed" and row["attempts"] >= 1_000_000:
                    raise StateError(f"attempt counter exhausted for {key}")
            if rerun:
                store.commit(saved)
        else:
            saved = _initial(plan)
            store.commit(saved)
        _dispatch(plan, store, saved, workers, registry)
        return saved
