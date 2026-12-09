"""Shared by the statement checks: the acceptance suite's helpers (tests/acceptance/acc.py)."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "acceptance"))

import acc  # noqa: E402,F401
from acc import ROOT, Server  # noqa: E402,F401
