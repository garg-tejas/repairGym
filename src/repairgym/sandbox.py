"""Disposable E2B sandboxes, and running the check inside one."""

import json
import shlex
import threading
from collections.abc import Callable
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
LIFETIME_SECONDS = 3300
CHECK_TIMEOUT = 2700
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
        from e2b import Sandbox as Client

        CREATION_LIMITER.wait()
        self._sandbox = Client.create(
            template, timeout=LIFETIME_SECONDS, metadata={"app": "repairgym"}
        )

    def run(self, command: str, timeout: int) -> tuple[int, str]:
        from e2b import CommandExitException, TimeoutException

        try:
            result = self._sandbox.commands.run(command, timeout=timeout)
        except CommandExitException as error:
            return error.exit_code, error.stdout + error.stderr
        except TimeoutException:
            return 124, f"command exceeded {timeout} seconds"
        return result.exit_code, result.stdout + result.stderr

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
    sandbox.write(SCRIPT_PATH, Path(check.__file__).read_text())
    sandbox.write(SPEC_PATH, json.dumps(spec))
    code, output = sandbox.run(f"python3 {SCRIPT_PATH} {SPEC_PATH}", timeout)
    lines = [line for line in output.splitlines() if line.startswith(check.RESULT_MARKER)]
    if code != 0 or not lines:
        raise RuntimeError(f"check did not finish (exit {code}): {output[-1000:]}")
    return json.loads(lines[-1].removeprefix(check.RESULT_MARKER))
