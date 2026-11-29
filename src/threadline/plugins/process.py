"""Bounded child-process helpers shared by discovery and transform execution.

Plugin folders run trusted local code, but a broken plugin must not be able to
hang Threadline, flood memory, or leave orphaned children behind.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import signal
from typing import TypedDict

import psutil

# Grace period between SIGTERM and SIGKILL. Short enough that a stuck plugin
# cannot burn the shutdown budget.
TERMINATE_GRACE_SECONDS = 1.0


class ProcessLimitError(RuntimeError):
    """A child process wrote more output than the caller allows."""


class ProcessTimeoutError(RuntimeError):
    """A child process did not finish before its deadline."""

    def __init__(self, message: str, stderr: str = "") -> None:
        super().__init__(message)
        self.stderr = stderr


class SpawnOptions(TypedDict, total=False):
    """Process options shared by plugin subprocesses."""

    start_new_session: bool


def spawn_kwargs() -> SpawnOptions:
    """Return spawn options that put the child in its own process group."""
    if os.name == "posix":
        # A new session gives the child its own process group, so the whole tree
        # can be signalled even when a grandchild survives the parent.
        return {"start_new_session": True}
    return {}


async def capture_output(
    process: asyncio.subprocess.Process,
    *,
    stdout_limit: int,
    stderr_limit: int,
    timeout: float,
) -> tuple[bytes, str]:
    """Read bounded stdout and stderr, killing the child when it overruns.

    Pipe readers run independently so diagnostics arrive before the deadline.
    When the deadline passes, the tree is killed and readers are cancelled:
    a detached grandchild must not keep the capture open forever.
    """
    stdout_chunks: list[bytes] = []
    stderr_chunks: list[bytes] = []
    stdout_task = asyncio.create_task(_pump(process.stdout, stdout_limit, stdout_chunks))
    stderr_task = asyncio.create_task(
        _pump(process.stderr, stderr_limit, stderr_chunks, truncate=True)
    )
    gathered = asyncio.gather(stdout_task, stderr_task)
    deadline = asyncio.get_running_loop().time() + timeout
    try:
        await asyncio.wait_for(asyncio.shield(gathered), timeout=timeout)
        remaining = max(deadline - asyncio.get_running_loop().time(), 0.0)
        await asyncio.wait_for(process.wait(), timeout=remaining)
    except asyncio.CancelledError:
        await terminate_process_tree(process)
        await _abort_reads(stdout_task, stderr_task)
        raise
    except TimeoutError:
        await terminate_process_tree(process)
        await _abort_reads(stdout_task, stderr_task)
        raise ProcessTimeoutError(
            f"child process did not finish within {timeout} seconds",
            stderr=_decode(stderr_chunks),
        ) from None
    except ProcessLimitError:
        await terminate_process_tree(process)
        await _abort_reads(stdout_task, stderr_task)
        raise
    finally:
        await close_process_transport(process)
    return b"".join(stdout_chunks), _decode(stderr_chunks)


async def _pump(
    stream: asyncio.StreamReader | None,
    limit: int,
    sink: list[bytes],
    *,
    truncate: bool = False,
) -> None:
    """Read at most ``limit`` bytes into ``sink``.

    With ``truncate`` the surplus is discarded, which keeps diagnostics bounded
    without failing the run. Otherwise the surplus raises ``ProcessLimitError``.
    Chunks already read stay in ``sink`` when the task is cancelled.
    """
    if stream is None:
        return
    total = 0
    while True:
        chunk = await stream.read(64 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total <= limit:
            sink.append(chunk)
            continue
        if not truncate:
            raise ProcessLimitError(f"child process wrote more than {limit} bytes")
        keep = max(limit - (total - len(chunk)), 0)
        if keep:
            sink.append(chunk[:keep])


def _decode(chunks: list[bytes]) -> str:
    return b"".join(chunks).decode("utf-8", errors="replace")


async def _abort_reads(*tasks: asyncio.Task[None]) -> None:
    """Cancel the pipe readers and collect their outcomes without waiting."""
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


async def close_process_transport(process: asyncio.subprocess.Process) -> None:
    """Close subprocess pipes before the event loop is torn down."""
    transport = getattr(process, "_transport", None)
    if transport is None:
        return
    transport.close()
    await asyncio.sleep(0)


async def terminate_process_tree(process: asyncio.subprocess.Process) -> None:
    """Terminate the child and its descendants, then wait briefly for the exit."""
    descendants = _descendant_pids(process.pid)
    _signal_tree(process.pid, descendants, signal.SIGTERM)
    try:
        await asyncio.wait_for(process.wait(), timeout=TERMINATE_GRACE_SECONDS)
    except TimeoutError:
        _signal_tree(process.pid, descendants, signal.SIGKILL)
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(process.wait(), timeout=TERMINATE_GRACE_SECONDS)


def _descendant_pids(pid: int) -> tuple[int, ...]:
    """Capture descendants before killing their parent, so none get reparented away."""
    try:
        parent = psutil.Process(pid)
        return tuple(child.pid for child in parent.children(recursive=True))
    except (psutil.Error, OSError):
        return ()


def _signal_tree(pid: int, descendants: tuple[int, ...], sig: int) -> None:
    """Signal the process group of ``pid`` and every descendant of it."""
    for descendant in (*descendants, *_descendant_pids(pid)):
        _signal_pid(descendant, sig)
    _signal_group(pid, sig)
    _signal_pid(pid, sig)


def _signal_pid(pid: int, sig: int) -> None:
    try:
        os.kill(pid, sig)
    except (ProcessLookupError, PermissionError):
        return


def _signal_group(pid: int, sig: int) -> None:
    """Signal the process group of ``pid``; never the caller's own group."""
    if os.name != "posix":
        return
    try:
        group = os.getpgid(pid)
    except (ProcessLookupError, PermissionError):
        return
    if group == os.getpgid(0):
        return
    try:
        os.killpg(group, sig)
    except (ProcessLookupError, PermissionError):
        return
