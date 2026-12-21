"""Locate the core for the relocated base-kit installer utilities."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from kit_paths import CORE

sys.path.insert(0,str(CORE))
import runtime_paths
