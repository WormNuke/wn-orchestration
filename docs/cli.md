# CLI reference and troubleshooting

Run from a trusted local directory with the wheel installed. Use `wn-orchestration --help` for command discovery. `python -m wn_orchestration` is equivalent.

```text
wn-orchestration validate FILE [--format json|text]
wn-orchestration run FILE [--work NAME] [--workers N] [--format FORMAT]
wn-orchestration status FILE [--work NAME] [--format FORMAT]
wn-orchestration resume FILE [--work NAME] [--workers N] [--rerun TASK]... [--format FORMAT]
```

| Command | Behavior |
| --- | --- |
| `validate` | Print sorted dependency layers without creating files |
| `run` | Create a fresh workspace and execute |
| `status` | Verify the definition and read the last checkpoint, even during execution |
| `resume` | Acquire the writer lock, check the snapshot and process unfinished tasks |

`FILE` is a relative path ending in lowercase `.json`. Use up to eight components separated by slashes or backslashes. `NAME` is a single child directory name, default `wn-run`. Components use 1 to 80 ASCII letters, digits, underscores, hyphens or dots. Avoid leading or trailing dots and Windows device names. Absolute paths, parent references, symlinks, reparse points and multiply linked files are refused.

`N` ranges from 1 to 8, default 1. `auto` uses the process CPU count where available, otherwise the host CPU count, capped at eight with a fallback of one. You may change it on resume.

`--format json` is the default. `text` shows readable layers or a saved task table. `summary` prints compact JSON counts and failed IDs for run, status or resume. Counts reflect the saved snapshot. The attempts count is cumulative across invocations.

```sh
wn-orchestration run examples/parallel.json --workers auto --format text
wn-orchestration resume examples/parallel.json --rerun left --format summary
wn-orchestration status examples/parallel.json --format text
```

Repeat `--rerun` to name multiple roots. Shared descendants run once in that invocation. Use plain resume after a crash. See [incremental execution](recovery.md).

For example, `validate examples/parallel.json` returns `{"layers": [["left", "right"], ["join"]]}`. A snapshot includes `schema`, `workflow`, `sha256`, a state checksum in schema 2 and a `tasks` map with status and attempt count per task. Status succeeds even when the snapshot contains failures.

| Exit | Meaning and response |
| --- | --- |
| 0 | Command succeeded |
| 2 | Usage or workflow error. Inspect the schema and run `validate`. |
| 3 | Path, state, lock or I/O error. Check the directory, permissions, free space and original definition. |
| 4 | Task failed. Inspect the handler and its effects before resuming. |
| 130 | Ctrl+C handled by the runner. Check status before resuming. |

A forced process kill has an OS-specific exit status. An action that raises an I/O exception is a task failure. A coordinator storage error is a state failure.

The [three application scripts](examples.md) supply their own Python action registries. Run them with Python. Passing their JSON to the built-in CLI will produce an unregistered-action error.

## Common problems

- **Workspace exists.** Use `resume` for this logical run. To start another, supply a fresh name such as `--work second-run`.
- **Checkpoint mismatch.** Restore the exact original workflow. Preserve the old workspace while diagnosing. Never change a digest to bypass validation.
- **Workspace lock file missing.** Preserve the directory and inspect the saved state. Never recreate the file while a writer might be active. See [recovery](recovery.md) before starting fresh.
- **Storage error on Windows.** Close tools holding `state.json` open. A reader can prevent atomic replacement. Inspect the last checkpoint and any external effects before retrying.
- **Cannot acquire lock.** Check whether another writer is running. Never delete a lock from a live run. Avoid shared and network-mounted folders.
- **Still running after a crash.** The checkpoint records dispatch. Check external effects before resuming. Each retry increments the saved attempt count.
- **A `.pending-*` file remains.** Recovery ignores unfinished writes. Preserve the workspace for diagnosis and avoid editing the snapshot.
- **The last log line is incomplete.** A kill can interrupt an append. Check the saved snapshot separately.
- **Exit 4 on resume.** Inspect failed task IDs with `status --format summary` and correct the action or environment before another attempt.
- **Module missing.** Confirm `python -m pip show wn-orchestration` uses the interpreter that installed the wheel. The demo uses isolated mode and ignores `PYTHONPATH`.
- **Demo already exists.** Copy `examples/` into a new directory and run the script there with the same installed interpreter.
