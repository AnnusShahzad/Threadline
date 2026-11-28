"""Shared fixtures for the Threadline test suite."""

from __future__ import annotations

from pathlib import Path

import pytest

from threadline.config import Paths


@pytest.fixture
def paths(tmp_path: Path) -> Paths:
    landing_dir = tmp_path / "client-landing"
    landing_dir.mkdir()
    (landing_dir / "index.html").write_text(
        "<!doctype html><title>Threadline landing</title>", encoding="utf-8"
    )
    return Paths(
        data_dir=tmp_path / "data",
        transforms_dir=tmp_path / "transforms",
        plugins_dir=tmp_path / "plugins",
        client_dist_dir=tmp_path / "client-dist",
        client_landing_dir=landing_dir,
    )
