# Architecture and Python API

## Module responsibilities

| Module | Responsibility |
| --- | --- |
| `model` | JSON validation, dependency graph, digests and error types |
| `storage` | Bounded file reads, path checks, writer lock and atomic snapshots |
| `engine` | Public functions, task contexts, worker scheduling and recovery |
| `cli` | Argument handling, output formats and exit codes |

The registry is the supported extension point. Treat the storage layer, scheduling internals and worker implementation as private. The runtime modules use no third-party dependencies and start no subprocesses.

## Control flow

```mermaid
flowchart TD
    V[Validate JSON and registered actions] --> G[Plan dependency layers]
    G --> L[Acquire OS writer lock]
    L --> D{Run or resume?}
    D -->|Run| I[Create initial snapshot]
    D -->|Resume| R[Verify definition and saved state]
    R --> Q[Queue unfinished tasks with completed parents]
    I --> Q
    Q -->|Ready| A[Persist dispatch atomically]
    Q -->|Already complete| E[Release lock]
    A --> W[Run ready actions on bounded threads]
    W --> S[Save collected outcomes]
    S -->|Success with work remaining| Q
    S -->|Failure| F[Stop admission and drain active work]
    S -->|Complete| E
    F --> E
```

A finished run with no invalidations has an empty queue and releases the lock without dispatch. After an abrupt exit the OS releases the process lock. A fresh invocation verifies the last committed snapshot before resuming.

1. `storage.definition` reads a bounded regular file beneath the working directory. `model.parse` checks fields, action names and edges. It computes the SHA-256 digest of compact JSON with sorted object keys.
2. The planner indexes children and counts incoming edges. It visits tasks in sorted layers, decrementing counts as it goes. Remaining edges indicate a cycle.
3. `engine.execute` opens the workspace writer lock and creates or verifies a snapshot. A new run refuses an existing directory.
4. Before saving a rerun or dispatching any work, resume checks that every unfinished task has an available attempt. The coordinator skips saved successes unless explicitly invalidated. It tracks unresolved parents and orders eligible tasks by layer and ID. It records dispatch before submitting work. Only the coordinator commits state.
5. Each completion releases a slot. The coordinator saves collected outcomes before dispatching newly eligible tasks. On observing a failure it stops admitting work, drains in-flight siblings and records their results. A failed parent keeps its descendants pending.

With one worker the order follows the flattened plan. With multiple workers dispatch depends on which results arrive first. A ready child may start while an unrelated sibling still runs. Storage cost includes full snapshot writes for dispatches and collected results. Threads suit small independent I/O tasks. CPU parallelism depends on Python and the workload.

## Execution invariants

- A successful task becomes reusable when the coordinator saves its completion under the writer lock.
- Every dispatched task has completed prerequisites. A given task is dispatched at most once per invocation.
- Resuming requires the same definition digest. A running record indicates an unknown outcome until a completion or failure is committed.

## Public Python API

Import these names from `wn_orchestration`. Filenames and workspace names are strings. The options following `*` are keyword-only.

| Call | Result |
| --- | --- |
| `validate(filename, *, actions=None)` | Ordered tuple of task ID tuples. No workspace is created. |
| `execute(filename, workspace="wn-run", *, resume=False, workers=1, actions=None, rerun=())` | Snapshot dictionary after success. Set `resume=True` to continue a matching workspace. |
| `status(filename, workspace="wn-run", *, actions=None)` | Verified snapshot without taking the writer lock. A saved running state can outlive its process. |
| `summarize(snapshot)` | Workflow ID, totals, cumulative attempts, per-state counts and failed task IDs. |

`Action` is a callable accepting a `Context` and returning `None`. The `Registry` type maps action IDs to these callables. Each frozen context exposes `workflow` and `task` as strings, `attempt` as a one-based dispatch count and `cancelled` as a shared `threading.Event`. The coordinator signals cancellation during shutdown, including Ctrl+C. A task failure stops admission and lets active siblings finish without signalling cancellation.

## Register a trusted action

Save this as `local.json` in a fresh working directory.

```json
{"version":1,"id":"local","tasks":[{"id":"inspect","action":"count"}]}
```

```python
from wn_orchestration import Context, Registry, execute, status, summarize, validate

def count(ctx: Context) -> None:
    print(ctx.workflow, ctx.task, ctx.attempt, sum(range(10)))

registry: Registry = {"count": count}
print(validate("local.json", actions=registry))
execute("local.json", "local-run", workers=1, actions=registry)
print(summarize(status("local.json", "local-run", actions=registry)))
execute("local.json", "local-run", actions=registry, resume=True)
```

Use string paths relative to the working directory. `validate` returns a tuple of sorted layers. `execute` and `status` return snapshot dictionaries. The default workspace is `wn-run`. Use `workers=None` for automatic sizing. Pass `resume=True, rerun=["inspect"]` to recompute a branch after an input change. `summarize(snapshot)` returns the workflow ID, per-state counts, total tasks, cumulative attempts and failed IDs. Pass the same registrations on every call, including status. Version custom actions by name when their behavior changes. The definition digest cannot detect changes to Python code.

Handlers must be synchronous, thread-safe and return `None`. Raise an exception to signal failure. Observe `ctx.cancelled.is_set()` during long operations and use bounded I/O timeouts. Treat the shared event as read-only. Use the same process working directory throughout a run. Do not mutate runner files from callbacks. Reserve `noop` and `record` for the built-ins.

Catch `WorkflowError` for definitions, `StateError` for checkpoint or lock problems, `OSError` for filesystem failures and `TaskError` for failed tasks. A task failure exposes the affected IDs. Handler exception messages are omitted to limit data exposure. Ctrl+C can propagate `KeyboardInterrupt` to an embedding application.

## Extension points and limits

- **Actions.** A registry mapping names to handlers is the supported way to add behavior. Workflows reference actions by name only.
- **Formats.** Workflow `version: 1` and checkpoint schema 2 are current, and schema 1 checkpoints remain readable. There is no general migration policy yet.
- **Trust.** Handlers run as trusted Python code with the process's full authority. Use a separate isolation boundary for any untrusted code.
- **Concurrency.** Threads suit small independent I/O tasks. CPU parallelism depends on Python and the workload. Every state change rewrites a full snapshot, which limits throughput on large graphs.
