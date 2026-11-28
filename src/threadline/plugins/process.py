"""Bounded child-process helpers shared by discovery and transform execution.

Plugin folders run trusted local code, but a broken plugin must not be able to
hang Threadline, flood memory, or leave orphaned children behind.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable

import psutil


class ProcessLimitError(RuntimeError):
    """A child process wrote more output than the caller allows."""


class ProcessTimeoutError(RuntimeError):
    """A child process did not finish before its deadline."""


async def capture_output(
    process: asyncio.subprocess.Process,
    *,
    stdout_limit: int,
    stderr_limit: int,
    timeout: float,
) -> tuple[bytes, str]:
    """Read bounded stdout and stderr, killing the child when it overruns.

    The reads are shielded from the deadline so a killed child can still drain
    its pipes; no transport is left behind when the child exits.
    """
    stdout_task = asyncio.create_task(read_bounded(process.stdout, stdout_limit))
    stderr_task = asyncio.create_task(read_bounded(process.stderr, stderr_limit, truncate=True))
    gathered = asyncio.gather(stdout_task, stderr_task)
    try:
        stdout, stderr = await asyncio.wait_for(asyncio.shield(gathered), timeout=timeout)
    except TimeoutError:
        await terminate_process_tree(process)
        await _settle(gathered)
        raise ProcessTimeoutError(
            f"child process did not finish within {timeout} seconds"
        ) from None
    except ProcessLimitError:
        await terminate_process_tree(process)
        await _drain(process)
        stderr_task.cancel()
        await _settle(gathered)
        raise
    await process.wait()
    return stdout, stderr.decode("utf-8", errors="replace")


async def _drain(process: asyncio.subprocess.Process) -> None:
    """Read the rest of the child output so no pipe outlives the event loop."""
    for stream in (process.stdout, process.stderr):
        if stream is None:
            continue
        try:
            await asyncio.wait_for(read_bounded(stream, 64 * 1024, truncate=True), timeout=1)
        except (TimeoutError, asyncio.LimitOverrunError, ValueError):
            continue


async def _settle(gathered: asyncio.Future[tuple[bytes, bytes]]) -> None:
    try:
        await gathered
    except ProcessLimitError:
        return


async def read_bounded(
    stream: asyncio.StreamReader | None,
    limit: int,
    *,
    truncate: bool = False,
) -> bytes:
    """Read at most ``limit`` bytes from a child stream.

    With ``truncate`` the surplus is discarded, which keeps diagnostics bounded
    without failing the run. Otherwise the surplus raises ``ProcessLimitError``.
    """
    if stream is None:
        return b""
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await stream.read(64 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total <= limit:
            chunks.append(chunk)
            continue
        if not truncate:
            raise ProcessLimitError(f"child process wrote more than {limit} bytes")
        keep = max(limit - (total - len(chunk)), 0)
        if keep:
            chunks.append(chunk[:keep])
    return b"".join(chunks)


async def terminate_process_tree(process: asyncio.subprocess.Process) -> None:
    """Terminate the child and its descendants, then wait for the child to exit."""
    _signal_tree(process, _terminate)
    try:
        await asyncio.wait_for(process.wait(), timeout=5)
    except TimeoutError:
        _signal_tree(process, _kill)
        await process.wait()


def _terminate(process: psutil.Process) -> None:
    process.terminate()


def _kill(process: psutil.Process) -> None:
    process.kill()


def _signal_tree(
    process: asyncio.subprocess.Process,
    action: Callable[[psutil.Process], None],
) -> None:
    """Signal descendants before the parent so a child cannot outlive its parent."""
    try:
        parent = psutil.Process(process.pid)
    except psutil.NoSuchProcess:
        return
    for child in parent.children(recursive=True):
        try:
            action(child)
        except psutil.NoSuchProcess:
            continue
    try:
        action(parent)
    except psutil.NoSuchProcess:
        return
