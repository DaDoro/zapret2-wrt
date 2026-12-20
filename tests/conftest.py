"""Shared pytest configuration and fixtures for zapret2-wrt tests."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Callable

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
CONVERTER_DIR = REPO_ROOT / "tools" / "flowseal-converter"

if str(CONVERTER_DIR) not in sys.path:
    sys.path.insert(0, str(CONVERTER_DIR))


@pytest.fixture(scope="session")
def fixtures_dir() -> Path:
    """Return path to synthetic Flowseal .bat fixtures."""
    return Path(__file__).resolve().parent / "fixtures"


@pytest.fixture(scope="session")
def flowseal_cache_dir() -> Path | None:
    """Return path to cached upstream Flowseal repo if present, else None."""
    cache_dir = REPO_ROOT / ".cache" / "flowseal"
    return cache_dir if cache_dir.is_dir() else None


@pytest.fixture(scope="session")
def load_fixture(fixtures_dir: Path) -> Callable[[str], str]:
    """Return a helper that reads a synthetic fixture file as UTF-8 text."""

    def _load(name: str) -> str:
        path = fixtures_dir / name
        return path.read_text(encoding="utf-8")

    return _load
