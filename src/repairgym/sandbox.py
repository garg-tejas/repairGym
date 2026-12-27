"""Disposable E2B sandboxes, and running the check inside one."""

import json
import shlex
import threading
import time
import uuid
from collections.abc import Callable
from concurrent.futures import Future, wait
from contextlib import contextmanager
from pathlib import Path
from typing import Protocol

from repairgym import check
from repairgym.web import RateLimiter

TEMPLATE = "repairgym-4g"
CPUS = 2
MEMORY_MB = 4096
# Room for the CUDA builds of PyTorch, which some repositories require.
FREE_DISK_MB = 20480
UV_VERSION = "0.14.0"
# A backstop in case this process dies; sandboxes are killed explicitly otherwise.
LIFETIME_SECONDS = 3600
CHECK_TIMEOUT = 2700
# How long past its timeout a command may take to report back.
STALL_SECONDS = 120
# An account runs a limited number of sandboxes at once; wait this long for one to come free.
CREATION_ATTEMPTS, CREATION_PAUSE_SECONDS = 80, 15
# The E2B free plan creates at most one sandbox per second.
CREATION_LIMITER = RateLimiter(per_second=1)
SCRIPT_PATH = "/tmp/check.py"
SPEC_PATH = "/tmp/spec.json"


class Sandbox(Protocol):
    def run(self, command: str, timeout: int) -> tuple[int, str]:
        """Return the exit code and combined output."""

    def write(self, path: str, text: str) -> None: ...

    def kill(self) -> None: ...


class E2BSandbox:
    def __init__(self, template: str = TEMPLATE):
        from e2b import RateLimitException
        from e2b import Sandbox as Client

        for attempt in range(CREATION_ATTEMPTS):
            CREATION_LIMITER.wait()
            try:
                self._sandbox = Client.create(
                    template, timeout=LIFETIME_SECONDS, metadata={"app": "repairgym"}
                )
                return
            except RateLimitException:
                if attempt == CREATION_ATTEMPTS - 1:
                    raise
                time.sleep(CREATION_PAUSE_SECONDS)

    def run(self, command: str, timeout: int) -> tuple[int, str]:
        from e2b import CommandExitException, TimeoutException

        started = time.monotonic()
        try:
            result = self._answered(command, timeout)
        except CommandExitException as error:
            return error.exit_code, error.stdout + error.stderr
        except TimeoutException:
            # E2B raises this for a lost or slow connection too. Only a command that had its
            # time ran out of it; anything sooner, or a stream that was given up on, is a
            # fault of the sandbox, not a result.
            if not timeout <= time.monotonic() - started < timeout + STALL_SECONDS:
                raise
            return 124, f"command exceeded {timeout} seconds"
        return result.exit_code, result.stdout + result.stderr

    def _answered(self, command: str, timeout: int):
        """commands.run, given up on here if it has not ended some time after its timeout.

        The timeout is enforced by E2B, so a stream that stops carrying anything would otherwise
        be waited on forever. Killing the sandbox does not reliably end it either.
        """
        from e2b import TimeoutException

        answer = Future()

        def call() -> None:
            try:
                answer.set_result(self._sandbox.commands.run(command, timeout=timeout))
            except BaseException as error:
                answer.set_exception(error)

        # A daemon thread, so that a call that never returns does not keep the process alive.
        threading.Thread(target=call, daemon=True).start()
        if not wait([answer], timeout + STALL_SECONDS).done:
            threading.Thread(target=self.kill, daemon=True).start()
            raise TimeoutException(f"no answer {STALL_SECONDS} seconds after the command's timeout")
        return answer.result()

    def write(self, path: str, text: str) -> None:
        # The files API cannot overwrite a file in /tmp that a command user owns.
        self.run(f"rm -f {shlex.quote(path)}", 30)
        self._sandbox.files.write(path, text)

    def kill(self) -> None:
        self._sandbox.kill()


Factory = Callable[[], Sandbox]

_live: set = set()
_live_lock = threading.Lock()


def start(factory: Factory) -> Sandbox:
    """Create a sandbox that kill_all will reach. Pair with close."""
    sandbox = factory()
    with _live_lock:
        _live.add(sandbox)
    return sandbox


@contextmanager
def opened(factory: Factory):
    sandbox = start(factory)
    try:
        yield sandbox
    finally:
        close(sandbox)


def close(sandbox: Sandbox) -> None:
    with _live_lock:
        _live.discard(sandbox)
    sandbox.kill()


def kill_all() -> None:
    """Kill sandboxes still held by worker threads, for use when the run is interrupted."""
    for sandbox in list(_live):
        close(sandbox)


def build_template(name: str = TEMPLATE) -> None:
    from e2b import Template

    Template.build(
        Template().from_base_image().pip_install([f"uv=={UV_VERSION}"]),
        name,
        cpu_count=CPUS,
        memory_mb=MEMORY_MB,
        min_free_disk_mb=FREE_DISK_MB,
        on_build_logs=lambda entry: print(entry.message),
    )


def run_check(sandbox: Sandbox, spec: dict, timeout: int = CHECK_TIMEOUT) -> dict:
    """Run check.py in the sandbox. Raises RuntimeError if it did not report a result."""
    script = _place(sandbox, SCRIPT_PATH, Path(check.__file__).read_text())
    spec_path = _place(sandbox, SPEC_PATH, json.dumps(spec))
    code, output = sandbox.run(f"python3 {script} {spec_path}", timeout)
    lines = [line for line in output.splitlines() if line.startswith(check.RESULT_MARKER)]
    if code != 0 or not lines:
        raise RuntimeError(f"check did not finish (exit {code}): {output[-1000:]}")
    return json.loads(lines[-1].removeprefix(check.RESULT_MARKER))


def _place(sandbox: Sandbox, path: str, text: str) -> str:
    """Write a file for the check and return where it ended up.

    E2B cannot overwrite a file in /tmp that the sandbox user owns, so write() removes it first.
    That removal fails silently on a sandbox that is too busy, as can happen while an abandoned
    build is still running, and the write is then refused. A path never used before avoids that,
    though a sandbox can be too busy to take any file.
    """
    try:
        sandbox.write(path, text)
    except Exception:
        stem, dot, suffix = path.rpartition(".")
        path = f"{stem}-{uuid.uuid4().hex[:8]}{dot}{suffix}"
        sandbox.write(path, text)
    return path
