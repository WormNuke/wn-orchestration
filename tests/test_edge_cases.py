"""Offline regression tests for workspace and recovery boundaries."""

from __future__ import annotations

import json
import os
import runpy
import shutil
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from wn_orchestration import Context, StateError, TaskError, WorkflowError, execute, status


class EdgeCaseAcceptanceTests(unittest.TestCase):
    def setUp(self) -> None:
        self._orig_cwd = Path.cwd()
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        os.chdir(self.root)

    def tearDown(self) -> None:
        os.chdir(self._orig_cwd)
        # Windows can briefly retain deleted entries after the workers exit.
        for retry in range(6):
            try:
                self._tmp.cleanup()
                return
            except OSError as exc:
                if os.name != "nt" or getattr(exc, "winerror", None) != 145 or retry == 5:
                    raise
                time.sleep(0.01 * 2**retry)

    def _write_wf(self, name: str, spec: dict) -> str:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(spec), encoding="utf-8")
        return name

    @unittest.skipUnless(os.name == "nt", "Windows short names")
    def test_examples_from_short_working_directory(self) -> None:
        import ctypes

        folder = self.root / "Long example directory"
        folder.mkdir()
        short = ctypes.create_unicode_buffer(32768)
        size = ctypes.windll.kernel32.GetShortPathNameW(str(folder), short, len(short))
        self.assertTrue(0 < size < len(short))
        os.chdir(short.value)
        self.assertTrue(Path.cwd().samefile(folder))
        if Path.cwd() == Path.cwd().resolve():
            self.skipTest("short directory aliases unavailable")
        shutil.copytree(Path(__file__).resolve().parents[1] / "examples", "examples")
        for name in ("ml", "genai_prep", "swe"):
            with self.subTest(example=name):
                runpy.run_path(f"examples/{name}_workflow.py")["run_example"]()

    def test_example_retry_rejects_linked_artifacts(self) -> None:
        outside = Path("outside").absolute()
        outside.mkdir()
        link = Path("run-ml/artifacts").absolute()
        link.parent.mkdir()
        if os.name == "nt":
            import _winapi

            _winapi.CreateJunction(str(outside), str(link))
        else:
            link.symlink_to(outside, target_is_directory=True)

        def retry(filename, workspace, *, workers, actions):
            actions["generate_data"](Context("ml", "generate_data", 2, threading.Event()))

        script = Path(__file__).resolve().parents[1] / "examples/ml_workflow.py"
        with patch("wn_orchestration.execute", retry):
            example = runpy.run_path(str(script))
            with self.assertRaisesRegex(ValueError, "unexpected artifact directory link"):
                example["run_example"]()
        self.assertEqual(list(outside.iterdir()), [])

    def test_parallel_failure_and_dependency_propagation(self) -> None:
        wf = self._write_wf(
            "par.json",
            {
                "version": 1,
                "id": "par_fail",
                "tasks": [
                    {"id": "a", "action": "ok"},
                    {"id": "b", "action": "flaky"},
                    {"id": "down", "action": "ok", "depends_on": ["a", "b"]},
                ],
            },
        )
        ran: list[tuple[str, int]] = []

        def ok(ctx: Context) -> None:
            ran.append((ctx.task, ctx.attempt))

        def flaky(ctx: Context) -> None:
            ran.append((ctx.task, ctx.attempt))
            if ctx.attempt == 1:
                raise RuntimeError("boom")

        with self.assertRaises(TaskError):
            execute(wf, "ws-par", workers=2, actions={"ok": ok, "flaky": flaky})

        snap = status(wf, "ws-par", actions={"ok": ok, "flaky": flaky})
        self.assertEqual(snap["tasks"]["a"], {"status": "completed", "attempts": 1})
        self.assertEqual(snap["tasks"]["b"], {"status": "failed", "attempts": 1})
        self.assertCountEqual(ran, [("a", 1), ("b", 1)])
        self.assertEqual(snap["tasks"]["down"], {"status": "pending", "attempts": 0})

        resumed = execute(wf, "ws-par", resume=True, workers=2, actions={"ok": ok, "flaky": flaky})
        self.assertCountEqual(ran, [("a", 1), ("b", 1), ("b", 2), ("down", 1)])
        self.assertEqual(resumed["tasks"]["a"]["attempts"], 1)
        self.assertEqual(resumed["tasks"]["b"]["attempts"], 2)  # retried once
        self.assertEqual(resumed["tasks"]["down"], {"status": "completed", "attempts": 1})

    def test_concurrent_execution_conflict_blocked_by_lock(self) -> None:
        wf = self._write_wf(
            "conc.json",
            {"version": 1, "id": "conc", "tasks": [{"id": "hold", "action": "hold"}]},
        )
        entered = threading.Event()
        release = threading.Event()

        def hold(ctx: Context) -> None:
            entered.set()
            if not release.wait(timeout=15):
                raise TimeoutError("parent did not release writer")

        with ThreadPoolExecutor(max_workers=1) as pool:
            job = pool.submit(execute, wf, "ws-conc", actions={"hold": hold})
            try:
                self.assertTrue(entered.wait(timeout=5))
                with self.assertRaisesRegex(StateError, "lock"):
                    execute(wf, "ws-conc", resume=True, actions={"hold": hold})
            finally:
                release.set()
            self.assertEqual(job.result()["tasks"]["hold"]["status"], "completed")

    def test_corrupted_and_contradictory_state_rejected(self) -> None:
        wf = self._write_wf(
            "corrupt.json",
            {
                "version": 1,
                "id": "corrupt",
                "tasks": [
                    {"id": "p", "action": "noop"},
                    {"id": "c", "action": "noop", "depends_on": ["p"]},
                ],
            },
        )
        execute(wf, "ws-corrupt")
        state_file = self.root / "ws-corrupt" / "state.json"

        # Tampered dependency contradiction: child completed while parent pending
        tampered = json.loads(state_file.read_text(encoding="utf-8"))
        tampered["tasks"]["p"] = {"status": "pending", "attempts": 0}
        tampered["tasks"]["c"] = {"status": "completed", "attempts": 1}
        state_file.write_text(json.dumps(tampered), encoding="utf-8")
        with self.assertRaises(StateError):
            execute(wf, "ws-corrupt", resume=True)

        # Truncated JSON
        state_file.write_text("{truncated", encoding="utf-8")
        with self.assertRaises(StateError):
            execute(wf, "ws-corrupt", resume=True)

    def test_missing_writer_lock_fails_closed(self) -> None:
        wf = self._write_wf(
            "lockloss.json",
            {"version": 1, "id": "lockloss", "tasks": [{"id": "t1", "action": "record"}]},
        )
        execute(wf, "ws-lockloss")
        work = self.root / "ws-lockloss"
        lock = work / "writer.lock"
        lock.unlink()
        before = {p.name: p.read_bytes() for p in work.iterdir()}
        with self.assertRaisesRegex(StateError, "workspace lock file missing"):
            execute(wf, "ws-lockloss", resume=True, rerun=["t1"])
        self.assertFalse(lock.exists())
        self.assertEqual(before, {p.name: p.read_bytes() for p in work.iterdir()})

    def test_workflow_definition_change_blocks_resume(self) -> None:
        wf = self._write_wf(
            "drift.json",
            {"version": 1, "id": "drift", "tasks": [{"id": "t1", "action": "noop"}]},
        )
        execute(wf, "ws-drift")
        self._write_wf(
            "drift.json",
            {
                "version": 1,
                "id": "drift",
                "tasks": [
                    {"id": "t1", "action": "noop"},
                    {"id": "t2", "action": "noop", "depends_on": ["t1"]},
                ],
            },
        )
        with self.assertRaises(StateError):
            execute(wf, "ws-drift", resume=True)

    def test_resource_limits_enforced(self) -> None:
        wf_ok = self._write_wf(
            "lim.json",
            {"version": 1, "id": "lim", "tasks": [{"id": "t1", "action": "noop"}]},
        )
        with self.assertRaises(WorkflowError):
            execute(wf_ok, "ws-lim1", workers=9)

        wf_129 = self._write_wf(
            "too_many.json",
            {
                "version": 1,
                "id": "many",
                "tasks": [{"id": f"t{i}", "action": "noop"} for i in range(129)],
            },
        )
        with self.assertRaises(WorkflowError):
            execute(wf_129, "ws-lim2")

        wf_delay = self._write_wf(
            "bad_delay.json",
            {
                "version": 1,
                "id": "bad_delay",
                "tasks": [{"id": "t1", "action": "noop", "delay_ms": 5001}],
            },
        )
        with self.assertRaises(WorkflowError):
            execute(wf_delay, "ws-lim3")

    def test_unauthorized_filesystem_destinations_blocked(self) -> None:
        wf = self._write_wf(
            "safe.json",
            {"version": 1, "id": "safe", "tasks": [{"id": "t1", "action": "noop"}]},
        )
        for bad_ws in ("../escape", "sub/dir", "NUL", "CON", "bad."):
            with self.assertRaises(StateError, msg=f"workspace {bad_ws!r} should be rejected"):
                execute(wf, bad_ws)
        for bad_wf in ("../outside.json", str(self.root / "safe.json"), "not_json.txt"):
            with self.assertRaises(
                (WorkflowError, StateError), msg=f"workflow {bad_wf!r} should be rejected"
            ):
                execute(bad_wf, "ws-badwf")


if __name__ == "__main__":
    unittest.main(verbosity=2)
