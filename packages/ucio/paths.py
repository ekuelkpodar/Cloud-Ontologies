"""Locate the authoritative ontology files (Turtle is the source of truth)."""

from __future__ import annotations

import os
from pathlib import Path


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def ontology_dir() -> Path:
    env = os.environ.get("UCIO_ONTOLOGY_DIR")
    if env:
        return Path(env)
    packaged = Path(__file__).resolve().parent / "_ontology"
    if packaged.is_dir():
        return packaged
    return repo_root() / "ontology"


def fixtures_dir() -> Path:
    env = os.environ.get("ACI_FIXTURES_DIR")
    if env:
        return Path(env)
    packaged = Path(__file__).resolve().parent.parent / "aci" / "_fixtures"
    if packaged.is_dir():
        return packaged
    return repo_root() / "fixtures"
