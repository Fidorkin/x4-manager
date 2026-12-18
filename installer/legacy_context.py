"""Locate the core for the relocated base-kit installer utilities."""
import sys

from kit_paths import CORE

sys.path.insert(0,str(CORE))
import runtime_paths
