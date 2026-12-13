#!/usr/bin/env python3
"""Shortcut for tools/herodata/gen_herodata.py (see that file)."""
import os
import runpy
import sys

sys.argv[0] = os.path.join(os.path.dirname(os.path.abspath(__file__)), "herodata", "gen_herodata.py")
runpy.run_path(sys.argv[0], run_name="__main__")
