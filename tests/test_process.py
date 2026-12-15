"""Real process boundaries, using only the installed runner and synthetic state."""

import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from wn_orchestration import Context, StateError, execute, status
from wn_orchestration.storage import Store


def hold(ctx: Context) -> None:
    # Dispatch is durable and the writer lock is held before the action starts.
    Path(f"ready-{ctx.attempt}").touch(exist_ok=False)
    if not ctx.cancelled.wait(timeout=30):
        raise TimeoutError("parent did not interrupt the writer")


ACTIONS = {"hold": hold}


class ProcessTests(unittest.TestCase):
    def test_concurrent_resume_and_lock_release(self):
        with tempfile.TemporaryDirectory() as folder:
            previous = Path.cwd()
            try:
                os.chdir(folder)
                Path("flow.json").write_text(
                    json.dumps(
                        {
                            "version": 1,
                            "id": "race",
                            "tasks": [
                                {"id": "long", "action": "hold"},
                                {"id": "next", "action": "record", "depends_on": ["long"]},
                            ],
                        }
                    )
                )
                for attempt, command in enumerate(("run", "resume"), 1):
                    with self.subTest(command=command):
                        self._interrupt_writer(command, attempt)
                    with Store("wn-run").writer(create=False):
                        rows = status("flow.json", actions=ACTIONS)["tasks"]
                        self.assertEqual(rows["long"], {"status": "running", "attempts": attempt})
                        self.assertEqual(rows["next"], {"status": "pending", "attempts": 0})
            finally:
                os.chdir(previous)

    def _interrupt_writer(self, command, attempt):
        args = [sys.executable, "-B", str(Path(__file__).resolve()), command]
        with subprocess.Popen(args, stderr=subprocess.PIPE) as writer:
            try:
                ready = Path(f"ready-{attempt}")
                deadline = time.monotonic() + 15
                while not ready.is_file():
                    if writer.poll() is not None:
                        self.fail(f"writer exited before readiness: {writer.stderr.read()!r}")
                    if time.monotonic() >= deadline:
                        self.fail(f"writer never signalled readiness for {command}")
                    try:
                        writer.wait(timeout=0.02)
                    except subprocess.TimeoutExpired:
                        pass
                before = status("flow.json", actions=ACTIONS)
                with self.assertRaisesRegex(StateError, "lock"):
                    execute("flow.json", resume=True, actions=ACTIONS)
                self.assertEqual(status("flow.json", actions=ACTIONS), before)
                if os.name == "posix" and command == "resume":
                    writer.send_signal(signal.SIGINT)
                    self.assertEqual(writer.wait(timeout=3), 130)
                else:
                    writer.kill()
                    self.assertNotEqual(writer.wait(timeout=5), 0)
            finally:
                if writer.poll() is None:
                    writer.kill()
                    writer.wait()


if __name__ == "__main__":
    try:
        execute("flow.json", resume=sys.argv[1] == "resume", actions=ACTIONS)
    except KeyboardInterrupt:
        raise SystemExit(130) from None
