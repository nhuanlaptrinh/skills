#!/usr/bin/env python3
"""Synchronize verified Telegram and Zalo owner identities in OpenClaw config.

Every owner (all Zalo Personal and Telegram owner IDs found in the config plus
any IDs passed on the command line) receives the same five owner layers:
ownerAllowFrom, allowFrom, toolsBySender, elevated and approvals. Owners on
Zalo Personal get the same no-approval execution as owners on Telegram.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import pathlib
import re
import shutil
import stat
import subprocess
import tempfile
from typing import Any


NON_OWNER_DENY = {
    "group:runtime",
    "group:fs",
    "group:messaging",
}

CHANNELS = ("telegram", "zalouser")
CHANNEL_LABEL = {"telegram": "Telegram", "zalouser": "Zalo"}
ID_RE = re.compile(r"^\d{5,25}$")
RUNTIME_TOOLS = {"exec", "process", "group:runtime", "bash", "*"}


def fail(message: str) -> "NoReturn":
    raise SystemExit(f"error={message}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Synchronize every Telegram/Zalo owner (auto-collected from the config, "
            "plus optional --telegram-id/--zalo-id) into all owner layers."
        )
    )
    parser.add_argument("--openclaw-root", required=True)
    parser.add_argument("--telegram-id", action="append", default=[])
    parser.add_argument("--zalo-id", action="append", default=[])
    parser.add_argument("--telegram-account-id")
    parser.add_argument("--zalo-account-id", default="default")
    parser.add_argument(
        "--no-discover",
        action="store_true",
        help="Only use IDs passed on the command line (legacy behaviour).",
    )
    parser.add_argument(
        "--open-zalo-groups",
        action="store_true",
        help="Explicitly open Zalo groups and disable mention requirements.",
    )
    parser.add_argument("--container")
    parser.add_argument("--runtime-home", default="/root")
    parser.add_argument("--runtime-openclaw-root", default="/root/.openclaw")
    parser.add_argument(
        "--backup-dir",
        help="Private directory for the pre-change config when using --apply.",
    )
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--dry-run", action="store_true")
    action.add_argument("--apply", action="store_true")
    action.add_argument("--check", action="store_true")
    return parser.parse_args()


def load_json(path: pathlib.Path) -> dict[str, Any]:
    if path.is_symlink() or not path.is_file():
        fail(f"unsafe_config_path:{path}")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        fail(f"invalid_config:{type(exc).__name__}")
    if not isinstance(value, dict):
        fail("config_root_not_object")
    return value


def ensure_dict(parent: dict[str, Any], key: str) -> dict[str, Any]:
    value = parent.get(key)
    if value is None:
        value = {}
        parent[key] = value
    if not isinstance(value, dict):
        fail(f"expected_object:{key}")
    return value


def ensure_list(parent: dict[str, Any], key: str) -> list[Any]:
    value = parent.get(key)
    if value is None:
        value = []
        parent[key] = value
    if not isinstance(value, list):
        fail(f"expected_array:{key}")
    return value


def append_unique(values: list[Any], value: Any) -> bool:
    if value in values or str(value) in [str(v) for v in values]:
        return False
    values.append(value)
    return True


def is_owner_id(value: Any) -> bool:
    return isinstance(value, (str, int)) and not isinstance(value, bool) and bool(
        ID_RE.match(str(value).strip())
    )


def sync_existing_group_allowlists(
    scope: dict[str, Any], owner: str, changes: list[str], label: str
) -> None:
    """Add an owner only to group allowlists that already exist."""
    group_allow = scope.get("groupAllowFrom")
    if (
        isinstance(group_allow, list)
        and "*" not in [str(v) for v in group_allow]
        and append_unique(group_allow, owner)
    ):
        changes.append(f"add {label} group owner allowFrom")
    groups = scope.get("groups")
    if not isinstance(groups, dict):
        return
    for group in groups.values():
        if not isinstance(group, dict):
            continue
        allow = group.get("allowFrom")
        if isinstance(allow, list) and "*" not in allow and append_unique(allow, owner):
            changes.append(f"add {label} existing group owner allowFrom")


def validate_ids(values: list[str], label: str) -> list[str]:
    output: list[str] = []
    for value in values:
        value = value.strip()
        if not ID_RE.match(value):
            fail(f"invalid_{label}_id_at_index:{len(output)}")
        if value not in output:
            output.append(value)
    return output


def agent_entries(config: dict[str, Any]) -> list[dict[str, Any]]:
    agents = config.get("agents")
    if not isinstance(agents, dict):
        return []
    entries = agents.get("list")
    if isinstance(entries, list):
        return [e for e in entries if isinstance(e, dict)]
    by_id = agents.get("entries")
    if isinstance(by_id, dict):
        return [e for e in by_id.values() if isinstance(e, dict)]
    return []


def find_main(config: dict[str, Any]) -> dict[str, Any]:
    agents = config.get("agents")
    if not isinstance(agents, dict):
        fail("agents_missing")
    entries = agents.get("list")
    if isinstance(entries, list):
        matches = [
            entry for entry in entries if isinstance(entry, dict) and entry.get("id") == "main"
        ]
    else:
        entries_by_id = agents.get("entries")
        main = entries_by_id.get("main") if isinstance(entries_by_id, dict) else None
        matches = [main] if isinstance(main, dict) else []
    if len(matches) != 1:
        fail("main_agent_not_unique")
    return matches[0]


def telegram_account(config: dict[str, Any], account_id: str) -> dict[str, Any]:
    channels = ensure_dict(config, "channels")
    telegram = ensure_dict(channels, "telegram")
    accounts = telegram.get("accounts")
    if not isinstance(accounts, dict) or not isinstance(accounts.get(account_id), dict):
        fail("telegram_account_missing")
    return accounts[account_id]


def infer_telegram_account(config: dict[str, Any], requested: str | None) -> str | None:
    if requested:
        return requested
    accounts = config.get("channels", {}).get("telegram", {}).get("accounts", {})
    if not isinstance(accounts, dict):
        return None
    enabled = [key for key, value in accounts.items() if isinstance(value, dict) and value.get("enabled")]
    return enabled[0] if len(enabled) == 1 else None


# --------------------------------------------------------------------------
# Owner discovery
# --------------------------------------------------------------------------


def parse_owner_entry(entry: Any) -> tuple[str, str] | None:
    """Return (channel, id) for ownerAllowFrom entries such as telegram:<id>,
    zalouser:<id>, zlu:<id> or account:<channel>:<accountId>:<id>."""
    text = str(entry).strip()
    parts = text.split(":")
    if len(parts) == 4 and parts[0].lower() == "account":
        channel, sender = parts[1].lower(), parts[3].strip()
    elif len(parts) == 2:
        channel, sender = parts[0].lower(), parts[1].strip()
    else:
        return None
    if channel in ("zlu", "zalo", "zalo-user", "zalopersonal"):
        channel = "zalouser"
    if channel in ("tg",):
        channel = "telegram"
    if channel not in CHANNELS or not ID_RE.match(sender):
        return None
    return channel, sender


def sender_key_owner(key: Any) -> tuple[str | None, str] | None:
    """Parse toolsBySender keys channel:<chan>:<id> and id:<id>."""
    text = str(key).strip()
    if text.startswith("channel:"):
        rest = text[len("channel:"):]
        chan, _, sender = rest.partition(":")
        chan = chan.lower()
        if chan == "zlu":
            chan = "zalouser"
        if chan in CHANNELS and ID_RE.match(sender):
            return chan, sender
        return None
    if text.startswith("id:"):
        sender = text[3:].strip()
        if ID_RE.match(sender):
            return None, sender
    return None


def policy_grants_owner_tools(policy: Any) -> bool:
    """A sender policy is owner-like when it lifts the non-owner wildcard deny."""
    if not isinstance(policy, dict):
        return False
    deny = {str(v) for v in policy.get("deny", []) if isinstance(policy.get("deny"), list)}
    if policy == {}:
        return True
    also = policy.get("alsoAllow")
    allow = policy.get("allow")
    granted = set()
    for lst in (also, allow):
        if isinstance(lst, list):
            granted |= {str(v) for v in lst}
    if granted & RUNTIME_TOOLS and not (deny & RUNTIME_TOOLS):
        return True
    return False


def iter_tools_by_sender(config: dict[str, Any]):
    tools = config.get("tools")
    if isinstance(tools, dict) and isinstance(tools.get("toolsBySender"), dict):
        yield tools["toolsBySender"]
    for agent in agent_entries(config):
        atools = agent.get("tools")
        if isinstance(atools, dict) and isinstance(atools.get("toolsBySender"), dict):
            yield atools["toolsBySender"]


def discover_owners(config: dict[str, Any]) -> tuple[dict[str, list[str]], dict[str, int]]:
    """Declared owners only: commands.ownerAllowFrom. CLI IDs are merged by main().

    Elevated allowlists, toolsBySender keys and channel allowFrom lists never
    make someone an owner.
    """
    found: dict[str, list[str]] = {c: [] for c in CHANNELS}
    sources: dict[str, int] = {}
    commands = config.get("commands")
    owners = commands.get("ownerAllowFrom") if isinstance(commands, dict) else None
    if isinstance(owners, list):
        for entry in owners:
            parsed = parse_owner_entry(entry)
            if parsed and parsed[1] not in found[parsed[0]]:
                found[parsed[0]].append(parsed[1])
                sources["commands.ownerAllowFrom"] = sources.get("commands.ownerAllowFrom", 0) + 1
    return found, sources


def iter_all_tools_by_sender(config: dict[str, Any]):
    yield from iter_tools_by_sender(config)

    def walk(node: Any):
        if isinstance(node, dict):
            tbs = node.get("toolsBySender")
            if isinstance(tbs, dict):
                yield tbs
            for value in node.values():
                yield from walk(value)
        elif isinstance(node, list):
            for value in node:
                yield from walk(value)

    yield from walk(config.get("channels"))


def count_undeclared_privileged_senders(
    config: dict[str, Any], declared: dict[str, list[str]]
) -> int:
    """Count IDs with owner-like grants (elevated or toolsBySender) that are not
    declared owners. They are reported only and never modified."""
    declared_ids = {owner for ids in declared.values() for owner in ids}
    undeclared: set[str] = set()
    tools = config.get("tools")
    elevated = tools.get("elevated") if isinstance(tools, dict) else None
    allow = elevated.get("allowFrom") if isinstance(elevated, dict) else None
    if isinstance(allow, dict):
        for channel, lst in allow.items():
            if not isinstance(lst, list):
                continue
            chan = str(channel).lower()
            for value in lst:
                if is_owner_id(value):
                    sender = str(value).strip()
                    if chan in CHANNELS:
                        if sender not in declared.get(chan, []):
                            undeclared.add(f"{chan}:{sender}")
                    elif sender not in declared_ids:
                        undeclared.add(sender)
    for tbs in iter_all_tools_by_sender(config):
        for key, policy in tbs.items():
            parsed = sender_key_owner(key)
            if not parsed or not policy_grants_owner_tools(policy):
                continue
            channel, sender = parsed
            if channel is not None:
                if sender not in declared.get(channel, []):
                    undeclared.add(f"{channel}:{sender}")
            elif sender not in declared_ids:
                undeclared.add(sender)
    people = {u.split(":", 1)[1] if ":" in u else u for u in undeclared}
    return len(people)


# --------------------------------------------------------------------------
# Transform
# --------------------------------------------------------------------------


def target_present(targets: list[Any], channel: str, owner: str, account_id: str | None) -> bool:
    return any(
        isinstance(item, dict)
        and item.get("channel") == channel
        and str(item.get("to")) == owner
        and (account_id is None or item.get("accountId") in (None, account_id))
        for item in targets
    )


def grant_sender_policy(
    sender: dict[str, Any], key: str, changes: list[str], label: str
) -> None:
    current = sender.get(key)
    if current is None:
        sender[key] = {}
        changes.append(f"grant exact {label} owner sender policy")
        return
    if not isinstance(current, dict):
        fail("expected_object:toolsBySender_entry")
    if policy_grants_owner_tools(current):
        return
    # Existing entry still restricts runtime tools: lift only those denies.
    deny = current.get("deny")
    if isinstance(deny, list):
        kept = [d for d in deny if str(d) not in RUNTIME_TOOLS]
        if kept != deny:
            if kept:
                current["deny"] = kept
            else:
                current.pop("deny")
            changes.append(f"lift runtime deny for exact {label} owner sender policy")
    if not policy_grants_owner_tools(current):
        also = current.get("alsoAllow")
        if also is None:
            current["alsoAllow"] = ["exec", "process"]
        elif isinstance(also, list):
            for tool in ("exec", "process"):
                append_unique(also, tool)
        changes.append(f"allow exec for exact {label} owner sender policy")


def sync_group_sender_policies(
    scope: dict[str, Any], channel: str, owners: list[str], changes: list[str], label: str
) -> None:
    """In existing group toolsBySender maps that single out owners by id, make
    sure every owner of this channel is listed with the same owner policy."""
    groups = scope.get("groups")
    if not isinstance(groups, dict):
        return
    for group in groups.values():
        if not isinstance(group, dict):
            continue
        tbs = group.get("toolsBySender")
        if not isinstance(tbs, dict):
            continue
        template_key = None
        for key, policy in tbs.items():
            parsed = sender_key_owner(key)
            if parsed and policy_grants_owner_tools(policy):
                template_key = key
                break
        if template_key is None:
            continue
        for owner in owners:
            keys = [f"channel:{channel}:{owner}", f"id:{owner}"]
            if any(k in tbs for k in keys):
                for k in keys:
                    if k in tbs and not policy_grants_owner_tools(tbs[k]):
                        grant_sender_policy(tbs, k, changes, f"{label} group")
                continue
            prefix = "id:" if str(template_key).startswith("id:") else f"channel:{channel}:"
            new_key = f"{prefix}{owner}"
            tbs[new_key] = copy.deepcopy(tbs[template_key])
            changes.append(f"add {label} group owner sender policy")


def transform(
    original: dict[str, Any], telegram_ids: list[str], zalo_ids: list[str], telegram_account_id: str | None,
    zalo_account_id: str, open_zalo_groups: bool,
) -> tuple[dict[str, Any], list[str]]:
    updated = copy.deepcopy(original)
    changes: list[str] = []
    owners_by_channel = {"telegram": telegram_ids, "zalouser": zalo_ids}

    channels = ensure_dict(updated, "channels")

    if telegram_ids:
        if not telegram_account_id:
            fail("telegram_account_id_required")
        telegram = ensure_dict(channels, "telegram")
        account = telegram_account(updated, telegram_account_id)
        top_allow = ensure_list(telegram, "allowFrom")
        account_allow = ensure_list(account, "allowFrom")
        approvals = ensure_dict(telegram, "execApprovals")
        approvers = ensure_list(approvals, "approvers")
        account_approvals = ensure_dict(account, "execApprovals")
        account_approvers = ensure_list(account_approvals, "approvers")
        commands = ensure_dict(updated, "commands")
        owner_allow = ensure_list(commands, "ownerAllowFrom")
        elevated = ensure_dict(ensure_dict(updated, "tools"), "elevated")
        elevated_allow = ensure_dict(elevated, "allowFrom")
        elevated_telegram = ensure_list(elevated_allow, "telegram")
        approval_root = ensure_dict(updated, "approvals")
        exec_approval = ensure_dict(approval_root, "exec")
        exec_targets = ensure_list(exec_approval, "targets")
        plugin = ensure_dict(approval_root, "plugin")
        targets = ensure_list(plugin, "targets")
        if plugin.get("enabled") is not True:
            plugin["enabled"] = True
            changes.append("enable plugin approval forwarding")
        if plugin.get("mode") != "targets":
            plugin["mode"] = "targets"
            changes.append("route plugin approvals to exact targets")

        for owner in telegram_ids:
            if append_unique(top_allow, owner):
                changes.append("add Telegram channel allowFrom")
            if append_unique(account_allow, owner):
                changes.append("add Telegram account allowFrom")
            if append_unique(account_approvers, owner):
                changes.append("add Telegram account exec approver")
            if append_unique(owner_allow, f"telegram:{owner}"):
                changes.append("add Telegram owner command permission")
            if append_unique(approvers, owner):
                changes.append("add Telegram exec approver")
            if append_unique(elevated_telegram, owner):
                changes.append("add Telegram elevated owner")
            target = {"channel": "telegram", "to": owner, "accountId": telegram_account_id}
            if not target_present(targets, "telegram", owner, telegram_account_id):
                targets.append(target)
                changes.append("add Telegram plugin approval target")
            if not target_present(exec_targets, "telegram", owner, telegram_account_id):
                exec_targets.append(dict(target))
                changes.append("add Telegram exec approval target")
            sync_existing_group_allowlists(account, owner, changes, "Telegram account")
            sync_existing_group_allowlists(telegram, owner, changes, "Telegram")

    if zalo_ids:
        zalo = ensure_dict(channels, "zalouser")
        dm_allow = ensure_list(zalo, "allowFrom")
        if open_zalo_groups:
            if zalo.get("groupPolicy") != "open":
                zalo["groupPolicy"] = "open"
                changes.append("set Zalo groupPolicy=open")
            group_allow = ensure_list(zalo, "groupAllowFrom")
            if append_unique(group_allow, "*"):
                changes.append("open Zalo group wildcard")
            groups = ensure_dict(zalo, "groups")
            wildcard = ensure_dict(groups, "*")
            if wildcard.get("enabled") is not True:
                wildcard["enabled"] = True
                changes.append("enable Zalo wildcard group")
            if wildcard.get("requireMention") is not False:
                wildcard["requireMention"] = False
                changes.append("disable Zalo group mention requirement")

        accounts = zalo.get("accounts")
        zalo_account = accounts.get(zalo_account_id) if isinstance(accounts, dict) else None
        if isinstance(zalo_account, dict):
            account_dm_allow = ensure_list(zalo_account, "allowFrom")
        else:
            account_dm_allow = None

        commands = ensure_dict(updated, "commands")
        owner_allow = ensure_list(commands, "ownerAllowFrom")
        elevated = ensure_dict(ensure_dict(updated, "tools"), "elevated")
        if elevated.get("enabled") is False:
            fail("tools_elevated_disabled")
        elevated_allow = ensure_dict(elevated, "allowFrom")
        elevated_zalo = ensure_list(elevated_allow, "zalouser")
        # Zalo Personal has no channels.zalouser.execApprovals block; approval
        # forwarding targets accept any deliverable channel, including zalouser.
        approval_root = ensure_dict(updated, "approvals")
        exec_approval = ensure_dict(approval_root, "exec")
        exec_targets = ensure_list(exec_approval, "targets")
        plugin = ensure_dict(approval_root, "plugin")
        plugin_targets = ensure_list(plugin, "targets")
        if plugin.get("enabled") is not True:
            plugin["enabled"] = True
            changes.append("enable plugin approval forwarding")
        if plugin.get("mode") != "targets":
            plugin["mode"] = "targets"
            changes.append("route plugin approvals to exact targets")

        for owner in zalo_ids:
            if append_unique(dm_allow, owner):
                changes.append("add Zalo DM allowFrom")
            if account_dm_allow is not None and append_unique(account_dm_allow, owner):
                changes.append("add Zalo account DM allowFrom")
            if append_unique(owner_allow, f"zalouser:{owner}"):
                changes.append("add Zalo owner command permission")
            if append_unique(elevated_zalo, owner):
                changes.append("add Zalo elevated owner")
            if not target_present(exec_targets, "zalouser", owner, zalo_account_id):
                exec_targets.append({"channel": "zalouser", "to": owner, "accountId": zalo_account_id})
                changes.append("add Zalo exec approval target")
            if not target_present(plugin_targets, "zalouser", owner, zalo_account_id):
                plugin_targets.append({"channel": "zalouser", "to": owner, "accountId": zalo_account_id})
                changes.append("add Zalo plugin approval target")
            sync_existing_group_allowlists(zalo, owner, changes, "Zalo")
            if isinstance(zalo_account, dict):
                sync_existing_group_allowlists(zalo_account, owner, changes, "Zalo account")

    agent = find_main(updated)
    tools = ensure_dict(agent, "tools")
    if tools.get("profile") != "full":
        fail("main_profile_not_full")
    exec_policy = tools.get("exec")
    if not (
        isinstance(exec_policy, dict)
        and exec_policy.get("host") == "gateway"
        and exec_policy.get("mode") == "full"
        and exec_policy.get("strictInlineEval") is False
    ):
        fail("main_full_exec_required")
    sender = ensure_dict(tools, "toolsBySender")
    wildcard = ensure_dict(sender, "*")
    deny = ensure_list(wildcard, "deny")
    for required in sorted(NON_OWNER_DENY):
        if append_unique(deny, required):
            changes.append("preserve non-owner safeguard")
    for channel, ids in owners_by_channel.items():
        label = CHANNEL_LABEL[channel]
        for owner in ids:
            grant_sender_policy(sender, f"channel:{channel}:{owner}", changes, label)
            # id:<owner> covers session keys that do not encode the channel
            # (agent:<id>:main, agent:<id>:direct:<peer>) when the runtime does
            # not pass the message provider.
            if f"id:{owner}" in sender or not any(
                other != channel and owner in owners_by_channel[other] for other in CHANNELS
            ):
                grant_sender_policy(sender, f"id:{owner}", changes, label)
        conf = channels.get(channel)
        if isinstance(conf, dict):
            sync_group_sender_policies(conf, channel, ids, changes, label)
            accounts = conf.get("accounts")
            if isinstance(accounts, dict):
                for acc in accounts.values():
                    if isinstance(acc, dict):
                        sync_group_sender_policies(acc, channel, ids, changes, f"{label} account")

    return updated, changes


# --------------------------------------------------------------------------
# Session-key recognition check
# --------------------------------------------------------------------------


def parse_session_route(session_key: str) -> tuple[str | None, str | None, str | None]:
    """Mirror OpenClaw parseSessionDeliveryRoute. Returns (channel, peerKind, peerId)."""
    base = session_key
    idx = base.rfind(":thread:")
    if idx > 0:
        base = base[:idx]
    parts = base.split(":")
    if parts and parts[0] == "agent":
        if len(parts) < 3:
            return None, None, None
        rest = parts[2:]
    else:
        rest = parts
    if rest[0] == "agent" or len(rest) < 3:
        return None, None, None
    channel = rest[0].lower()
    if len(rest) >= 4 and rest[2] in ("direct", "dm"):
        return channel, rest[2], ":".join(rest[3:])
    return channel, rest[1], ":".join(rest[2:])


def match_sender_policy(
    tbs: dict[str, Any], channel: str | None, sender: str
) -> tuple[str | None, Any]:
    if channel:
        key = f"channel:{channel}:{sender}"
        if key in tbs:
            return key, tbs[key]
    key = f"id:{sender}"
    if key in tbs:
        return key, tbs[key]
    if "*" in tbs:
        return "*", tbs["*"]
    return None, None


def session_key_formats(
    channel: str, owner: str, account_id: str | None, dm_scope: str | None
) -> list[tuple[str, str, str | None]]:
    """Return (format name, session key, channel known from provider?)."""
    acct = account_id or "default"
    formats = [
        ("per-channel-peer DM", f"agent:main:{channel}:direct:{owner}", channel),
        ("per-account-channel-peer DM", f"agent:main:{channel}:{acct}:direct:{owner}", channel),
        ("group", f"agent:main:{channel}:group:1000000001", channel),
        ("group thread", f"agent:main:{channel}:group:1000000001:thread:2000000002", channel),
        ("main session (provider known)", "agent:main:main", channel),
        ("main session (provider unknown)", "agent:main:main", None),
        ("per-peer DM (provider known)", f"agent:main:direct:{owner}", channel),
        ("per-peer DM (provider unknown)", f"agent:main:direct:{owner}", None),
    ]
    if channel == "zalouser":
        formats.append(("legacy Zalo DM", f"agent:main:zalouser:group:{owner}", channel))
    return formats


def check_session_keys(
    config: dict[str, Any], owners_by_channel: dict[str, list[str]],
    telegram_account_id: str | None, zalo_account_id: str,
) -> tuple[bool, list[str]]:
    lines: list[str] = []
    ok = True
    agent = find_main(config)
    agent_tbs = agent.get("tools", {}).get("toolsBySender", {})
    global_tbs = config.get("tools", {}).get("toolsBySender", {})
    owner_allow = [str(v) for v in config.get("commands", {}).get("ownerAllowFrom", []) or []]
    dm_scope = (config.get("session") or {}).get("dmScope")
    lines.append(f"session_dm_scope={dm_scope or 'default(main)'}")
    for channel, ids in owners_by_channel.items():
        account = telegram_account_id if channel == "telegram" else zalo_account_id
        for index, owner in enumerate(ids):
            recognized = any(
                (p := parse_owner_entry(e)) is not None and p == (channel, owner) for e in owner_allow
            )
            if not recognized:
                ok = False
            lines.append(
                f"owner={CHANNEL_LABEL[channel]}#{index + 1} ownerAllowFrom={'ok' if recognized else 'missing'}"
            )
            for name, key, provider in session_key_formats(channel, owner, account, dm_scope):
                route_channel, _, _ = parse_session_route(key)
                effective = route_channel or provider
                source = "agent"
                matched_key, policy = match_sender_policy(agent_tbs, effective, owner)
                if matched_key is None and isinstance(global_tbs, dict):
                    matched_key, policy = match_sender_policy(global_tbs, effective, owner)
                    source = "global"
                good = matched_key is not None and matched_key != "*" and policy_grants_owner_tools(policy)
                if not good:
                    ok = False
                shown = "none" if matched_key is None else (
                    "*" if matched_key == "*" else matched_key.split(":")[0] + ":owner"
                    if matched_key.startswith("id:") else "channel:" + channel + ":owner"
                )
                lines.append(
                    f"  sessionkey[{name}] channel={effective or 'unknown'} "
                    f"toolsBySender={shown}({source}) {'ok' if good else 'FAIL'}"
                )
    return ok, lines


def no_approval_status(root: pathlib.Path, config: dict[str, Any]) -> list[str]:
    """Report the exec approval posture that decides whether owners are prompted."""
    lines = []
    agent = find_main(config)
    exec_cfg = agent.get("tools", {}).get("exec", {})
    lines.append(
        "exec_policy=host:%s,mode:%s,strictInlineEval:%s"
        % (exec_cfg.get("host"), exec_cfg.get("mode"), exec_cfg.get("strictInlineEval"))
    )
    legacy = root / "exec-approvals.json"
    lines.append(f"legacy_exec_approvals_file={'present' if legacy.exists() else 'absent'}")
    return lines


# --------------------------------------------------------------------------
# Validation / IO
# --------------------------------------------------------------------------


def parse_validation_report(output: str) -> dict[str, Any] | None:
    """Parse `openclaw config validate --json`, tolerating warning lines before it."""
    try:
        value = json.loads(output)
        return value if isinstance(value, dict) else None
    except json.JSONDecodeError:
        pass
    start = output.find("\n{")
    if start < 0:
        start = output.find("{")
    else:
        start += 1
    if start < 0:
        return None
    try:
        value = json.loads(output[start:])
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, dict) else None


def _layer_ids(config: dict[str, Any]) -> set[str]:
    """Collect (layer, channel, id) tuples from owner layers."""
    out: set[str] = set()
    commands = config.get("commands")
    if isinstance(commands, dict) and isinstance(commands.get("ownerAllowFrom"), list):
        for entry in commands["ownerAllowFrom"]:
            parsed = parse_owner_entry(entry)
            if parsed:
                out.add(f"owner|{parsed[0]}|{parsed[1]}")
    tools = config.get("tools")
    elevated = tools.get("elevated") if isinstance(tools, dict) else None
    allow = elevated.get("allowFrom") if isinstance(elevated, dict) else None
    if isinstance(allow, dict):
        for channel in CHANNELS:
            for value in allow.get(channel) or [] if isinstance(allow.get(channel), list) else []:
                if is_owner_id(value):
                    out.add(f"elevated|{channel}|{str(value).strip()}")
    for tbs in iter_all_tools_by_sender(config):
        for key in tbs:
            parsed = sender_key_owner(key)
            if parsed:
                out.add(f"sender|{parsed[0] or 'id'}|{parsed[1]}")
    channels = config.get("channels") if isinstance(config.get("channels"), dict) else {}
    for channel in CHANNELS:
        conf = channels.get(channel)
        if not isinstance(conf, dict):
            continue
        scopes = [conf] + [a for a in (conf.get("accounts") or {}).values() if isinstance(a, dict)] if isinstance(conf.get("accounts"), dict) else [conf]
        for scope in scopes:
            lists = [scope.get("allowFrom"), scope.get("groupAllowFrom")]
            groups = scope.get("groups")
            if isinstance(groups, dict):
                lists += [g.get("allowFrom") for g in groups.values() if isinstance(g, dict)]
            for lst in lists:
                if isinstance(lst, list):
                    for value in lst:
                        if is_owner_id(value):
                            out.add(f"allow|{channel}|{str(value).strip()}")
            ea = scope.get("execApprovals")
            if isinstance(ea, dict) and isinstance(ea.get("approvers"), list):
                for value in ea["approvers"]:
                    if is_owner_id(value):
                        out.add(f"approver|{channel}|{str(value).strip()}")
    approvals = config.get("approvals")
    if isinstance(approvals, dict):
        for family in ("exec", "plugin"):
            fam = approvals.get(family)
            if isinstance(fam, dict) and isinstance(fam.get("targets"), list):
                for t in fam["targets"]:
                    if isinstance(t, dict) and is_owner_id(t.get("to")):
                        chan = str(t.get("channel", "")).lower()
                        out.add(f"target|{chan}|{str(t.get('to')).strip()}")
    return out


def assert_only_declared_owners_added(
    original: dict[str, Any], candidate: dict[str, Any], declared: dict[str, list[str]]
) -> None:
    declared_ids = {owner for ids in declared.values() for owner in ids}
    for item in _layer_ids(candidate) - _layer_ids(original):
        _, channel, sender = item.split("|", 2)
        if channel in CHANNELS:
            ok = sender in declared.get(channel, [])
        else:
            ok = sender in declared_ids
        if not ok:
            fail("undeclared_sender_would_be_granted")


def validate_candidate(
    root: pathlib.Path,
    value: dict[str, Any],
    container: str | None,
    runtime_home: str,
    runtime_openclaw_root: str,
) -> None:
    fd, temp_name = tempfile.mkstemp(prefix=".owner-access-candidate-", suffix=".json", dir=root)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(value, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temp_name, 0o600)
        if container:
            runtime_path = str(pathlib.PurePosixPath(runtime_openclaw_root) / pathlib.Path(temp_name).name)
            command = [
                "docker", "exec", "-e", f"HOME={runtime_home}", "-e",
                f"OPENCLAW_CONFIG_PATH={runtime_path}", container,
                "openclaw", "config", "validate", "--json",
            ]
            environment = None
        else:
            command = ["openclaw", "config", "validate", "--json"]
            environment = os.environ.copy()
            environment["OPENCLAW_CONFIG_PATH"] = temp_name
        result = subprocess.run(
            command, check=False, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, env=environment,
        )
        if result.returncode != 0:
            fail("candidate_schema_validation_failed")
        report = parse_validation_report(result.stdout)
        if report is None:
            fail("candidate_schema_validation_unreadable")
        if report.get("valid") is not True:
            fail("candidate_schema_validation_failed")
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)


def atomic_write(path: pathlib.Path, value: dict[str, Any]) -> None:
    original_stat = path.stat()
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(value, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temp_name, stat.S_IMODE(original_stat.st_mode))
        os.chown(temp_name, original_stat.st_uid, original_stat.st_gid)
        os.replace(temp_name, path)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)


def main() -> int:
    args = parse_args()
    cli_telegram = validate_ids(args.telegram_id, "telegram")
    cli_zalo = validate_ids(args.zalo_id, "zalo")
    root = pathlib.Path(args.openclaw_root).expanduser().resolve()
    path = root / "openclaw.json"
    original = load_json(path)

    discovered, sources = ({c: [] for c in CHANNELS}, {})
    if not args.no_discover:
        discovered, sources = discover_owners(original)
    telegram_ids = list(discovered["telegram"])
    zalo_ids = list(discovered["zalouser"])
    for owner in cli_telegram:
        if owner not in telegram_ids:
            telegram_ids.append(owner)
    for owner in cli_zalo:
        if owner not in zalo_ids:
            zalo_ids.append(owner)
    if not (telegram_ids or zalo_ids):
        fail("no_owner_ids_found")

    account_id = infer_telegram_account(original, args.telegram_account_id)
    candidate, changes = transform(
        original,
        telegram_ids,
        zalo_ids,
        account_id,
        args.zalo_account_id,
        args.open_zalo_groups,
    )
    assert_only_declared_owners_added(
        original, candidate, {"telegram": telegram_ids, "zalouser": zalo_ids}
    )
    validate_candidate(
        root, candidate, args.container, args.runtime_home, args.runtime_openclaw_root
    )

    mode = "check" if args.check else "apply" if args.apply else "dry-run"
    print(f"mode={mode}")
    print(f"discovery={'off' if args.no_discover else 'on'}")
    print(f"telegram_owner_count={len(telegram_ids)}")
    print(f"zalo_owner_count={len(zalo_ids)}")
    print(f"cli_telegram_id_count={len(cli_telegram)}")
    print(f"cli_zalo_id_count={len(cli_zalo)}")
    for source, count in sorted(sources.items()):
        print(f"discovered_from[{source}]={count}")
    undeclared = count_undeclared_privileged_senders(
        original, {"telegram": telegram_ids, "zalouser": zalo_ids}
    )
    print(f"undeclared_privileged_senders={undeclared} (not granted, review manually)")
    for line in no_approval_status(root, original):
        print(line)
    print(f"changes_required={str(bool(changes)).lower()}")
    summary: dict[str, int] = {}
    for change in changes:
        summary[change] = summary.get(change, 0) + 1
    for change, count in summary.items():
        print(f"change={change} count={count}")

    if args.check:
        # Check the current file, not the candidate: report what is live now.
        ok, lines = check_session_keys(
            original, {"telegram": telegram_ids, "zalouser": zalo_ids}, account_id, args.zalo_account_id
        )
        for line in lines:
            print(line)
        # Also report whether the candidate would pass, to show remaining gaps.
        cand_ok, _ = check_session_keys(
            candidate, {"telegram": telegram_ids, "zalouser": zalo_ids}, account_id, args.zalo_account_id
        )
        print(f"sessionkey_check={'pass' if ok else 'fail'}")
        print(f"sessionkey_check_after_sync={'pass' if cand_ok else 'fail'}")
        return 1 if (changes or not ok) else 0

    ok, lines = check_session_keys(
        candidate, {"telegram": telegram_ids, "zalouser": zalo_ids}, account_id, args.zalo_account_id
    )
    print(f"candidate_sessionkey_check={'pass' if ok else 'fail'}")
    if not ok:
        for line in lines:
            print(line)
        fail("candidate_sessionkey_check_failed")

    if not args.apply:
        return 0
    if not args.backup_dir:
        fail("backup_dir_required_for_apply")
    backup = pathlib.Path(args.backup_dir).expanduser().resolve()
    try:
        backup.mkdir(parents=True, exist_ok=False)
    except FileExistsError:
        fail("backup_dir_already_exists")
    os.chmod(backup, 0o700)
    before = backup / "openclaw.json.before"
    shutil.copy2(path, before)
    os.chmod(before, 0o600)
    digest = hashlib.sha256(before.read_bytes()).hexdigest()
    sums = backup / "SHA256SUMS"
    sums.write_text(f"{digest}  openclaw.json.before\n", encoding="ascii")
    os.chmod(sums, 0o600)
    atomic_write(path, candidate)
    # Re-read the written file so a partial or malformed write cannot be reported as success.
    load_json(path)
    print("apply=pass")
    print(f"backup_dir={backup}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
