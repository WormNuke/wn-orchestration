# WN Orchestration 0.1.0

**Local workflow execution and recovery · Python 3.11+ · [MIT](../LICENSE)**

This first standalone version runs small local task graphs and preserves progress across process termination. Applications can register synchronous Python actions. The CLI includes two synthetic actions for learning and testing.

## Installation

Download the [wheel and checksums](https://github.com/WormNuke/wn-orchestration/releases/tag/v0.1.0) for offline installation. The source archive contains the examples and tests. See the [installation instructions](../README.md) for both platforms.

## Try it

Follow the [offline quickstart](../README.md). Run `python -I -B examples/recover.py` to see a completed first task survive a forced shutdown. Inspect `demo-run/state.json` and `demo-run/attempts.jsonl` separately. Use [parallel.json](../examples/parallel.json) to test an independent pair and a join.

## Scope

The [application examples](examples.md) fit and evaluate a synthetic regression model, prepare a context bundle without inference and retry a failed engineering check. These functions live outside the engine. The core includes no model runtime, provider client, agent framework or arbitrary command execution. The [roadmap](roadmap.md) describes possible applications.

## Compatibility and limits

- Requires Python 3.11 or newer and a trusted local filesystem. No additional runtime packages are required.
- Workflow schema 1 and checkpoint schema 2. Older schema 1 checkpoints remain readable.
- Up to 128 tasks, eight threads and one writer per workspace. Failures stop new dispatch. Resume retries any unfinished task. Select `--rerun` to invalidate a branch, `--workers auto` to size the pool and `--format summary` for compact JSON.
- Missing writer locks produce a structured state error without recreating the lock. Resume checks attempt limits before starting any selected work.
- The three application examples support Windows short names in the working directory and reject links that redirect their artifact directories.
- External effects may repeat. There is no distributed execution, built-in inference, remote API or automatic retry service.

The engine checks file identity on reads and log appends. Windows snapshot replacement retries short sharing conflicts. Checkpoints use unauthenticated SHA-256 checksums. Run only trusted handlers in a private workspace. See [release verification](release.md) for the artifact names and reproducible checks.
