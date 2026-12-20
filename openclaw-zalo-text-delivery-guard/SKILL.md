---
name: openclaw-zalo-text-delivery-guard
description: Deploy or verify member-local OpenClaw Zalo text splitting, plain-text delivery, receipt-aware retries and failed-delivery context on Docker member VPS instances. Use for long text or OCR replies that are generated but not received; does not repair Zalo login or attachment uploads.
---

# OpenClaw Zalo Text Delivery Guard

## Scope and behavior

Apply only to explicitly requested members. Works with **OpenClaw 2026.9.9 and newer** (core and `zalouser` plugin). It is not tied to one release: the installer parses `openclaw --version` and the plugin `Version:` (YYYY.M.D, beta suffix ignored), refuses anything older than 2026.9.9 or unparseable unless `--force` is given, then locates the three bundle files by code content (monitor = the `monitor-*.mjs` that imports `sendMessageZalouser` and builds `zalouser:group:` targets; sender = that import; low-level sender = its `sendZaloTextMessage` import) and selects a patch profile by anchor detection, not by version number. Each anchor must match exactly once, tolerant of indentation. If none of the profiles matches, the installer stops before changing anything and names the missing anchors (error "Unsupported Zalo bundle layout (nothing was patched)"); there is no half-patching. Re-applying is idempotent. `--force` only bypasses the version gate, never the anchors.

Profiles:
- **legacy** (verified zalouser 2026.9.9, 2026.10.6): the low-level sender returns `{ok, errorCode, errorKind, receipt}`; the guard wraps it directly.
- **modern** (verified zalouser 2026.11.13): the low-level sender throws a stringified `Error` and returns `{messageId, receipt}`. The installer (a) preserves the API code on the thrown error (`errorCode`/`errorKind`, set only for `ZcaApiError` with a nonzero numeric code), (b) wraps the sender in an adapter that returns `{ok:true, receipt.platformMessageIds}` or `{ok:false, errorKind, errorCode}`, (c) chunks via `transportOptions.textChunkLimit ?? ZALO_TEXT_LIMIT` (the guard still caps parts at 1,000 units), and (d) builds partial-delivery results with the native `createAcceptedChannelDeliveryResult` from the parts actually accepted. Retry policy is conservative: one retry only after an explicit nonzero API rejection with no receipt (or an explicit `code: N`/`code=N` in the error text when no kind is attached); timeouts, unknown errors and anything after a receipt are never re-sent.

Verified with the real 2026.9.9 / 10.6 / 11.13 / 12.13 bundles (`scripts/fixtures/` and live `2026.12.13` member upgrades, supporting both inline `zalouser:group:` and `2026.12.10+` `formatZalouserTarget(...)` in `monitor-*.mjs`) and the full 15-case acceptance suite against the npm-installed plugin. The legacy patch output is byte-identical to the previous installer. An unrecognized future layout is refused rather than guessed. It resolves the active generation and Docker mount instead of patching all cached bundles.

All text-only Zalo replies, not just OCR, become plain rendered text with visible list numbers/bullets and link destinations. Parts include `[index/total]` and never exceed 1,000 UTF-16 units; grapheme boundaries and every rendered character are preserved. Replies to one destination are serialized, require a platform message ID per part, and have a 600 ms inter-part delay.

Only explicit numeric API rejections without receipts allow one retry after 900 ms. Unknown/timeout/missing-receipt results, attachments and already acknowledged parts must not be blindly replayed. Partial receipts remain available to the native core. This is not cross-restart resume or proof of device receipt/read status.

Private member-local state contains hashed destinations/content, counts, status, timestamps and numeric codes, never plaintext messages, raw sender IDs or credentials. It has 0600 permissions and a 256-destination cap; inactive destination entries and failure context age out after seven days. A fixed failure-status note reaches the next admitted agent context without changing commands, access policies or raw inbound text. An unrelated successful greeting does not erase the unresolved failure record.

The local watchdog gap threshold is raised from 35 to 180 seconds, or preserved if already at the reviewed 180-second setting. Actual socket close/error/handshake recovery stays enabled. This mitigates observed timer-gap disconnects, not underlying host load or every upstream failure.

## Installation

Read the VPS Second AI Brain, member project note, applicable `AGENTS.md` and production checklist. Resolve the member's actual Gateway HOME and host mount; the normal member directory has `root/` and `home/`, and the active HOME may be `/root`, not `/home/<member>`. The standard container name must be `user-<member-label>` so member watchdog locks cannot be acquired for another member. An active watchdog is allowed a bounded idle wait, default 180 seconds, before the installer stops without mutation.

```bash
SKILL=/root/.agents/skills/openclaw-zalo-text-delivery-guard
# supervisord + bind-mounted HOME (the usual case, 2026.9.9–12.1)
python3 "$SKILL/scripts/install.py" --container user-<member> --member-data-dir /root/Apps/member_vps/docker-users/data/<member>/root --member-home /root --member-label <member> --dry-run
python3 "$SKILL/scripts/install.py" --container user-<member> --member-data-dir /root/Apps/member_vps/docker-users/data/<member>/root --member-home /root --member-label <member> --apply

# watchdog-managed member whose HOME is not a bind mount (data lives inside the container)
python3 "$SKILL/scripts/install.py" --container user-<member> --member-home /root --member-label <member> --in-container-data --dry-run
python3 "$SKILL/scripts/install.py" --container user-<member> --member-home /root --member-label <member> --in-container-data --apply
```

`--in-container-data` and `--member-data-dir` are mutually exclusive. `--replace-stale-guard` may be added after review to overwrite an old `tools/…/guard.mjs` only when no live bundle imports it; hash and payload checks still apply, and this is not `--force`. `--force` only bypasses the version gate, never the anchors.

Dry-run performs compatibility and passive health checks only. Apply holds existing member watchdog locks when available, creates a private timestamped backup, validates staged syntax and all offline tests, installs narrow hooks plus the member-local payload, and restarts the existing Gateway (Supervisor `openclaw-gateway`, or the watchdog launcher via TERM on `$HOME/.openclaw/gateway.pid`) if code changed. After a restart it waits until `config validate` succeeds and `channels status --probe` shows no regression before accepting the install. Re-running an unchanged installation is idempotent and does not restart it.

Backups include exact bundles, any previous payload, config and consistent existing main/state SQLite snapshots. The installer never changes config, credentials, models, cron, shared core, queues or session content. It fails on ambiguous generation/mount/anchors, changed files during staging, versions older than 2026.9.9 (without --force), unmatched bundle anchors, an unrecognized Gateway manager, a missing bind-mount when `--member-data-dir` is used, or new validation faults. On failure after mutation it restores only its own changed files and the original Gateway service; it never restores live session databases routinely.

If Zalo was already unauthenticated, the guard can be installed, but the report must still say Zalo is not usable. Do not initiate QR login, replace credentials or replay queues without separate owner authorization. A healthy preexisting Zalo/Telegram channel must remain healthy after the controlled reload; the installer uses a reconnect grace window before declaring a regression.

## OpenClaw 2026.12.1

From 2026.12.1 the live Gateway process is `node … openclaw.mjs gateway run` (or `openclaw gateway run`), not the old process name `openclaw-gateway`. The installer finds the PID by reading `/proc/<pid>/cmdline` for a node/openclaw argv ending in `gateway run`, and skips `sh`/`bash`/`dash`/`timeout`/`pgrep` wrappers. On 2026.9.9–11.x, if no such process exists, it still falls back to `pgrep -f ^openclaw-gateway$`. Core `dist` is taken from the `openclaw.mjs` argument when present, otherwise from `which openclaw`. Manager detection walks up to six parent processes and accepts `supervisord` or a command line containing `openclaw-gateway-watchdog.sh`.

Failed Docker/CLI commands now surface a short command prefix plus the trailing stderr in the `RuntimeError`, instead of only `docker (exit 1)`.

After a Gateway restart the installer waits for readiness before acceptance: `config validate` may be retried while startup migrations or SQLite maintenance run, then `channels status --probe` must keep previously healthy Zalo/Telegram channels healthy. `plugins doctor` is compared by new warning lines (and retried if the first report is empty while the Gateway is still busy), not by a raw stdout mismatch during startup.

### Long-text behaviour

Without the guard, 2026.12.1 already splits Zalo text at a hard 2000 UTF-16-unit cap and sends the parts in sequence, with no `[index/total]` prefix and no retry. If a middle part fails, later parts are dropped. A reply of about 1000 words (6000+ characters) becomes three or four native parts.

With the guard, parts are still capped at 1,000 UTF-16 units and labelled `[index/total]`. Each later part is sent only after Zalo acknowledges a platform message ID for the previous one. The conservative retry policy is unchanged: only an explicit numeric API rejection with no receipt is retried once.

Verified on OpenClaw 2026.12.1 on 2026-12-03 (Asia/Saigon) with `anhlaptrinhthu` (supervisord, bind-mounted HOME) and `dinh` (watchdog/wrapper, data inside the container). Offline acceptance was 15/15 on both members.

## Verification and handoff

The installed member payload is `<HOME>/.openclaw/tools/zalo-text-delivery-guard/`. `deployment.json` records only paths/version/hashes and lets its tests follow that member's active source instead of a hardcoded member or hashed filename.

```bash
docker exec user-<member> node --experimental-vm-modules --test <HOME>/.openclaw/tools/zalo-text-delivery-guard/test_guard.mjs
```

Tests use synthetic destinations, text and receipts, a mocked native sender, and temporary private state. They never send a live message or create a second authenticated listener. After install, report the backup, offline tests, config validation, each channel's actual status, any preexisting diagnostic and whether a real device test was performed. Update the affected member note and VPS change journal. Live delivery testing requires an authorized recipient and handset receipt check.

An upgrade can replace the active generation or core finalizer. Re-run dry-run and tests after upgrading; stop when anchors change; the anchor check reports exactly which one. Offline tests: `python3 scripts/test_install.py` (version gate and real 2026.9.9/10.6/11.13 bundle fixtures in `scripts/fixtures/`). Do not assume a guard in an old cached generation remains active. Copy this whole skill folder, including assets and scripts, to another authorized host for reuse; no member data or credentials are needed.
