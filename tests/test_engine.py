import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from wn_orchestration import StateError, TaskError, WorkflowError, execute, status, validate
from wn_orchestration.storage import Store


def task(key, *parents, action="record"):
    return {"id": key, "depends_on": list(parents), "action": action}


class EngineTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(folder.name)
        self.file = Path("flow.json")
        self.root = Path("wn-run")
        self.state = self.root / "state.json"
        self.log = self.root / "attempts.jsonl"
        self.define(task("b", "a"), task("a"))

    def define(self, *tasks, **extra):
        self.file.write_text(json.dumps({"version": 1, "id": "flow", "tasks": tasks, **extra}))

    def test_order_and_complete_resume(self):
        self.define(task("c", "a", "b"), task("b"), task("a"))
        self.assertEqual(validate("flow.json"), (("a", "b"), ("c",)))
        self.assertFalse(self.root.exists())
        final = execute("./flow.json")
        with self.assertRaises(StateError):
            execute("flow.json")
        self.assertEqual(status("flow.json"), final)
        self.assertEqual(execute("flow.json", resume=True), final)
        self.assertEqual(
            [json.loads(line)["task"] for line in self.log.read_text().splitlines()],
            ["a", "b", "c"],
        )

    def test_invalid_graph_or_action_has_no_effect(self):
        invalid = [
            [],
            [task("a"), task("a")],
            [task("a", "a")],
            [task("a", "b"), task("b", "a")],
            [task("a", "missing")],
            [task("a"), task("b", "a", "a")],
            [task("../bad")],
            [task("a"), task("b", action="shell")],
            [task("a"), task("b") | {"command": "echo bad > marker"}],
            [task("a", action="echo bad > marker")],
            [task("a", action="os.system")],
            [task("a") | {"delay_ms": True}],
            [task("a") | {"delay_ms": 5001}],
            [task("a") | {"depends_on": "b"}],
            [task("a") | {"path": "../escaped"}],
            [task("a", action=[])],
            [None],
            [task(f"t{i}") for i in range(129)],
        ]
        with patch("os.system") as shell, patch("subprocess.Popen") as process:
            for items in invalid:
                with self.subTest(items=items):
                    self.define(*items)
                    with self.assertRaises(WorkflowError):
                        execute("flow.json")
                    self.assertFalse(self.root.exists())
            shell.assert_not_called()
            process.assert_not_called()
        self.assertFalse(Path("marker").exists())

    def test_malformed_json(self):
        for raw in [
            b"\xff",
            b"{",
            b"[]",
            b"[" * 1100,
            b'{"id":"a","id":"b"}',
            b'{"id":"../a","version":1,"tasks":[{"id":"a","action":"noop"}]}',
            b'{"version":true,"id":"f","tasks":[{"id":"a","action":"noop"}]}',
        ]:
            self.file.write_bytes(raw)
            with self.assertRaises(WorkflowError):
                execute("flow.json")
        self.file.write_bytes(b" " * (256 * 1024 + 1))
        with self.assertRaises(StateError):
            execute("flow.json")
        self.assertFalse(self.root.exists())

    def test_checkpoint_conflict(self):
        execute("flow.json")
        original = self.state.read_bytes()
        self.define(task("b", "a"), task("a", action="noop"))
        with self.assertRaises(StateError):
            execute("flow.json", resume=True)
        self.assertEqual(self.state.read_bytes(), original)

    def test_invalid_state(self):
        saved = execute("flow.json")
        events = self.log.read_bytes()
        for raw in [
            "{",
            "null",
            json.dumps(saved | {"schema": True}),
            json.dumps(saved | {"tasks": {}}),
            json.dumps(saved | {"workflow": "other"}),
        ]:
            self.state.write_text(raw)
            with self.assertRaises(StateError):
                execute("flow.json", resume=True)
        for row in [
            None,
            {},
            {"status": "pending", "attempts": 0},
            {"status": "wrong", "attempts": 1},
            {"status": "completed", "attempts": True},
        ]:
            saved["tasks"]["a"] = row
            self.state.write_text(json.dumps(saved))
            with self.assertRaises(StateError):
                execute("flow.json", resume=True)
        self.assertEqual(self.log.read_bytes(), events)

    def test_failure_and_retry(self):
        def handler(context):
            if context.attempt == 1:
                raise RuntimeError("private handler message")

        self.define(task("a", action="check"), task("b", "a"))
        actions = {"check": handler}
        with self.assertRaisesRegex(TaskError, "^failed tasks: a$"):
            execute("flow.json", actions=actions)
        self.assertFalse(self.log.exists())
        saved = status("flow.json", actions=actions)
        self.assertEqual(saved["tasks"]["a"]["status"], "failed")
        self.assertEqual(saved["tasks"]["b"]["status"], "pending")
        result = execute("flow.json", actions=actions, resume=True)
        self.assertEqual(result["tasks"]["a"], {"status": "completed", "attempts": 2})

    def test_bounded_concurrency_and_barrier(self):
        self.define(*(task(k, action="pair") for k in "dcba"), task("join", "a", "b", "c", "d"))
        gate = threading.Barrier(2, timeout=5)
        seen = []

        def pair(context):
            seen.append(context.task)
            gate.wait()
            self.assertFalse(self.log.exists())

        execute("flow.json", workers=2, actions={"pair": pair})
        self.assertEqual(sorted(seen[:2]), ["a", "b"])
        self.assertEqual(sorted(seen[2:]), ["c", "d"])
        self.assertEqual(json.loads(self.log.read_text())["task"], "join")

    def test_worker_limits_and_registrations(self):
        with self.assertRaises(WorkflowError):
            execute("flow.json", resume="false")
        for count in [True, 0, 9]:
            with self.assertRaises(WorkflowError):
                execute("flow.json", workers=count)
        for registry in [{"record": print}, {"x": None}]:
            with self.assertRaises(WorkflowError):
                execute("flow.json", actions=registry)
        self.assertFalse(self.root.exists())

    def test_writer_exclusion(self):
        execute("flow.json")
        with Store("wn-run").writer(create=False):
            self.assertEqual(status("flow.json")["workflow"], "flow")
            with self.assertRaises(StateError):
                execute("flow.json", resume=True)

    def test_unfinished_callback_cannot_claim_success(self):
        async def deferred(context):
            pass

        self.define(task("a", action="custom"))
        with self.assertRaises(WorkflowError):
            execute("flow.json", actions={"custom": deferred})
        with self.assertRaises(TaskError):
            execute("flow.json", actions={"custom": lambda context: deferred(context)})

    def test_interruption_during_completion_commit(self):
        commit = Store.commit

        def interrupt(store, snapshot):
            if snapshot["tasks"]["a"]["status"] == "completed":
                raise KeyboardInterrupt
            commit(store, snapshot)

        with patch.object(Store, "commit", interrupt), self.assertRaises(KeyboardInterrupt):
            execute("flow.json")
        self.assertEqual(status("flow.json")["tasks"]["a"]["status"], "running")
        execute("flow.json", resume=True)
        self.assertEqual(
            [json.loads(row)["task"] for row in self.log.read_text().splitlines()], ["a", "a", "b"]
        )

    def test_changed_descriptor_is_rejected(self):
        other = Path("other.json")
        other.write_text("{}")
        with (
            patch("os.fstat", return_value=other.stat()),
            self.assertRaisesRegex(StateError, "file changed"),
        ):
            execute("flow.json")
        self.assertFalse(self.root.exists())

    @unittest.skipUnless(os.name == "nt", "Windows sharing rules")
    def test_windows_snapshot_reader_releases_during_retry(self):
        execute("flow.json")
        with (
            self.state.open("rb") as reader,
            patch("time.sleep", side_effect=lambda delay: reader.close()) as retry,
        ):
            saved = execute("flow.json", resume=True, rerun=["b"])
            retry.assert_called_once()
        self.assertEqual(saved, status("flow.json"))
        self.assertEqual(saved["tasks"]["b"]["attempts"], 2)

    def test_atomic_replace_failure_preserves_snapshot(self):
        execute("flow.json")
        before = self.state.read_bytes()
        with (
            patch("os.replace", side_effect=OSError("storage failure")),
            self.assertRaises(OSError),
        ):
            Store("wn-run").commit({"partial": True})
        self.assertEqual(self.state.read_bytes(), before)
        self.assertFalse(list(self.root.glob(".pending-*")))

    def test_incremental_rerun_and_noop_resume(self):
        self.define(
            task("join", "left", "right"),
            task("left", "base"),
            task("right"),
            task("base"),
            task("child", "join"),
        )
        execute("flow.json")
        result = execute("flow.json", resume=True, rerun=["left", "join", "left"])
        self.assertEqual(
            {key: row["attempts"] for key, row in result["tasks"].items()},
            {"base": 1, "left": 2, "right": 1, "join": 2, "child": 2},
        )
        with patch.object(Store, "commit", side_effect=AssertionError("unexpected write")):
            self.assertEqual(execute("flow.json", resume=True), result)
            for bad in (["missing"], "left", ["../x"]):
                with self.assertRaises(WorkflowError):
                    execute("flow.json", resume=True, rerun=bad)
        self.assertEqual(status("flow.json"), result)

    def test_invalidation_survives_interruption_before_dispatch(self):
        execute("flow.json")
        with (
            patch("wn_orchestration.engine._dispatch", side_effect=KeyboardInterrupt),
            self.assertRaises(KeyboardInterrupt),
        ):
            execute("flow.json", resume=True, rerun=["a"])
        for row in status("flow.json")["tasks"].values():
            self.assertEqual(row, {"status": "pending", "attempts": 1})
        saved = execute("flow.json", resume=True)
        self.assertEqual(saved["tasks"]["b"]["attempts"], 2)

    def test_exhausted_attempts_prevent_partial_rerun(self):
        self.define(task("a"), task("b"), task("c", "a"))
        saved = execute("flow.json")
        saved["tasks"]["c"]["attempts"] = 1_000_000
        store = Store("wn-run")
        with store.writer(create=False):
            store.commit(saved)
        original = self.state.read_bytes(), self.log.read_bytes()
        self.assertEqual(execute("flow.json", resume=True), saved)
        with self.assertRaisesRegex(StateError, "attempt counter exhausted for c"):
            execute("flow.json", workers=2, resume=True, rerun=["a", "b"])
        self.assertEqual((self.state.read_bytes(), self.log.read_bytes()), original)

    def test_invariant_preserving_corruption_and_legacy_upgrade(self):
        saved = execute("flow.json")
        saved["tasks"]["b"]["attempts"] = 17
        self.state.write_text(json.dumps(saved))
        with self.assertRaisesRegex(StateError, "checksum"):
            execute("flow.json", resume=True)
        saved.pop("checkpoint_sha256")
        self.state.write_text(json.dumps(saved))
        with self.assertRaises(StateError):
            status("flow.json")
        saved["schema"] = 1
        saved["tasks"]["b"] = {"status": "running", "attempts": 1}
        self.state.write_text(json.dumps(saved))
        self.assertEqual(status("flow.json"), saved)
        final = execute("flow.json", resume=True)
        self.assertEqual(final["schema"], 2)
        self.assertEqual(status("flow.json"), final)
        self.assertEqual(final["tasks"]["a"]["attempts"], 1)

    def test_ready_child_does_not_wait_for_unrelated_sibling(self):
        child_started = threading.Event()

        def handler(ctx):
            if ctx.task == "other":
                self.assertTrue(child_started.wait(3))
            if ctx.task == "child":
                child_started.set()

        self.define(
            task("other", action="check"), task("parent"), task("child", "parent", action="check")
        )
        execute("flow.json", workers=2, actions={"check": handler})
        self.assertTrue(child_started.is_set())

    def test_failure_drains_siblings_and_blocks_descendants(self):
        def handler(ctx):
            if ctx.task == "fail" and ctx.attempt == 1:
                raise ValueError

        self.define(
            task("fail", action="check"),
            task("ok"),
            task("blocked", "fail"),
            task("child", "blocked", "ok"),
        )
        actions = {"check": handler}
        with self.assertRaises(TaskError):
            execute("flow.json", workers=2, actions=actions)
        rows = status("flow.json", actions=actions)["tasks"]
        self.assertEqual(
            {k: r["status"] for k, r in rows.items()},
            {"fail": "failed", "ok": "completed", "blocked": "pending", "child": "pending"},
        )
        saved = execute("flow.json", workers=2, resume=True, actions=actions)
        self.assertEqual(saved["tasks"]["ok"]["attempts"], 1)
        self.assertEqual(saved["tasks"]["child"]["status"], "completed")

    def test_automatic_pool_limits(self):
        from concurrent.futures import ThreadPoolExecutor

        for cpus, expected in [(None, 1), (3, 3), (128, 8)]:
            with (
                patch("os.process_cpu_count", create=True, return_value=cpus),
                patch(
                    "wn_orchestration.engine.ThreadPoolExecutor", wraps=ThreadPoolExecutor
                ) as factory,
            ):
                execute("flow.json", workspace=f"run-{expected}", workers=None)
                factory.assert_called_once_with(max_workers=expected)

    def test_unsafe_paths(self):
        for name in ["..", "../x", r"..\x", "/x", r"C:\x", "NUL", "aux.json", "x:y", "x."]:
            with self.assertRaises(StateError):
                execute("flow.json", workspace=name)
        for name in ["../flow.json", r"..\flow.json", "/flow.json", "CON.json", "x:y.json"]:
            with self.assertRaises(StateError):
                execute(name)
        self.assertFalse(self.root.exists())

    def test_hard_link_to_output(self):
        execute("flow.json")
        outside = Path("outside")
        outside.write_bytes(b"safe")
        self.log.unlink()
        os.link(outside, self.log)
        with self.assertRaises(StateError):
            execute("flow.json", resume=True)
        self.assertEqual(outside.read_bytes(), b"safe")

    def test_symlink_escape(self):
        outside = Path("outside")
        outside.mkdir()
        try:
            self.root.symlink_to(outside, target_is_directory=True)
        except OSError:
            self.skipTest("symbolic link creation unavailable")
        with self.assertRaises(StateError):
            execute("flow.json", resume=True)
        with self.assertRaises(StateError):
            validate("wn-run/flow.json")
        self.assertEqual(list(outside.iterdir()), [])
        self.root.unlink()
        execute("flow.json")
        target = outside / "target"
        target.write_text("safe")
        for path in [self.log, self.state, self.root / "writer.lock"]:
            original = path.read_bytes()
            path.unlink()
            path.symlink_to(target.absolute())
            with self.assertRaises(StateError):
                execute("flow.json", resume=True)
            path.unlink()
            path.write_bytes(original)
        self.assertEqual(target.read_text(), "safe")
