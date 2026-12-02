#!/usr/bin/env python3
"""Typing-only prerequisite (EXPERIMENTAL, not the VPS3 configuration).
Adds ONLY the two hooks that zalo-typing-20261127/apply.py needs inside zalo-js-*.mjs:
  - `connected` flag on the active listener entry
  - function getConnectedZalouserApi(profile)
These are the same exact-anchor replacements as oc1110-port/port.py ("low" file, connected-listener
accessor), without any text-delivery-guard / mention / custom-tool changes.
Usage: typing_prereq.py <path/to/zalo-js-*.mjs>   (explicit file only, never a glob)"""
import sys
if len(sys.argv) != 2:
    sys.exit("usage: typing_prereq.py <zalo-js-file>")
f = sys.argv[1]
s = open(f, encoding="utf-8").read()
if "function getConnectedZalouserApi" in s:
    print("prereq already present:", f); sys.exit(0)
def rep(old, new):
    global s
    if s.count(old) != 1:
        sys.exit(f"ANCHOR MISSING/AMBIGUOUS (count={s.count(old)}): {old[:70]!r}")
    s = s.replace(old, new, 1)
rep("""	let stopped = false;
	let lastWatchdogTickAt = Date.now();
	const onConnected = () => clearTimeout(connectTimer);""", """	let stopped = false;
	let connected = false;
	let lastWatchdogTickAt = Date.now();
	const onConnected = () => {
		connected = true;
		clearTimeout(connectTimer);
	};""")
rep("""	activeListeners.set(profile, {
		accountId: params.accountId,
		stop: cleanup
	});""", """	activeListeners.set(profile, {
		accountId: params.accountId,
		get connected() {
			return connected;
		},
		stop: cleanup
	});""")
rep("async function startZaloListener(params) {", """function getConnectedZalouserApi(profileInput) {
	const { activeListeners, apiByProfile } = getZaloSessionState();
	const profile = normalizeZalouserCredentialProfile(profileInput);
	if (!activeListeners.get(profile)?.connected) return null;
	return apiByProfile.get(profile) ?? null;
}
async function startZaloListener(params) {""")
open(f, "w", encoding="utf-8").write(s)
print("prereq applied:", f)
