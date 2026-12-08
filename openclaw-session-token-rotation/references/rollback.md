# Rollback and partial installation

Backups default to `<backup-root>/member_<label>_sessions-70k/<UTC timestamp>/`.
They contain the original `openclaw.json`, consistent SQLite snapshot (`openclaw.sqlite`),
original root `crontab.before`, original `project_config.json.before` (or `registry-was-absent`),
and `AGENTS.md.before` when workspace rules were updated. Keep them private (`0700` / `0600`).

## Disable or pause just one member's automatic reset

1. Read current root cron, `project_config.json`, and the member project note, not only the old backup.
2. To **pause** without deleting: prefix the cron line inside `# BEGIN member_<label>_sessions_70k` ... `# END member_<label>_sessions_70k` with `# PAUSED <YYYY-MM-DD>: <reason> | ` and read `crontab -l` back (`--resume-paused` reverses this).
3. To **remove**: delete only that member's `member_<label>_sessions_70k` cron marker block and confirm no active cron line invokes `member_<label>_sessions` before removing its registry entry. Leave every unrelated job intact.
4. Keep the shared runner, launcher, logs, and transcripts. Other members may share the runner. Never remove the whole Shared Watchdog Center.

Disabling future resets does not undo a session already reset. Never restore an old SQLite database over live conversations.

## Restore a changed threshold, channel scope, or partial install

- Prefer re-running `scripts/install.py --upgrade` (after `--dry-run`) with the desired `--channels` or `--threshold`. Do not hardcode customer constants into shared scripts.
- On an installer error after a backup path is printed, inspect that backup directory, current `project_config.json`, runner, and root crontab. Reconcile only that member's entry/block; never blindly overwrite current shared `crontab` or `project_config.json` with an older snapshot.
- Installer refuses overwriting an existing shared runner whose bytes differ unless using a dedicated `--runtime-name` or performing an explicitly reviewed upgrade.

## Rolling back the handoff note and AGENTS.md rules

- Backups contain `AGENTS.md.before` when `--workspace-dir` was used. To drop only the injected rules without losing later manual edits, delete the two marker blocks (`<!-- BEGIN openclaw-context-handoff -->` ... `<!-- END openclaw-context-handoff -->` and `<!-- BEGIN openclaw-anti-stall -->` ... `<!-- END openclaw-anti-stall -->`, or legacy `zalo-context-handoff` / `zalo-anti-stall`) from the current `AGENTS.md`.
- To stop writing handoff notes while keeping 70k rotation, remove `--handoff-dir <path>` from the member's `run_command` in `project_config.json`. Existing `memory/handoff-*.md` files are harmless and may be removed if desired.
- On OpenClaw `2026.10.6+`, `sessions.reset` retains the `sessionId` behind a new `lifecycleRevision` reset boundary; context recovery uses the archived transcript history and handoff note rather than switching back to an old session ID.
