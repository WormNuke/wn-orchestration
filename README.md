# WN Orchestration

**0.1.0 · Python 3.11+ · Windows and Linux · [MIT](LICENSE)**

When a local pipeline stops halfway through, restarting everything can repeat expensive work. WN Orchestration records each task's progress on disk. A new process can verify the workflow, skip saved successes and retry unfinished tasks.

The runner is designed for Python developers who need to resume local task graphs, including data preparation jobs, evaluation runs and offline automation. You supply a JSON dependency graph and, for application work, a registry of trusted functions.

The engine schedules work and saves checkpoints. The optional ML example fits a small regression model in pure Python. The generative AI example prepares documents without invoking a model. The engine has no training runtime, provider client or agent framework.

The runner uses the Python standard library. It needs no daemon, database, network connection or credentials. Its CLI accepts two small, built-in actions. Applications can register their own trusted Python functions through the API.

[Watch a workflow recover](docs/examples.md#short-portfolio-demonstration) · [CLI reference](docs/cli.md) · [Python API](docs/architecture.md#public-python-api)

## Install and try it offline

Use Python 3.11 or newer with `venv`, `ensurepip` and `pip`. To install directly from [GitHub Releases](https://github.com/WormNuke/wn-orchestration/releases/tag/v0.1.0) in an active virtual environment, run this command while online.

```sh
python -m pip install --no-deps https://github.com/WormNuke/wn-orchestration/releases/download/v0.1.0/wn_orchestration-0.1.0-py3-none-any.whl
```

For offline installation and the examples, download the [wheel](https://github.com/WormNuke/wn-orchestration/releases/download/v0.1.0/wn_orchestration-0.1.0-py3-none-any.whl) and [source archive](https://github.com/WormNuke/wn-orchestration/releases/download/v0.1.0/wn_orchestration-0.1.0.tar.gz) into `dist/`. [Verify the checksums](docs/release.md) before installing. Extract the source archive and copy its `examples/` folder alongside `dist/`. The wheel contains the runtime and its metadata. From a source checkout, you can instead build both files with `uv build --offline` using uv 0.13.10.

**Windows PowerShell**

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --no-index --no-deps .\dist\wn_orchestration-0.1.0-py3-none-any.whl
.\.venv\Scripts\Activate.ps1
```

If activation is unavailable, use `.\.venv\Scripts\python.exe` in place of `python` below.

**Linux**

```sh
python3 -m venv .venv
.venv/bin/python -m pip install --no-index --no-deps dist/wn_orchestration-0.1.0-py3-none-any.whl
. .venv/bin/activate
```

**Both platforms**

```sh
python -m wn_orchestration validate examples/parallel.json
python -m wn_orchestration run examples/parallel.json --workers 2
python -m wn_orchestration status examples/parallel.json --format text
python -m wn_orchestration resume examples/parallel.json --rerun left --format summary
python -I -B examples/recover.py
```

The first workflow runs `left` and `right` before `join`. It creates `wn-run/`. A plain resume of a finished run writes nothing. Selecting `--rerun left` repeats `left` and `join` while keeping the saved success for `right`. The summary will show three completed tasks and five cumulative attempts. The installed `wn-orchestration` command accepts the same arguments as `python -m wn_orchestration`.

## See recovery happen

The last command creates `demo-run/`, starts a process and waits until task two records its first attempt. It kills that process, reads the checkpoint from a fresh process, then starts another process to resume. The script checks the entire independent `demo-run/attempts.jsonl` file.

```jsonl
{"task": "one", "attempt": 1}
{"task": "two", "attempt": 1}
{"task": "two", "attempt": 2}
{"task": "three", "attempt": 1}
```

Task one had a durable completion checkpoint. Task two had already written a record when execution stopped, so the second attempt produced another record. This illustrates why actions with external effects need an idempotency strategy. See [recovery semantics](docs/recovery.md).

## Try the applications

Run these scripts with the installed interpreter. Each creates a fresh workspace and prints its results.

```sh
python -I -B examples/ml_workflow.py
python -I -B examples/genai_prep_workflow.py
python -I -B examples/swe_workflow.py
```

| Application | What to inspect |
| --- | --- |
| Synthetic machine learning | Regression fitted on 96 training samples and evaluated on 24 held-out samples |
| Generative AI preparation | Three normalized documents, chunk hashes and a manifest confirming no model execution |
| Software engineering | Three independent checks and a deliberate failure. Only the failed check retries before the report runs. |

See the [example guide and short portfolio demo](docs/examples.md) for the expected results and output files.

## Register an action

Save this definition as `local.json` in a fresh directory.

```json
{"version":1,"id":"local","tasks":[{"id":"inspect","action":"count"}]}
```

```python
from wn_orchestration import Context, execute, summarize

def count(ctx: Context) -> None:
    print(ctx.task, ctx.attempt, sum(range(10)))

registry = {"count": count}
snapshot = execute("local.json", "local-run", actions=registry)
print(summarize(snapshot))
```

Handlers complete synchronously, return `None` and raise on failure. Use the same registry to resume. See the [Python API](docs/architecture.md) for the full contract.

## How it works

```mermaid
flowchart LR
    CLI[CLI or Python API] --> V[Validate JSON and action names]
    V --> P[Sorted dependency layers]
    P --> C[Coordinator with writer lock]
    C <-->|Load or replace| S[(state.json)]
    C -->|Ready tasks| W[Worker threads]
    W -->|Outcome| C
    W -->|record action| A[(attempts.jsonl)]
```

Each run directory contains `state.json` and `writer.lock`. Only the `record` action appends to `attempts.jsonl`. The coordinator checks the workflow digest and, for schema 2, the checkpoint digest. It saves dispatch before starting work and records outcomes as they arrive. Ready tasks take free slots without waiting for unrelated work. The scheduler prioritizes earlier layers, then task IDs. Concurrent completion timing can change which tasks are ready. Use `--workers auto` for a CPU-based limit of up to eight workers, or leave the default at one.

## Compatibility

| Environment | Coverage |
| --- | --- |
| Python | Minimum 3.11. The [CI matrix](https://github.com/WormNuke/wn-orchestration/actions/workflows/ci.yml) covers CPython 3.11 and 3.14 on Windows and Linux. |
| Windows | Junction and hard-link checks passed. Symbolic link creation may require privileges. |
| Linux | Tested in a network-disabled container, including symbolic links and SIGINT. |
| macOS | Untested |
| Storage | Trusted local filesystems only. Keep plaintext workspaces private. |

Workflow version 1 and checkpoint schema 2 are current. The runner can read earlier schema 1 checkpoints. See [recovery](docs/recovery.md) for upgrade behavior and [security](SECURITY.md) for path checks and trust assumptions.

## Scope

Use this release for small workflows on a trusted local filesystem. It offers no distributed scheduling, remote execution, arbitrary command runner, external effect transaction, inference service or exactly-once guarantee. The workflow cannot select executable code or output paths. Registered Python functions run with the application's full privileges.

**External side effects.** The runner makes no promise about effects outside its own files. A task interrupted after its side effect but before its success was saved runs again, so a sent message, a written file or an API call can repeat. Use idempotency keys or check the destination before replay.

## Security boundaries

The parser treats workflow JSON as untrusted input. It rejects unknown actions, commands, imports and output path fields. The runner checks file size, graph, worker and path limits before executing tasks. Registered Python handlers are trusted application code. They run with full process permissions, without a sandbox or hard timeout. Keep plaintext checkpoints and logs private. SHA-256 checks detect accidental changes. They cannot authenticate the writer or prevent malicious replacement or rollback. The OS lock coordinates cooperating processes only. See [SECURITY.md](SECURITY.md).

## Extending

Extend the runner by registering named actions. Pass the same registrations to every `validate`, `execute` and `status` call. Possible directions, such as retry policies, inspection tooling and artifact manifests, are in the [roadmap](docs/roadmap.md) without dates or commitments.

## Further reading

- [CLI and troubleshooting](docs/cli.md) · [Workflow format](docs/workflow.md)
- [Architecture and Python API](docs/architecture.md) · [Recovery](docs/recovery.md)
- [Security model and reporting](SECURITY.md) · [Acceptance and publication](docs/release.md)
- [Release notes](docs/release-notes.md) · [Changelog](CHANGELOG.md) · [Roadmap](docs/roadmap.md)
- [Contributing](CONTRIBUTING.md) · [Code of conduct](CODE_OF_CONDUCT.md) · [Citation](CITATION.cff)
