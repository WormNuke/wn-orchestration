"""Kill a real CLI process and inspect its records after a separate resume."""

import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path("demo-run")
LOG = ROOT / "attempts.jsonl"


def command(verb: str) -> list[str]:
    return [
        sys.executable,
        "-I",
        "-B",
        "-m",
        "wn_orchestration",
        verb,
        "examples/three.json",
        "--work",
        ROOT.name,
    ]


def attempts() -> list[dict]:
    return [json.loads(line) for line in LOG.read_text(encoding="utf-8").splitlines()]


def main() -> None:
    if ROOT.exists() or ROOT.is_symlink():
        raise SystemExit("demo-run already exists. Run in a fresh directory.")
    expected = [{"task": "one", "attempt": 1}, {"task": "two", "attempt": 1}]
    with subprocess.Popen(command("run")) as first:
        try:
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                if first.poll() is not None:
                    raise RuntimeError(
                        f"runner exited before interruption (exit {first.returncode})"
                    )
                if LOG.exists() and LOG.read_bytes().count(b"\n") == 2 and attempts() == expected:
                    break
                try:
                    first.wait(timeout=0.01)
                except subprocess.TimeoutExpired:
                    pass
            else:
                raise RuntimeError("did not observe task two in time")
        finally:
            if first.poll() is None:
                first.kill()
                first.wait(timeout=5)
    before = json.loads(subprocess.check_output(command("status"), timeout=15))
    states = {key: row["status"] for key, row in before["tasks"].items()}
    if (
        first.returncode == 0
        or states != {"one": "completed", "two": "running", "three": "pending"}
        or attempts() != expected
    ):
        raise RuntimeError("unexpected state after termination")
    print(f"Stopped pid={first.pid} exit={first.returncode}, saved={states}", flush=True)
    with subprocess.Popen(command("resume"), stdout=subprocess.PIPE) as second:
        try:
            output, _ = second.communicate(timeout=20)
        except subprocess.TimeoutExpired:
            second.kill()
            second.communicate()
            raise
        if second.returncode:
            raise RuntimeError("resume failed")
    result = json.loads(output)
    expected.extend([{"task": "two", "attempt": 2}, {"task": "three", "attempt": 1}])
    if attempts() != expected or any(
        row["status"] != "completed" for row in result["tasks"].values()
    ):
        raise RuntimeError("recovery evidence mismatch")
    print(f"Resumed pid={second.pid} exit={second.returncode}, all completed")
    print(LOG.read_text(encoding="utf-8"), end="")


if __name__ == "__main__":
    main()
