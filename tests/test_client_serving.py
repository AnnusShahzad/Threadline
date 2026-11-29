"""One backend serves the landing at / and the built canvas at /app/."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from fastapi.testclient import TestClient

from threadline.config import Paths
from threadline.main import create_app


def _with_landing(paths: Paths) -> None:
    paths.client_landing_dir.mkdir(parents=True, exist_ok=True)
    (paths.client_landing_dir / "index.html").write_text(
        "<!doctype html><title>Threadline landing</title>", encoding="utf-8"
    )


def test_root_serves_the_landing_before_the_client_is_built(paths: Paths) -> None:
    _with_landing(paths)
    with TestClient(create_app(paths)) as client:
        response = client.get("/")

    assert response.status_code == 200
    assert "Threadline landing" in response.text


def test_app_route_explains_how_to_build_the_client(paths: Paths) -> None:
    _with_landing(paths)
    with TestClient(create_app(paths)) as client:
        response = client.get("/app/")

    assert response.status_code == 503
    assert "npm run build" in response.text


def test_app_route_serves_the_built_client(paths: Paths) -> None:
    _with_landing(paths)
    paths.client_dist_dir.mkdir(parents=True)
    (paths.client_dist_dir / "index.html").write_text(
        "<!doctype html><title>Threadline canvas</title>", encoding="utf-8"
    )

    with TestClient(create_app(paths)) as client:
        response = client.get("/app/")

    assert response.status_code == 200
    assert "Threadline canvas" in response.text


def test_module_app_imports_outside_repository_root(tmp_path: Path) -> None:
    source_root = Path(__file__).resolve().parents[1] / "src"
    environment = {**os.environ, "PYTHONPATH": str(source_root)}
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "from threadline.main import app; "
                "from uvicorn.importer import import_from_string; "
                "assert import_from_string('threadline.main:app') is app"
            ),
        ],
        cwd=tmp_path,
        env=environment,
        capture_output=True,
        text=True,
        timeout=10,
    )

    assert result.returncode == 0, result.stderr
