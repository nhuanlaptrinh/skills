# Member-local Zalo text delivery guard

Scope: `user-anhlaptrinhthu`, HOME `/root`, OpenClaw and official Zalo plugin 2026.9.9. Installed 2026-10-09 UTC with owner authorization. No shared core, other member, credential, cron or model changes.

## Behavior

- Plain text only for text-only sends; the native Markdown IR renderer converts markup into readable text without native style ranges, keeping ordered-list numbers, visible bullet markers and link destinations. Native attachment/caption delivery is unchanged.
- Text is split at paragraph/word/grapheme boundaries, preserving every character. Parts including `[index/total]` labels are at most 1,000 UTF-16 units. Short replies have no labels.
- Parts and same-destination replies are serialized. A part requires a platform message ID before advancing; there is a 600 ms inter-part delay.
- At most two attempts for an explicit nonzero numeric ZcaApiError rejection without a receipt. There is a 900 ms retry delay. Timeouts, unknown results and missing receipts are never retried blindly. Accepted earlier parts are not resent within the operation.
- Partial errors preserve accepted receipt IDs for the native core; no durable queue is rewritten or replayed. This guard does not implement cross-restart resume or certify device receipt/read status.
- Hash-only per-destination state in `.openclaw/state/zalouser-text-delivery-state.json`, mode 0600, persists counts, status, timestamps and numeric error codes, never message text or raw destination IDs. Up to 256 destinations are retained for seven days. An unrelated successful greeting does not erase an unresolved failure.
- A trusted fixed delivery-status note is appended to `bodyForAgent` on the next admitted message when an unresolved failure exists. Commands, raw inbound body, access policy and route are unchanged. The note instructs the agent not to confuse transcript generation with delivery. This is context for the model, not a guarantee of every future model utterance.
- Local listener watchdog gap tolerance is 180 seconds instead of 35 seconds. Actual socket closure/error and handshake checks are unchanged; stalls longer than 180 seconds still trigger the original recovery.

## Files and validation

Source: `/root/.openclaw/tools/zalo-text-delivery-guard/guard.mjs`.

The active plugin generation is `g-1a924f6fee0b9d62`; narrow imports/hooks are installed in `dist/.setup/send-TNppapKo.mjs`, `monitor-MjxAvdny.mjs` and `zalo-js-wlpw67ZL.mjs`. An official plugin upgrade can replace this generation. Reinspect the active source and review/reapply the hooks before claiming this guard remains installed. Never broad-patch every cached generation.

```bash
docker exec user-anhlaptrinhthu node --experimental-vm-modules --test /root/.openclaw/tools/zalo-text-delivery-guard/test_guard.mjs
docker exec -e HOME=/root user-anhlaptrinhthu openclaw config validate
docker exec -e HOME=/root user-anhlaptrinhthu openclaw plugins doctor
docker exec -e HOME=/root user-anhlaptrinhthu openclaw channels status --probe
```

The test suite uses synthetic text, receipts, destinations and a mocked sender. It never invokes a live Zalo send or creates a new authenticated listener. Live end-to-end delivery requires an explicitly authorized destination and checking the recipient device.

## Rollback

Original bundles, config, consistent SQLite snapshots and change journal: `/root/_Backups/anhlaptrinhthu-zalo-text-20261009T165852Z`.

Restore only the three plugin bundles from `plugin/` to the same active generation, syntax-check them, then use `docker exec user-anhlaptrinhthu supervisorctl restart openclaw-gateway`. The original config and SQLite were not modified by this deployment and must not be rolled back routinely. Restoring the sender/monitor removes the guard imports; preserve the guard source and state for investigation. Do not delete sessions or credentials.
