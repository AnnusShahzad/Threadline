"""Child-process deadlines stay bounded when descendants hold pipes open."""

from __future__ import annotations

import asyncio
import os
import sys
import time
from pathlib import Path

import psutil
import pytest

from threadline.plugins.discovery import TransformMetadata
from threadline.plugins.process import (
    ProcessTimeoutError,
    capture_output,
    close_process_transport,
    spawn_kwargs,
)
from threadline.plugins.rate_limit import SourceRateLimiter
from threadline.plugins.registry import (
    PluginRecord,
    PluginRegistry,
    PluginRegistryStore,
    builtin_entity_types,
)
from threadline.plugins.runner import (
    TransformExecutionError,
    TransformRunner,
    TransformRunRequest,
)
from threadline_sdk import EntitySnapshot, SettingSpec


async def test_timeout_kills_pipe_holder_and_preserves_stderr(tmp_path: Path) -> None:
    pid_file = tmp_path / "grandchild.pid"
    script = tmp_path / "holder.py"
    script.write_text(
        "import pathlib\n"
        "import subprocess\n"
        "import sys\n"
        "import time\n"
        "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
        f"pathlib.Path({str(pid_file)!r}).write_text(str(child.pid))\n"
        "sys.stderr.write('diagnostic-before-timeout')\n"
        "sys.stderr.flush()\n"
        "time.sleep(60)\n",
        encoding="utf-8",
    )
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        str(script),
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        **spawn_kwargs(),
    )

    started = time.monotonic()
    with pytest.raises(ProcessTimeoutError) as failure:
        await capture_output(
            process,
            stdout_limit=1024,
            stderr_limit=1024,
            timeout=0.25,
        )
    elapsed = time.monotonic() - started

    assert elapsed < 4
    assert failure.value.stderr == "diagnostic-before-timeout"
    grandchild_pid = int(pid_file.read_text(encoding="utf-8"))
    for _ in range(20):
        if not psutil.pid_exists(grandchild_pid):
            break
        await asyncio.sleep(0.05)
    assert not psutil.pid_exists(grandchild_pid)


async def test_cancelling_capture_kills_pipe_holder_and_settles_readers(tmp_path: Path) -> None:
    pid_file = tmp_path / "cancelled-grandchild.pid"
    script = tmp_path / "holder.py"
    script.write_text(
        "import pathlib\n"
        "import subprocess\n"
        "import sys\n"
        "import time\n"
        "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
        f"pathlib.Path({str(pid_file)!r}).write_text(str(child.pid))\n"
        "time.sleep(60)\n",
        encoding="utf-8",
    )
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        str(script),
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        **spawn_kwargs(),
    )
    capture = asyncio.create_task(
        capture_output(process, stdout_limit=1024, stderr_limit=1024, timeout=10)
    )
    await asyncio.sleep(0.1)
    capture.cancel()

    with pytest.raises(asyncio.CancelledError):
        await capture

    grandchild_pid = int(pid_file.read_text(encoding="utf-8"))
    for _ in range(20):
        if not psutil.pid_exists(grandchild_pid):
            break
        await asyncio.sleep(0.05)
    assert not psutil.pid_exists(grandchild_pid)


async def test_timeout_still_applies_after_child_closes_output_pipes() -> None:
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-c",
        (
            "import sys,time; sys.stderr.write('closed-pipe'); sys.stderr.close(); "
            "sys.stdout.close(); time.sleep(60)"
        ),
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        **spawn_kwargs(),
    )

    started = time.monotonic()
    with pytest.raises(ProcessTimeoutError) as failure:
        await capture_output(
            process,
            stdout_limit=1024,
            stderr_limit=1024,
            timeout=0.25,
        )

    assert time.monotonic() - started < 4
    assert failure.value.stderr == "closed-pipe"


@pytest.mark.skipif(os.name != "posix", reason="POSIX process groups")
async def test_process_group_does_not_kill_the_test_runner() -> None:
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-c",
        "import time; time.sleep(0.1)",
        **spawn_kwargs(),
    )

    assert os.getpgid(process.pid) != os.getpgid(0)
    await process.wait()
    await close_process_transport(process)


async def test_stdin_drain_deadline_kills_plugin_and_releases_semaphore(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    script = tmp_path / "plugin.py"
    script.write_text(
        "import json,os,sys,time\n"
        "if os.environ.get('FAKE_MODE') == 'non_reader':\n"
        "    sys.stderr.write('stdin timeout diagnostic')\n"
        "    sys.stderr.flush()\n"
        "    time.sleep(30)\n"
        "request=json.load(sys.stdin)\n"
        "print(json.dumps({'entities': [{'ref': 'e1', 'type_id': 'domain',"
        " 'value': 'result.example'}], 'edges': []}))\n",
        encoding="utf-8",
    )
    transform = TransformMetadata(
        transform_id="domain_to_record",
        label="Domain to record",
        source_id="test",
        input_type_ids=("domain",),
        output_type_ids=("domain",),
        timeout_seconds=1,
        settings=("api_key",),
    )
    record = PluginRecord(
        plugin_id="fake",
        name="Fake",
        version="1.0.0",
        command=(sys.executable, str(script)),
        directory=tmp_path,
        entities=(),
        transforms=(transform,),
        settings=(SettingSpec(key="api_key", label="API key", secret=True),),
        enabled=True,
        reason=None,
    )
    registry = PluginRegistryStore(
        PluginRegistry(
            [record],
            {entity.type_id: entity for entity in builtin_entity_types()},
            {transform.transform_id: transform},
        )
    )
    runner = TransformRunner(registry, SourceRateLimiter(0.0), concurrency=1)
    request = TransformRunRequest(
        plugin=record,
        transform_id=transform.transform_id,
        source_id=transform.source_id,
        timeout_seconds=1,
        entity=EntitySnapshot(
            ref="input",
            type_id="domain",
            value="seed.example",
            properties={"payload": "x" * (2 * 1024 * 1024)},
        ),
        settings={"api_key": "secret-value"},
    )

    monkeypatch.setenv("FAKE_MODE", "non_reader")
    with pytest.raises(TransformExecutionError) as failure:
        await runner.run(request)
    assert failure.value.code == "timeout"
    assert failure.value.log == "stdin timeout diagnostic"

    monkeypatch.setenv("FAKE_MODE", "ok")
    result = await runner.run(request)
    assert result.entities[0].value == "result.example"
