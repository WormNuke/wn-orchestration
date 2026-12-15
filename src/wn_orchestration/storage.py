"""Files in a trusted, local working directory. One writer per run."""

from __future__ import annotations

import json
import os
import re
import stat
import tempfile
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from .model import StateError, WorkflowError, digest

LIMIT = 256 * 1024
_DEVICE = re.compile(r"(CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9])", re.IGNORECASE)


def _check(path: Path, *, directory: bool = False, optional: bool = False) -> os.stat_result | None:
    try:
        info = path.lstat()
    except FileNotFoundError:
        if optional:
            return
        raise StateError(f"{path.name} does not exist") from None
    linked = getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    valid = (
        stat.S_ISDIR(info.st_mode)
        if directory
        else (stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
    )
    if linked or not valid:
        raise StateError("expected a local, unlinked file or directory")
    return info


def _child(parent: Path, name: str) -> Path:
    if (
        not re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9_.-]{0,79}", name)
        or name.endswith(".")
        or _DEVICE.fullmatch(name.split(".")[0])
    ):
        raise StateError("use a relative path with plain names, no drive, device or '..'")
    return parent / name


def _open_checked(path: Path, flags: int, *, create_missing: bool = False) -> int:
    """Validate file identity before using a descriptor. Ancestors must remain trusted."""
    before = _check(path, optional=create_missing)
    flags |= (
        getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    )
    if before is None:
        flags |= os.O_CREAT | os.O_EXCL
    fd = os.open(path, flags, 0o600)
    try:
        opened = os.fstat(fd)
        if (
            not stat.S_ISREG(opened.st_mode)
            or opened.st_nlink != 1
            or (before is not None and not os.path.samestat(before, opened))
        ):
            raise StateError("file changed while opening it, check the directory")
        return fd
    except BaseException:
        os.close(fd)
        raise


def read_file(path: Path) -> bytes:
    with os.fdopen(_open_checked(path, os.O_RDONLY), "rb") as stream:
        data = stream.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise StateError("file exceeds 256 KiB")
    return data


def definition(filename: str) -> bytes:
    parts = filename.replace("\\", "/").removeprefix("./").split("/")
    if len(parts) > 8 or not filename.endswith(".json"):
        raise WorkflowError("expected a relative .json path with at most eight components")
    path = Path.cwd()
    for part in parts[:-1]:
        path = _child(path, part)
        _check(path, directory=True)
    return read_file(_child(path, parts[-1]))


def _sync_directory(path: Path) -> None:
    if os.name == "posix":
        handle = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(handle)
        finally:
            os.close(handle)


class Store:
    def __init__(self, workspace: str):
        self.root = _child(Path.cwd(), workspace)
        self.state = self.root / "state.json"
        self.events = self.root / "attempts.jsonl"
        self.guard = self.root / "writer.lock"
        self._mutex = threading.Lock()

    def check(self) -> None:
        _check(self.root, directory=True)
        for path in (self.state, self.events, self.guard):
            _check(path, optional=True)

    @contextmanager
    def writer(self, *, create: bool) -> Iterator[None]:
        if create:
            try:
                self.root.mkdir(mode=0o700)
            except FileExistsError:
                raise StateError("workspace exists, use resume or choose a new name") from None
            _sync_directory(self.root.parent)
        self.check()
        try:
            guard = self.guard.open("x+b" if create else "r+b")
        except FileNotFoundError:
            # Recreating a removed lock could give two writers different inodes.
            raise StateError(
                "workspace lock file missing, preserve the run for inspection"
            ) from None
        with guard as stream:
            try:
                if os.name == "nt":
                    import msvcrt

                    stream.seek(0)
                    msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as error:
                raise StateError(
                    "cannot acquire workspace lock, wait for the active writer and retry"
                ) from error
            yield  # Closing the descriptor releases the OS lock, even after a process kill.

    def commit(self, snapshot: dict) -> None:
        self.check()
        payload = {key: value for key, value in snapshot.items() if key != "checkpoint_sha256"}
        payload["schema"] = 2
        payload["checkpoint_sha256"] = digest(payload)
        fd, name = tempfile.mkstemp(prefix=".pending-", dir=self.root)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(payload, stream, sort_keys=True, separators=(",", ":"))
                stream.flush()
                os.fsync(stream.fileno())
            # A concurrent Windows reader may briefly prevent replacement.
            for retry in range(12):
                try:
                    os.replace(name, self.state)
                    break
                except PermissionError:
                    if os.name != "nt" or retry == 11:
                        raise
                    time.sleep(min(1.0, 0.01 * 2**retry))
            _sync_directory(self.root)
            snapshot.update(payload)
        finally:
            Path(name).unlink(missing_ok=True)

    def record(self, task: str, attempt: int) -> None:
        data = json.dumps({"task": task, "attempt": attempt}) + "\n"
        with self._mutex:
            fd = _open_checked(self.events, os.O_WRONLY | os.O_APPEND, create_missing=True)
            with os.fdopen(fd, "ab") as stream:
                stream.write(data.encode())
                stream.flush()
                os.fsync(stream.fileno())
