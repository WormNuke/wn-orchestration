# Three offline applications

Start in a fresh directory with the [wheel installed](../README.md) and the supplied `examples/` folder. Run each Python script from that directory. The scripts register trusted functions that correspond to their JSON graphs. The general-purpose CLI knows only `record` and `noop`, so it cannot execute these custom graphs on its own.

```sh
python -I -B examples/ml_workflow.py
python -I -B examples/genai_prep_workflow.py
python -I -B examples/swe_workflow.py
```

Each script prints JSON and creates a separate run directory. Inspect the outputs before repeating a demo in a fresh directory. Reusing an existing run name for a new run is rejected.

## Fit a model on synthetic data

[Python actions](../examples/ml_workflow.py) · [Graph](../examples/ml_workflow.json)

The example generates 120 seeded observations on a noisy straight line. It fits the feature mean and standard deviation on the first 96 observations, applies the transform to both partitions, then fits a one-variable ordinary least squares model. The final task scores predictions on the remaining 24 observations.

Open `run-ml/artifacts/evaluation_report.json`. The reference run gives RMSE 0.7546 and R² 0.9726. Coefficients use the standardized feature. These numbers describe one synthetic dataset and do not measure the scheduler. The example uses Python arithmetic and statistics. It requires no external ML library.

## Prepare a context bundle for generative AI

[Python actions](../examples/genai_prep_workflow.py) · [Graph](../examples/genai_prep_workflow.json)

```mermaid
flowchart LR
    D[Three synthetic documents] --> N[Normalize text]
    D --> P[Check selected secret patterns]
    N --> B[Hash and bundle chunks]
    P --> B
    B --> M[Write manifest]
```

Two workers can normalize text and check the input concurrently. Bundling waits for both outcomes. Each chunk carries the SHA-256 of its normalized UTF-8 text. The manifest in `run-genai/artifacts/execution_manifest.json` records the digest of the exact `context_bundle.json` bytes. It reports `llm_executed: false` and zero network calls.

The token count is a word-based estimate. Anyone who can replace both the bundle and manifest can also replace their hashes. The regular expression illustrates a policy gate and can miss secrets. Use synthetic documents only. The workflow stops before embedding, retrieval or generation.

## Recover a parallel engineering workflow

[Python actions](../examples/swe_workflow.py) · [Graph](../examples/swe_workflow.json)

The script writes a copy of a trusted addition function and parses its syntax. Three checks become eligible together. One checks line length, another looks for a few disallowed strings, and the unit check simulates a fixture failure on its first attempt. The unit check calls the trusted function directly. It never executes a workspace file.

The first invocation saves both successful siblings and leaves the report pending. The script verifies which task failed, resumes in the same process and checks the result of adding 2 and 3. The final report joins all three results.

| Task | Attempts |
| --- | ---: |
| `validate_project` | 1 |
| `lint_check` | 1 |
| `security_scan` | 1 |
| `unit_check` | 2 |
| `aggregate_report` | 1 |

Inspect `run-swe/artifacts/ci_summary.json`. Independent checks can appear in different orders. The callback log spans both invocations in this script. It is separate from the engine's persisted state. The sample checks illustrate dependency handling and do not constitute a security audit.

## Short portfolio demonstration

With the wheel installed, run the following in a fresh directory containing `examples/`.

```sh
python -I -B examples/recover.py
python -m wn_orchestration status examples/three.json --work demo-run --format text
python -I -B examples/swe_workflow.py
```

1. Point out the two process IDs and the saved states at termination. Task one was complete, task two was running and task three was pending.
2. Compare `demo-run/attempts.jsonl` with the final checkpoint. Task one appears once. Task two appears twice because it recorded an effect before its success was saved.
3. Show the engineering report. The failed check retried and both successful siblings kept their results. Explain why external effects need deduplication before retry.

The separate [recovery guide](recovery.md) describes the limits of these guarantees. Provider integrations, agent execution and deployment services remain outside the package.
