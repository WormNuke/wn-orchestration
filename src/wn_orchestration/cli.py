"""Command-line interface for the built-in actions."""

import argparse
import json
import sys

from . import StateError, TaskError, WorkflowError, execute, status, summarize, validate


def _workers(value: str) -> int | None:
    if value == "auto":
        return None
    try:
        return int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("choose an integer from 1 to 8 or auto") from None


def _render(result: dict, output: str) -> str:
    if output == "json":
        return json.dumps(result, sort_keys=True)
    if "layers" in result:
        return "\n".join(
            f"Layer {i}: {', '.join(layer)}" for i, layer in enumerate(result["layers"], start=1)
        )
    info = summarize(result)
    if output == "summary":
        return json.dumps(info, sort_keys=True)
    lines = [
        "{workflow}  {completed}/{total} completed  {running} running  "
        "{failed} failed  {pending} pending  {attempts} attempts".format(**info),
        f"{'TASK':<24}  {'SAVED STATE':<12}  ATTEMPTS",
    ]
    for key, row in sorted(result["tasks"].items()):
        lines.append(f"{key:<24}  {row['status']:<12}  {row['attempts']}")
    if result["schema"] == 1:
        lines.append("Legacy checkpoint without a state checksum.")
    if info["running"] or info["failed"]:
        lines.append("Check for a live writer and review side effects before resume.")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="wn-orchestration", description="Run a local workflow with durable checkpoints."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    for name, help_text in (
        ("validate", "print dependency layers"),
        ("run", "start in a new workspace"),
        ("status", "read the last saved checkpoint"),
        ("resume", "retry unfinished work or rerun a branch"),
    ):
        command = commands.add_parser(name, help=help_text, allow_abbrev=False)
        command.add_argument("workflow", help="relative path to a JSON file")
        formats = ["json", "text"]
        if name != "validate":
            formats.append("summary")
            command.add_argument("--work", default="wn-run", help="workspace name (default wn-run)")
        command.add_argument(
            "--format", choices=formats, default="json", help="output format (default json)"
        )
        if name in ("run", "resume"):
            command.add_argument(
                "--workers",
                type=_workers,
                default=1,
                metavar="N",
                help="1 to 8 or auto for CPU-based sizing (default 1)",
            )
        if name == "resume":
            command.add_argument(
                "--rerun",
                action="append",
                default=[],
                metavar="TASK",
                help="repeat this task and all descendants, repeatable",
            )
    args = parser.parse_args(argv)
    try:
        if args.command == "validate":
            result = {"layers": validate(args.workflow)}
        elif args.command == "status":
            result = status(args.workflow, args.work)
        else:
            result = execute(
                args.workflow,
                args.work,
                resume=args.command == "resume",
                workers=args.workers,
                rerun=getattr(args, "rerun", ()),
            )
        print(_render(result, args.format))
        return 0
    except WorkflowError as error:
        print(f"workflow: {error}", file=sys.stderr)
        return 2
    except StateError as error:
        print(f"state: {error}", file=sys.stderr)
        return 3
    except OSError as error:
        # OS exceptions can include absolute paths. Keep diagnostics safe to share.
        print(
            f"state: {type(error).__name__}, check open files, permissions and disk space",
            file=sys.stderr,
        )
        return 3
    except TaskError as error:
        print(f"{error}. Check status and review effects before resume.", file=sys.stderr)
        return 4
    except KeyboardInterrupt:
        print("interrupted, check status before resuming", file=sys.stderr)
        return 130
