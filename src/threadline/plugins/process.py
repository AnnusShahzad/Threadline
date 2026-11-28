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
