# zalo-typing-fix-20261127 (container user-anhlaptrinhthu, zalouser 2026.11.10)
Symptom: "đang gõ..." never shows; log spam `zalouser typing start failed ... No saved Zalo session for profile "default"` every ~3 s during runs, while sends (zalouser-text-guard) succeed.
Root cause: OpenClaw core typing keepalive (typing-lifecycle) calls the channel's typing.start outside the plugin-instance AsyncLocalStorage scope. `createPluginRuntimeStore()` (zalouser sessions + zalouser runtime) then resolves to an empty global fallback slot: no cached live API, and `getZalouserRuntime()` throws "not initialized", which `ensureApi` swallows (`.catch(() => null)`) -> "No saved Zalo session". The credential row in plugin_state is fine.
Fix (zalo-js-*.mjs only): remember the scoped session state when startZaloListener runs; sendZaloTypingEvent now reuses the live connected API (getConnectedZalouserApi or that remembered state) and never logs in; if no live session it skips silently.
Apply (after any zalouser upgrade/reinstall):  python3 /root/.openclaw/patches/zalo-typing-20261127/apply.py   then restart gateway.
Rollback: python3 /root/.openclaw/patches/zalo-typing-20261127/rollback.py   then restart gateway.
Apply order with other patches: after oc1110-port (zalo-text-delivery-guard) – it needs getConnectedZalouserApi from that port.
No .bak made (owner said no backup needed for this patch); rollback.py restores exact original bytes (round-trip tested).
