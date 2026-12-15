"""Offline deterministic Machine Learning workflow using WN Orchestration (stdlib only)."""

from __future__ import annotations

import csv
import json
import math
import random
import statistics
from pathlib import Path

from wn_orchestration import Context, execute


def run_example() -> dict:
    artifacts = Path("run-ml") / "artifacts"
    raw_csv = artifacts / "synthetic.csv"
    prep_json = artifacts / "preprocessed.json"
    model_json = artifacts / "model.json"
    report_json = artifacts / "evaluation_report.json"

    def generate_data(ctx: Context) -> None:
        artifacts.mkdir(exist_ok=ctx.attempt > 1)
        if artifacts.resolve() != Path.cwd().resolve() / artifacts:
            raise ValueError("unexpected artifact directory link")
        if raw_csv.is_symlink() or (raw_csv.exists() and raw_csv.stat().st_nlink != 1):
            raise ValueError("unexpected artifact file link")
        rng = random.Random(20261215)
        with raw_csv.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh)
            writer.writerow(["x", "y"])
            for i in range(120):
                x = round(i * 0.25, 4)
                y = round(2.5 * x + 7.0 + rng.gauss(0.0, 0.8), 4)
                writer.writerow([x, y])

    def preprocess_data(ctx: Context) -> None:
        rows = []
        with raw_csv.open("r", encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                rows.append((float(row["x"]), float(row["y"])))
        # Fit the transform on the training partition only.
        split = int(len(rows) * 0.8)
        xs = [x for x, _ in rows[:split]]
        mean_x = statistics.fmean(xs)
        std_x = statistics.pstdev(xs) or 1.0
        norm = [((x - mean_x) / std_x, y) for x, y in rows]
        prep_json.write_text(
            json.dumps(
                {
                    "mean_x": round(mean_x, 6),
                    "std_x": round(std_x, 6),
                    "train": norm[:split],
                    "test": norm[split:],
                },
                sort_keys=True,
            ),
            encoding="utf-8",
        )

    def fit_model(ctx: Context) -> None:
        data = json.loads(prep_json.read_text(encoding="utf-8"))
        train = data["train"]
        mx = statistics.fmean(p[0] for p in train)
        my = statistics.fmean(p[1] for p in train)
        num = sum((x - mx) * (y - my) for x, y in train)
        den = sum((x - mx) ** 2 for x, _ in train) or 1.0
        slope = num / den
        intercept = my - slope * mx
        model_json.write_text(
            json.dumps(
                {"slope": round(slope, 6), "intercept": round(intercept, 6)}, sort_keys=True
            ),
            encoding="utf-8",
        )

    def evaluate_report(ctx: Context) -> None:
        data = json.loads(prep_json.read_text(encoding="utf-8"))
        model = json.loads(model_json.read_text(encoding="utf-8"))
        test = data["test"]
        preds = [model["slope"] * x + model["intercept"] for x, _ in test]
        actuals = [y for _, y in test]
        mse = statistics.fmean((a - p) ** 2 for a, p in zip(actuals, preds))
        mean_y = statistics.fmean(actuals)
        ss_tot = sum((a - mean_y) ** 2 for a in actuals) or 1.0
        ss_res = sum((a - p) ** 2 for a, p in zip(actuals, preds))
        report = {
            "workflow": ctx.workflow,
            "samples_train": len(data["train"]),
            "samples_test": len(test),
            "slope_z": model["slope"],
            "intercept_z": model["intercept"],
            "mse": round(mse, 4),
            "rmse": round(math.sqrt(mse), 4),
            "r2": round(1.0 - ss_res / ss_tot, 6),
        }
        report_json.write_text(json.dumps(report, indent=2, sort_keys=True), encoding="utf-8")

    actions = {
        "generate_data": generate_data,
        "preprocess_data": preprocess_data,
        "fit_model": fit_model,
        "evaluate_report": evaluate_report,
    }
    state = execute("examples/ml_workflow.json", "run-ml", workers=1, actions=actions)
    return {
        "state": state,
        "report": json.loads(report_json.read_text(encoding="utf-8")),
    }


if __name__ == "__main__":
    out = run_example()
    print(json.dumps(out["report"], indent=2))
