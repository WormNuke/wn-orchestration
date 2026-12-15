import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from wn_orchestration import TaskError
from wn_orchestration.cli import main


class CommandTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(folder.name)
        Path("flow.json").write_text(
            '{"id":"demo","version":1,"tasks":[{"id":"step","action":"noop"}]}'
        )

    def test_exit_codes(self):
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(main(["run", "flow.json", "--workers", "0"]), 2)
            self.assertEqual(main(["resume", "flow.json"]), 3)
            self.assertEqual(main(["run", "flow.json"]), 0)
            self.assertEqual(main(["status", "flow.json"]), 0)
            with patch("wn_orchestration.cli.execute", side_effect=TaskError("failed")):
                self.assertEqual(main(["run", "flow.json"]), 4)
            with patch("wn_orchestration.cli.execute", side_effect=KeyboardInterrupt):
                self.assertEqual(main(["run", "flow.json"]), 130)

    def test_storage_error_does_not_print_local_path(self):
        error = PermissionError(13, "denied", str(Path.cwd() / "state.json"))
        with (
            patch("wn_orchestration.cli.execute", side_effect=error),
            redirect_stderr(io.StringIO()) as output,
        ):
            self.assertEqual(main(["run", "flow.json"]), 3)
        self.assertNotIn(str(Path.cwd()), output.getvalue())
        self.assertIn("PermissionError", output.getvalue())

    def test_missing_lock_is_a_state_error(self):
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main(["run", "flow.json"]), 0)
        Path("wn-run/writer.lock").unlink()
        with redirect_stderr(io.StringIO()) as error:
            self.assertEqual(main(["resume", "flow.json"]), 3)
        self.assertIn("workspace lock file missing", error.getvalue())
        self.assertNotIn("Traceback", error.getvalue())

    def test_status_formats_and_rerun(self):
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(main(["run", "flow.json", "--workers", "auto"]), 0)
        self.assertEqual(json.loads(output.getvalue())["workflow"], "demo")
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(
                main(["resume", "flow.json", "--rerun", "step", "--format", "summary"]), 0
            )
        self.assertEqual(
            json.loads(output.getvalue()),
            {
                "workflow": "demo",
                "attempts": 2,
                "total": 1,
                "pending": 0,
                "completed": 1,
                "running": 0,
                "failed": 0,
                "failed_tasks": [],
            },
        )
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(main(["status", "flow.json", "--format", "text"]), 0)
        self.assertIn("1/1 completed", output.getvalue())
        self.assertIn("step", output.getvalue())

    @unittest.skipUnless(os.name == "nt", "Windows junction")
    def test_junction(self):
        import _winapi

        outside = Path("outside").absolute()
        outside.mkdir()
        link = Path("wn-run").absolute()
        _winapi.CreateJunction(str(outside), str(link))
        with redirect_stderr(io.StringIO()):
            self.assertEqual(main(["resume", "flow.json"]), 3)
            self.assertEqual(main(["validate", "wn-run/flow.json"]), 3)
        self.assertEqual(list(outside.iterdir()), [])
