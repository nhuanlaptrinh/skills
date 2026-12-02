#!/usr/bin/env python3
"""Undo zalo-typing-fix-20261127."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from patchdata import *
for f in targets(sys.argv[1:]):
    s = open(f, encoding="utf-8").read()
    if MARK not in s: print("not patched:", f); continue
    s = s.replace(new_typing, old_typing).replace(new_listen, old_listen)
    open(f, "w", encoding="utf-8").write(s); print("rolled back:", f)
