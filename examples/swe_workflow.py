"""Run three checks in parallel and recover from a simulated fixture failure."""

from __future__ import annotations

import ast
import inspect
import json
from pathlib import Path
from queue import SimpleQueue

from wn_orchestration import Context, TaskError, execute, status


def add(a: int, b: int) -> int:
    return a + b


def run_example() -> dict:
    proj = Path("run-swe") / "artifacts"
    sample_py = proj / "calc.py"
    report_path = proj / "ci_summary.json"
    call_log: SimpleQueue[tuple[str, int]] = SimpleQueue()

    def validate_project(ctx: Context) -> None:
        call_log.put((ctx.task, ctx.attempt))
        proj.mkdir(exist_ok=ctx.attempt > 1)
        if proj.resolve() != Path.cwd().resolve() / proj:
            raise ValueError("unexpected artifact directory link")
        if sample_py.is_symlink() or (sample_py.exists() and sample_py.stat().st_nlink != 1):
            raise ValueError("unexpected artifact file link")
        sample_py.write_text(inspect.getsource(add), encoding="utf-8")
        ast.parse(sample_py.read_text(encoding="utf-8"))

    def lint_check(ctx: Context) -> None:
        call_log.put((ctx.task, ctx.attempt))
        lines = sample_py.read_text(encoding="utf-8").splitlines()
        if any(len(line) > 100 for line in lines):
            raise RuntimeError("line length exceeded")
        (proj / "lint.json").write_text(
            json.dumps({"ok": True, "lines": len(lines)}), encoding="utf-8"
        )

    def unit_check(ctx: Context) -> None:
        call_log.put((ctx.task, ctx.attempt))
        # Simulate a deterministic transient failure on attempt 1 to demonstrate resumable recovery.
        if ctx.attempt == 1:
            raise RuntimeError("simulated transient test fixture error on attempt 1")
        # Test the trusted function directly. Never execute files from a workspace.
        if add(2, 3) != 5:
            raise ValueError("addition check failed")
        (proj / "unit.json").write_text(json.dumps({"ok": True, "passed": 1}), encoding="utf-8")

    def security_scan(ctx: Context) -> None:
        call_log.put((ctx.task, ctx.attempt))
        src = sample_py.read_text(encoding="utf-8")
        banned = [tok for tok in ("eval(", "subprocess", "os.system") if tok in src]
        if banned:
            raise RuntimeError(f"disallowed call: {banned}")
        (proj / "security.json").write_text(
            json.dumps({"ok": True, "findings": 0}), encoding="utf-8"
        )

    def aggregate_report(ctx: Context) -> None:
        call_log.put((ctx.task, ctx.attempt))
        calls = []
        while not call_log.empty():
            task, attempt = call_log.get_nowait()
            calls.append({"task": task, "attempt": attempt})
        summary = {
            "workflow": ctx.workflow,
            "lint": json.loads((proj / "lint.json").read_text(encoding="utf-8")),
            "unit": json.loads((proj / "unit.json").read_text(encoding="utf-8")),
            "security": json.loads((proj / "security.json").read_text(encoding="utf-8")),
            "call_log": calls,
        }
        report_path.write_text(json.dumps(summary, indent=2, sort_keys=True), encoding="utf-8")

    actions = {
        "validate_project": validate_project,
        "lint_check": lint_check,
        "unit_check": unit_check,
        "security_scan": security_scan,
        "aggregate_report": aggregate_report,
    }

    try:
        execute("examples/swe_workflow.json", "run-swe", workers=3, actions=actions)
    except TaskError:
        rows = status("examples/swe_workflow.json", "run-swe", actions=actions)["tasks"]
        if {k for k, row in rows.items() if row["status"] == "failed"} != {"unit_check"}:
            raise
    else:
        raise RuntimeError("expected the fixture failure")

    resumed_state = execute(
        "examples/swe_workflow.json", "run-swe", resume=True, workers=3, actions=actions
    )
    return {
        "first_run_failed_as_expected": True,
        "resumed_state": resumed_state,
        "summary": json.loads(report_path.read_text(encoding="utf-8")),
    }


if __name__ == "__main__":
    out = run_example()
    print(json.dumps(out["summary"], indent=2))
