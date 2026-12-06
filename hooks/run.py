#!/usr/bin/env python3
"""Hook entry point. Claude Code pipes the hook payload to this file as JSON."""
import os
import sys

sys.dont_write_bytecode = True  # a hook must not leave __pycache__ in the plugin folder
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    from onceburned.engine import main
except Exception:
    sys.exit(0)  # fail open: a guard must never be the reason a session stops working

if __name__ == "__main__":
    main()
