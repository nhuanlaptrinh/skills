---
name: openclaw-zalouser-owner-access
description: Synchronize every verified Telegram and Zalo Personal owner of an existing OpenClaw member bot. The updater collects only declared owners (commands.ownerAllowFrom plus CLI IDs), reports undeclared privileged senders without changing them, gives every declared owner the five owner layers (ownerAllowFrom, allowFrom, toolsBySender, elevated, approvals), gives Zalo Personal owners the same no-approval execution as Telegram owners, adds Zalo approval forwarding targets, and checks that each owner is recognized in every sessionKey format. Use when connecting OpenClaw to a Zalo user, adding a cross-channel owner, repairing incomplete owner permissions, or making Zalo owners act without approval prompts like Telegram owners, while preserving existing owners and non-owner safeguards.
---

# OpenClaw Zalo User Owner Access

Use this skill when a member OpenClaw bot must recognize verified identities on
Telegram and/or Zalo Personal as co-owners. It updates only owner/policy fields
in `openclaw.json`; it does not change tokens, providers, models, credentials,
sessions, or QR data.

## Owner standard

Every owner ID, on Zalo Personal and on Telegram, gets all five layers:

1. `commands.ownerAllowFrom`: `telegram:<id>` or `zalouser:<id>`.
2. `allowFrom`: channel DM allowlist, plus the account allowlist when the
   account exists.
3. `toolsBySender` on the canonical `main` agent: `channel:telegram:<id>` or
   `channel:zalouser:<id>`, plus `id:<id>` so the owner is still matched when a
   session key does not encode the channel.
4. `tools.elevated.allowFrom.telegram` or `tools.elevated.allowFrom.zalouser`.
5. Approvals:
   - Telegram: top-level and account-level
     `channels.telegram.execApprovals.approvers`, `approvals.exec.targets`,
     `approvals.plugin.targets`.
   - Zalo Personal: `approvals.exec.targets` and `approvals.plugin.targets`
     with a target `{"channel": "zalouser", "to": "<id>", "accountId": "<zalo account>"}`.
     The Zalo Personal plugin has no `channels.zalouser.execApprovals` block and
     no native approval buttons. Approval forwarding to targets accepts any
     deliverable channel, so Zalo owners receive forwarded approval prompts and
     can answer with `/approve <id> allow-once|deny`.

## No-approval execution for owners

Telegram owners are not asked to approve exec commands because of the agent
policy, not because of a Telegram-only key:

- The `main` agent has `tools.profile: full` and
  `tools.exec: {host: gateway, mode: full, strictInlineEval: false}`.
- The host approvals store keeps agent `main` at `security: full`, `ask: off`.
- The owner's exact `toolsBySender` entry (`{}` or an `alsoAllow` that includes
  exec/process) lifts the wildcard non-owner deny, so the owner can run exec,
  and with `mode: full` / `ask: off` no approval prompt is raised.

The updater gives Zalo owners exactly the same sender policy, so Zalo owners
run commands without approval prompts like Telegram owners. It requires the
full exec policy above and stops with `main_full_exec_required` when it is
missing; fix that first with `set-openclaw-agent-full-exec`. The updater does
not edit the host approvals store.

An existing owner sender entry that still denies runtime tools is relaxed only
for those runtime entries; other fields are preserved. Existing owner entries
that already grant owner tools are left unchanged.

Approvals that OpenClaw requires from everyone, for example persistent
`system-agent` configuration proposals, still need an explicit decision from an
owner. Adding approval targets only decides who receives those prompts; it does
not auto-approve them for any owner.

## Declared owners only

Owners are ONLY the identities Pyan declared:

- `commands.ownerAllowFrom` entries: `telegram:<id>`, `zalouser:<id>` (also
  `zlu:`), and account-qualified `account:<channel>:<accountId>:<id>`;
- IDs passed with `--telegram-id` or `--zalo-id` on the command line.

Nothing else makes someone an owner. Being allowed to DM the bot (channel or
account `allowFrom`), being listed in `tools.elevated.allowFrom`, or having a
`toolsBySender` / `id:<id>` entry that grants extra tools never promotes a
regular user to owner. The updater never grants any owner layer to an ID
outside this declared set, and it stops with
`undeclared_sender_would_be_granted` if a candidate would do so.

Wildcards (`*`), names, usernames, and non-numeric entries are never treated as
owners. Use `--no-discover` to apply only the IDs passed on the command line.

Dry-run and `--check` report how many IDs have owner-like grants in
`tools.elevated.allowFrom` or `toolsBySender` (including group-level maps) but
are not declared owners:

```text
undeclared_privileged_senders=N (not granted, review manually)
```

Only the count is printed. Those senders keep their existing access unchanged;
the updater neither grants them more nor removes what they have. Review them
manually with Pyan.

Other rules:

- When an existing group has an explicit sender allowlist, add the owner to
  that existing list; never create a new group entry or replace `*`.
- When an existing group `toolsBySender` already singles out owners by ID, add
  the missing owners of that channel with the same owner policy.
- Keep the canonical `main` agent on `tools.profile: full` and its full Gateway
  exec policy. Keep the wildcard non-owner deny safeguards, at least
  `group:runtime`, `group:fs`, and `group:messaging`.
- Preserve the existing Zalo group policy by default. Only when the request
  explicitly asks to open all Zalo groups without mention, pass
  `--open-zalo-groups`.

Every verified exact owner synchronized into these layers is approval-authorized
for Skill Workshop lifecycle proposals and persistent `system-agent`
configuration proposals on the canonical agent. This authority requires explicit
approval of each live proposal; it does not set Skill Workshop to auto-apply.

## Preconditions and safety

1. Read the Second AI Brain runbook, the member project note, nearest
   `AGENTS.md`, and the production checklist.
2. Resolve the host OpenClaw root, container, runtime HOME, Telegram account,
   Zalo account, and canonical `main` agent. Never guess an account when more
   than one is enabled.
3. Back up `openclaw.json` under `/root/_Backups` with mode `0700/0600`.
4. Quiesce only the existing Gateway process before applying production policy;
   preserve its Supervisor/tmux manager and respawn the same process entry.
5. Never put real IDs, tokens, cookies, QR payloads, passwords, or private IDs
   in this skill or operational notes. Do not send test messages.

## Workflow

The bundled deterministic updater validates a candidate with the installed
OpenClaw CLI (use `--container` for a Docker member), writes atomically, and
does not restart the Gateway itself.

Dry-run, without passing any ID (owners come from commands.ownerAllowFrom only):

```bash
python3 scripts/update_owner_access.py \
  --openclaw-root /root/Apps/member_vps/docker-users/data/<member>/.openclaw \
  --telegram-account-id <telegram_account> \
  --container user-<member> \
  --runtime-home /home/<member> \
  --runtime-openclaw-root /home/<member>/.openclaw \
  --dry-run
```

Add `--telegram-id <telegram_user_id>` or `--zalo-id <zalo_user_id>` (repeatable)
only to add a new owner that Pyan declared and that is not yet in commands.ownerAllowFrom.

Apply only after reviewing the dry-run and quiescing the Gateway:

```bash
python3 scripts/update_owner_access.py \
  --openclaw-root /root/Apps/member_vps/docker-users/data/<member>/.openclaw \
  --telegram-account-id <telegram_account> \
  --container user-<member> \
  --runtime-home /home/<member> \
  --runtime-openclaw-root /home/<member>/.openclaw \
  --backup-dir /root/_Backups/openclaw-zalouser-owner-access/<member>/<timestamp> \
  --apply
```

Run `--check` with the same arguments after the Gateway is running. It exits
non-zero when changes are still required or when any owner is not recognized in
some sessionKey format. Rerunning `--apply` is idempotent and preserves
unrelated owners, groups, plugin targets, and deny rules. The updater reports
counts and generic change names only; it never prints owner IDs.

OpenClaw `2026.10.6` removed the legacy `skills.workshop.approvalPolicy`
configuration key. Do not add that retired key while synchronizing owner
access.

## Session-key recognition check

`--check` (and the candidate check in dry-run) verifies, for every owner, that
the owner is in `commands.ownerAllowFrom` and that the effective
`toolsBySender` policy is the owner's own entry, not the wildcard, for:

- per-channel-peer DM: `agent:<agent>:<channel>:direct:<owner>`
- per-account-channel-peer DM: `agent:<agent>:<channel>:<account>:direct:<owner>`
- group: `agent:<agent>:<channel>:group:<group>` and group threads
- main session `agent:<agent>:main` and per-peer DM `agent:<agent>:direct:<peer>`,
  both with the channel known from the message provider and with the channel
  unknown (then only `id:<owner>` can match)
- legacy Zalo DM keys `agent:<agent>:zalouser:group:<owner>`

## Verification

```bash
docker exec -e HOME=/home/<member> user-<member> openclaw config validate
docker exec -e HOME=/home/<member> user-<member> openclaw plugins doctor
docker exec -e HOME=/home/<member> user-<member> openclaw channels status --probe
python3 scripts/update_owner_access.py ... --check
```

Confirm one account-level binding to `main`, Telegram and Zalo are
`configured/running/connected/works`, and the Gateway has exactly one live
process under its intended manager. Ask the owner to perform any real command
test; do not send messages automatically.

## Rollback

Stop/quiesce the same Gateway, verify the backup belongs to this operation and
that the live config has not changed unexpectedly, then restore only the backed
up `openclaw.json` with mode/owner preserved. Validate the restored candidate,
respawn the original Gateway entry, and rerun the checks. Keep the backup until
the member confirms stability; never delete credentials or session data.

## Resource

- `scripts/update_owner_access.py`: dry-run/apply/check updater for Telegram and
  Zalo owner policy with declared-owner collection, undeclared privileged sender reporting, and sessionKey checks.
