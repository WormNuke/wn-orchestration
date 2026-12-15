# Recovery semantics

The latest valid `state.json` determines what resumes. `attempts.jsonl` is a separate observation made by the `record` action. The scheduler never uses the log to infer success.

| Saved status | Meaning | On explicit resume |
| --- | --- | --- |
| `pending` | Awaiting dispatch, possibly after invalidation | Schedule after prerequisites |
| `running` | Dispatch persisted, outcome unknown | Issue a new attempt |
| `failed` | Worker reported an exception | Retry the task |
| `completed` | Success persisted | Skip unless explicitly invalidated |

An attempt counts a recorded dispatch. A crash may occur before a worker starts, during a handler or after it returns but before the success is saved. A running record alone cannot prove the worker is still alive. The OS writer lock prevents concurrent execution in the same workspace. A terminated process releases the lock. Leave the lock file in place. Its presence does not mean a writer is active. If the file is missing, resume raises `StateError` and the CLI exits with code 3. The runner refuses to create a replacement because another writer could still hold the original lock. Preserve the directory, verify that all writers have exited and reconcile side effects before restoring a complete backup or starting a fresh run.

## Crash consistency

The coordinator writes and flushes a temporary file in the run directory, calls `fsync`, then atomically replaces the snapshot. On POSIX it also syncs the parent directory. A killed process can leave an unused `.pending-*` file. Recovery reads only `state.json`. If the initial snapshot was never created, inspect the directory and choose a fresh workspace. Filesystem durability under power loss is platform-dependent.

Resume checks the schema, workflow ID, definition digest, exact task set, attempt counters, legal statuses and parent completion. Object field order and whitespace can change. Array order and explicitly adding defaults can change the digest. Schema 2 adds `checkpoint_sha256` over the compact key-sorted JSON object excluding that field. SHA-256 checks integrity against accidental edits. It is unkeyed and provides no authentication. A writer can replace both the state and its digest, roll back to an older snapshot, or substitute a structurally valid schema 1 file. Schema 1 has only definition and structural checks. It remains readable and upgrades on the next actual checkpoint write. A plain resume of a completed run does not rewrite it. There is no background retry. Each invocation schedules any given unfinished task at most once. Attempt counters stop at 1,000,000. Resume refuses the whole plan before invalidating saved successes or starting work if any task that would run has exhausted its counter.

On Windows, readers that hold `state.json` open can block atomic replacement. The coordinator retries replacement with bounded backoff for about five seconds, then reports a storage error. Close any viewer holding the file, inspect the saved snapshot and reconcile possible effects before resuming. Use `status` for short reads.

Ctrl+C signals cooperative cancellation. Built-in waits wake promptly. A running custom handler can delay shutdown. Abrupt termination may leave a partial final log line. Never treat the log and snapshot as a single transaction.

## Incremental execution

Use `resume --rerun TASK` when a trusted input or handler has changed without changing the workflow definition. All selected IDs must exist. The runner marks each selected task and its transitive descendants pending in one atomic write, retaining attempt counters. Other saved successes survive. A join runs again even when only one parent is invalidated. Unfinished tasks elsewhere also remain eligible for normal recovery.

After an interruption, use plain `resume` to finish the saved plan. Specifying `--rerun` again deliberately invalidates that branch again. The runner cannot discover changes to files read by custom code. A changed workflow digest always requires the original definition or a fresh workspace.

## External effects

There is no universal exactly-once guarantee. For an external write, use a durable deduplication key scoped to a logical run and task. Reuse it across attempts, check the destination before replay and reconcile ambiguous outcomes manually. If a handler cannot safely retry, review its effects before invoking `resume`.

Run `python -I -B examples/recover.py` with the wheel installed to observe a real kill and replay. Run from a fresh directory containing `examples/` each time. The demo deliberately leaves the records available for inspection.
