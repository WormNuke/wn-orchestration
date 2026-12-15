"""Strict workflow decoding and deterministic dependency layers."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Collection
from dataclasses import dataclass


class WorkflowError(ValueError):
    """A definition is invalid or calls an unavailable action."""


class StateError(RuntimeError):
    """The local run cannot be accessed or trusted."""


class TaskError(RuntimeError):
    """At least one task failed and dispatch has stopped."""


def _unique(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise WorkflowError("duplicate JSON field")
        result[key] = value
    return result


def decode(data: bytes) -> dict:
    try:
        value = json.loads(data.decode("utf-8"), object_pairs_hook=_unique)
    except (ValueError, RecursionError) as error:
        raise WorkflowError("invalid UTF-8 JSON or duplicate field") from error
    if not isinstance(value, dict):
        raise WorkflowError("expected a JSON object")
    return value


def identifier(value: object) -> str:
    if not isinstance(value, str) or not re.fullmatch("[A-Za-z][A-Za-z0-9_-]{0,47}", value):
        raise WorkflowError("expected a valid identifier")
    return value


@dataclass(frozen=True)
class Task:
    id: str
    action: str
    parents: tuple[str, ...]
    delay_ms: int


@dataclass(frozen=True)
class Plan:
    id: str
    digest: str
    tasks: dict[str, Task]
    layers: tuple[tuple[str, ...], ...]
    children: dict[str, list[str]]


def _layers(tasks: dict[str, Task], children: dict[str, list[str]]) -> tuple[tuple[str, ...], ...]:
    pending = {key: len(task.parents) for key, task in tasks.items()}
    ready = [key for key, count in pending.items() if not count]
    layers = []
    while ready:
        layer = tuple(sorted(ready))
        layers.append(layer)
        ready.clear()
        for key in layer:
            for child in children[key]:
                pending[child] -= 1
                if not pending[child]:
                    ready.append(child)
    if any(pending.values()):
        raise WorkflowError(
            "dependency cycle or blocked descendants: "
            + ", ".join(sorted(k for k, count in pending.items() if count)[:5])
        )
    return tuple(layers)


def digest(value: dict) -> str:
    canonical = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(canonical).hexdigest()


def parse(raw: bytes, actions: Collection[str]) -> Plan:
    spec = decode(raw)
    if (
        spec.keys() != {"version", "id", "tasks"}
        or type(spec["version"]) is not int
        or spec["version"] != 1
    ):
        raise WorkflowError("expected version 1, id and tasks")
    name = identifier(spec["id"])
    items = spec["tasks"]
    if not isinstance(items, list) or not 1 <= len(items) <= 128:
        raise WorkflowError("expected 1 to 128 tasks")
    tasks = {}
    for item in items:
        if not isinstance(item, dict) or not {"id", "action"} <= item.keys() <= {
            "id",
            "action",
            "depends_on",
            "delay_ms",
        }:
            raise WorkflowError("invalid task fields")
        key = identifier(item["id"])
        if key in tasks:
            raise WorkflowError(f"duplicate task {key}")
        action = identifier(item["action"])
        if action not in actions:
            raise WorkflowError(f"task {key}: action {action!r} is not registered")
        delay = item.get("delay_ms", 0)
        if type(delay) is not int or not 0 <= delay <= 5000:
            raise WorkflowError("delay_ms must be an integer from 0 to 5000")
        parents = item.get("depends_on", [])
        if not isinstance(parents, list):
            raise WorkflowError("depends_on must be an array")
        deps = tuple(identifier(parent) for parent in parents)
        if len(deps) != len(set(deps)):
            raise WorkflowError(f"duplicate dependency for {key}")
        tasks[key] = Task(key, action, deps, delay)
    children = {key: [] for key in tasks}
    for task in tasks.values():
        for parent in task.parents:
            if parent not in tasks:
                raise WorkflowError(f"task {task.id}: unknown dependency {parent!r}")
            children[parent].append(task.id)
    return Plan(name, digest(spec), tasks, _layers(tasks, children), children)
