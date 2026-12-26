"""Shared import-path setup only; no fixture, transition or validator logic."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
SIMULATOR_DIR = ROOT / "simulator"


def add_simulator_to_path():
    """Preserve the existing package and direct-file test import behavior."""
    sys.path.insert(0, str(SIMULATOR_DIR))
