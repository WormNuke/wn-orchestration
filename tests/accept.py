"""Install the wheel in a fresh environment and exercise it away from the checkout."""

import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def verify_examples(root: Path) -> None:
    """Check actual artifacts and independently observed callback counts."""

    def artifact(run: str, name: str) -> Path:
        return root / run / "artifacts" / name

    metrics = json.loads(artifact("run-ml", "evaluation_report.json").read_bytes())
    if (metrics["samples_train"], metrics["samples_test"]) != (96, 24) or not (
        0.95 < metrics["r2"] <= 1 and 0 < metrics["rmse"] < 1
    ):
        raise RuntimeError("unexpected regression split or held-out scores")
    bundle = artifact("run-genai", "context_bundle.json").read_bytes()
    manifest = json.loads(artifact("run-genai", "execution_manifest.json").read_bytes())
    chunks = json.loads(bundle)["chunks"]
    if (
        len(chunks) != 3
        or not manifest["policy_verified"]
        or manifest["llm_executed"]
        or manifest["network_calls"] != 0
        or hashlib.sha256(bundle).hexdigest() != manifest["context_sha256"]
        or any(hashlib.sha256(c["text"].encode()).hexdigest() != c["sha256"] for c in chunks)
    ):
        raise RuntimeError("context checks failed")
    report = json.loads(artifact("run-swe", "ci_summary.json").read_bytes())
    calls = [(c["task"], c["attempt"]) for c in report["call_log"]]
    expected = [
        (name, 1)
        for name in (
            "validate_project",
            "unit_check",
            "lint_check",
            "security_scan",
            "aggregate_report",
        )
    ]
    if (
        sorted(calls) != sorted([*expected, ("unit_check", 2)])
        or calls[-2:] != [("unit_check", 2), ("aggregate_report", 1)]
        or not all(report[key]["ok"] for key in ("lint", "unit", "security"))
    ):
        raise RuntimeError("unexpected engineering retries or results")
    print("Verified regression metrics, context digests and engineering retry log", flush=True)


def main() -> None:
    print(platform.system(), platform.machine(), platform.python_version(), flush=True)
    base = Path(__file__).resolve().parents[1]
    (wheel,) = (base / "dist").glob("wn_orchestration-0.1.0-*.whl")
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        env = dict(
            os.environ,
            PIP_CONFIG_FILE=os.devnull,
            PIP_NO_INDEX="1",
            PIP_DISABLE_PIP_VERSION_CHECK="1",
            PYTHONNOUSERSITE="1",
        )
        env.pop("PYTHONPATH", None)
        env.pop("PYTHONHOME", None)

        def run(*args: str | Path) -> None:
            subprocess.run(args, cwd=root, env=env, check=True, timeout=120)

        shutil.copytree(base / "examples", root / "examples")
        shutil.copytree(base / "tests", root / "tests")
        shutil.copyfile(wheel, root / wheel.name)
        run(sys.executable, "-I", "-m", "venv", "env")
        binary = root / "env" / ("Scripts" if os.name == "nt" else "bin")
        suffix = ".exe" if os.name == "nt" else ""
        python = binary / ("python" + suffix)
        cli = binary / ("wn-orchestration" + suffix)
        run(
            python,
            "-I",
            "-m",
            "pip",
            "install",
            "--no-index",
            "--no-deps",
            "--no-cache-dir",
            wheel.name,
        )
        run(python, "-I", "-m", "pip", "check")
        run(python, "-I", "-B", "-m", "unittest", "discover", "-s", "tests", "-v")
        run(cli, "validate", "examples/parallel.json")
        run(cli, "run", "examples/parallel.json", "--workers", "2")
        run(cli, "status", "examples/parallel.json", "--format", "text")
        run(cli, "resume", "examples/parallel.json")
        run(
            cli,
            "resume",
            "examples/parallel.json",
            "--workers",
            "auto",
            "--rerun",
            "left",
            "--format",
            "summary",
        )
        run(python, "-I", "-B", "examples/recover.py")
        for script in ("ml_workflow.py", "genai_prep_workflow.py", "swe_workflow.py"):
            run(python, "-I", "-B", "examples/" + script)
        verify_examples(root)
        print("Offline wheel acceptance passed", flush=True)


if __name__ == "__main__":
    main()
