#!/usr/bin/env python3
"""zalouser typing fix (2026-11-27). Idempotent.
Root cause: core typing keepalive calls typing.start outside the plugin-instance
AsyncLocalStorage scope, so createPluginRuntimeStore() resolves to an empty global
slot: no cached API, getZalouserRuntime() throws -> swallowed -> 'No saved Zalo session'.
Fix: remember the plugin-scoped session state when the listener starts, and make
sendZaloTypingEvent reuse the live connected API from it; never log in for typing
(skip silently when no live session)."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from patchdata import *
roots = targets(sys.argv[1:])
rc = 0
for f in roots:
    s = open(f, encoding="utf-8").read()
    if MARK in s:
        print("already patched:", f); continue
    if s.count(old_typing) != 1 or s.count(old_listen) != 1 or "function getConnectedZalouserApi" not in s:
        print("ANCHOR MISSING, not patched:", f); rc = 2; continue
    s = s.replace(old_typing, new_typing).replace(old_listen, new_listen)
    open(f, "w", encoding="utf-8").write(s)
    print("patched:", f)
sys.exit(rc)
