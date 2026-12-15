# Workflow format, version 1

Supply one UTF-8 JSON object, at most 256 KiB. Duplicate object keys and unknown fields are errors. The entire document must validate before the runner creates a workspace or calls an action.

```json
{
  "version": 1,
  "id": "sample",
  "tasks": [
    {"id": "read", "action": "record"},
    {"id": "check", "action": "noop", "depends_on": ["read"], "delay_ms": 10}
  ]
}
```

| Field | Required | Meaning |
| --- | --- | --- |
| `version` | Yes | Integer 1 |
| `id` | Yes | Workflow identifier |
| `tasks` | Yes | Array of 1 to 128 task objects |
| `tasks[].id` | Yes | Identifier unique within this workflow |
| `tasks[].action` | Yes | Built-in or registered identifier |
| `tasks[].depends_on` | No | Array of unique task identifiers, default empty |
| `tasks[].delay_ms` | No | Integer from 0 through 5000, default 0 |

Identifiers match `[A-Za-z][A-Za-z0-9_-]{0,47}` and are case-sensitive. Booleans do not qualify as integers. References can point forward. Missing parents, repeated dependencies, self-edges and longer cycles invalidate the graph. A task may start only after all its parents have saved successes.

## Actions

- `record` appends the task ID and current attempt number to `attempts.jsonl` and flushes it to disk.
- `noop` performs no task-specific I/O. Checkpoints still apply.

The worker waits for `delay_ms` after the action and before reporting success. This makes the interruption window easy to observe. No action parameters, file paths, import names, commands, environment expansion or expressions are supported. The [Python API](architecture.md) can supply additional action names.

See [parallel.json](../examples/parallel.json) for a join and [three.json](../examples/three.json) for a chain.
