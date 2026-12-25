#!/usr/bin/env python3
"""Reset idle Zalo and/or Telegram OpenClaw sessions after a bounded token threshold."""

import argparse
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile
import time


CHANNEL_MAP = {
    "zalo": ("zalouser",),
    "telegram": ("telegram",),
    "both": ("zalouser", "telegram"),
}


def prefixes_for_channels(agent, channels):
    return [f"agent:{agent}:{channel}:" for channel in CHANNEL_MAP[channels]]


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--container", required=True)
    parser.add_argument("--member-home", required=True)
    parser.add_argument("--agent", default="main")
    parser.add_argument(
        "--channels",
        choices=("both", "zalo", "telegram"),
        help="Convenience selector for Zalo, Telegram, or both when --key-prefix is not given.",
    )
    parser.add_argument(
        "--key-prefix",
        action="append",
        dest="key_prefixes",
        help="Repeatable. Allowed: agent:<agent>:zalouser: and agent:<agent>:telegram:. Defaults to both.",
    )
    parser.add_argument("--threshold", type=int, default=70000)
    parser.add_argument(
        "--force-threshold",
        type=int,
        default=180000,
        help="Hard token cap (default 180000, 0 to disable) that forces immediate reset even when active or within active-window-seconds.",
    )
    parser.add_argument("--active-window-seconds", type=int, default=180)
    parser.add_argument("--state-dir", type=Path, default=Path("/root/Automation/watchdog/shared_self_healing/state"))
    parser.add_argument("--max-resets-per-run", type=int, default=1)
    parser.add_argument(
        "--reset-receipt-mode",
        choices=("auto", "new-session-id", "reset-boundary"),
        default="auto",
        help="Receipt proof after sessions.reset. Older 2026.9.9+ builds return a new sessionId; 2026.10.6+ keeps "
             "the sessionId and changes lifecycleRevision with zeroed fresh counters. 'auto' (default) accepts either proof.",
    )
    parser.add_argument(
        "--handoff-dir",
        type=Path,
        help="Host directory (inside the member workspace, e.g. <data>/.openclaw/workspace/memory) "
             "where a short handoff note is written before each reset. Omit to disable.",
    )
    parser.add_argument(
        "--handoff-messages",
        type=int,
        default=40,
        help="How many most recent transcript messages to read for the handoff note.",
    )
    parser.add_argument(
        "--max-force-deferral-seconds",
        type=int,
        default=1800,
        help="A busy session over --force-threshold is never reset; after it has been deferred this long the runner "
             "logs force_deferral_exceeded every run so an operator can look (default 1800, alert only).",
    )
    parser.add_argument(
        "--no-busy-probe",
        action="store_true",
        help="Skip the in-container SQLite probe for pending inputs / unsettled ingress events (gateway API signals only).",
    )
    parser.add_argument(
        "--no-queue-repair",
        action="store_true",
        help="Do not dead-letter ingress events stuck behind a cancelled user-stop pending input (report only).",
    )
    parser.add_argument(
        "--stuck-min-attempts",
        type=int,
        default=2,
        help="Minimum failed redelivery attempts before a stuck ingress event is dead-lettered (default 2).",
    )
    parser.add_argument(
        "--handoff-container-dir",
        help="Absolute path INSIDE the container for handoff notes, written via docker exec (use instead of "
             "--handoff-dir for members whose data dir lives inside the container / overlay).",
    )
    parser.add_argument(
        "--subagent-grace-seconds",
        type=int,
        default=180,
        help="Defer resetting a parent session while a child subagent/task is running, or for this many seconds after "
             "the child ended / its completion was delivered (default 180), so the parent can wake up and deliver.",
    )
    parser.add_argument(
        "--subagent-pending-delivery-max-seconds",
        type=int,
        default=1800,
        help="A finished child whose completion delivery is still pending/undelivered defers the parent reset for at "
             "most this long after the child ended (default 1800); older stale 'pending' rows do not block forever.",
    )
    parser.add_argument(
        "--recent-activity-grace-seconds",
        type=int,
        default=120,
        help="Defer resetting a session (force mode included) whose updatedAt/lastActivityAt/lastInteractionAt is "
             "within this many seconds (default 120, 0 disables).",
    )
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Override the OpenClaw 2026.9.9 minimum-version gate and the expectedSessionId probe.",
    )
    args = parser.parse_args()
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", args.agent):
        parser.error("invalid agent")
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", args.container):
        parser.error("invalid container")
    if args.channels and args.key_prefixes:
        parser.error("use either --channels or --key-prefix, not both")
    if not args.key_prefixes:
        args.key_prefixes = prefixes_for_channels(args.agent, args.channels or "both")
    allowed = set(prefixes_for_channels(args.agent, "both"))
    seen = set()
    prefixes = []
    for prefix in args.key_prefixes:
        if prefix not in allowed:
            parser.error("only this agent's zalouser or telegram prefixes are allowed")
        if prefix not in seen:
            seen.add(prefix)
            prefixes.append(prefix)
    args.key_prefixes = prefixes
    args.key_prefix = prefixes[0]
    if args.threshold <= 0 or args.active_window_seconds < 180 or args.max_resets_per_run < 1:
        parser.error("positive threshold, idle >= 180 seconds and positive reset limit required")
    if args.force_threshold < 0 or (args.force_threshold > 0 and args.force_threshold < args.threshold):
        parser.error("force-threshold must be 0 or >= threshold")
    if not args.state_dir.is_absolute() or not Path(args.member_home).is_absolute():
        parser.error("HOME and state directory must be absolute")
    if args.handoff_dir is not None and not args.handoff_dir.is_absolute():
        parser.error("handoff directory must be absolute")
    if not 4 <= args.handoff_messages <= 200:
        parser.error("handoff-messages must be between 4 and 200")
    if args.handoff_container_dir is not None:
        if args.handoff_dir is not None:
            parser.error("use either --handoff-dir or --handoff-container-dir, not both")
        if not args.handoff_container_dir.startswith("/") or not re.fullmatch(r"[A-Za-z0-9_./-]+", args.handoff_container_dir):
            parser.error("handoff-container-dir must be an absolute, plain path inside the container")
    if args.subagent_grace_seconds < 0 or args.subagent_pending_delivery_max_seconds < 0 or args.recent_activity_grace_seconds < 0:
        parser.error("grace windows must be >= 0")
    if args.max_force_deferral_seconds < 60 or args.stuck_min_attempts < 1:
        parser.error("max-force-deferral-seconds >= 60 and stuck-min-attempts >= 1 required")
    return args


MIN_OPENCLAW = (2026, 9, 9)
RESET_BOUNDARY_SINCE = (2026, 10, 6)
VERSION_PATTERN = re.compile(r"(?i)\b(?:openclaw\s+)?(\d{4})\.(\d{1,2})\.(\d{1,2})\b")


def parse_openclaw_version(text):
    if not text:
        return None
    match = VERSION_PATTERN.search(text)
    if not match:
        return None
    version = (int(match.group(1)), int(match.group(2)), int(match.group(3)))
    if not (1 <= version[1] <= 12 and 1 <= version[2] <= 31):
        return None
    return version


def format_openclaw_version(version):
    return f"{version[0]}.{version[1]}.{version[2]}"


def feature_flag(value):
    if value is True:
        return "yes"
    if value is False:
        return "no"
    return "unknown"


def container_exec(args, shell_command, timeout=30):
    command = [
        "docker", "exec", "-e", f"HOME={args.member_home}", args.container,
        "sh", "-lc", shell_command,
    ]
    return subprocess.run(command, capture_output=True, text=True, timeout=timeout)


def read_openclaw_version(args):
    result = container_exec(args, "openclaw --version")
    raw = "\n".join(part for part in (result.stdout, result.stderr) if part).strip()
    if result.returncode:
        raise RuntimeError("openclaw --version failed inside the container")
    return parse_openclaw_version(raw), raw


def probe_openclaw_features(args, version):
    expected = None
    try:
        result = container_exec(
            args,
            'bin=$(command -v openclaw); root=$(dirname "$(readlink -f "$bin")"); '
            'if [ -z "$root" ] || [ ! -d "$root/dist" ]; then echo expectedSessionId=unknown; '
            'elif grep -ql expectedSessionId "$root/dist"/*.mjs 2>/dev/null; then echo expectedSessionId=yes; '
            'else echo expectedSessionId=no; fi',
            timeout=45,
        )
        output = result.stdout or ""
        if "expectedSessionId=yes" in output:
            expected = True
        elif "expectedSessionId=no" in output:
            expected = False
    except (OSError, subprocess.TimeoutExpired):
        expected = None
    if expected is None and version is not None:
        expected = version >= (2026, 9, 7)
    reset_boundary = bool(version and version >= RESET_BOUNDARY_SINCE)
    return {
        "expected_session_id": expected,
        "reset_boundary": reset_boundary,
        "new_session_id_proof": bool(version and version < RESET_BOUNDARY_SINCE),
        "full_path": reset_boundary,
        "receipt_mode": "auto",
    }


def require_openclaw_support(args, version, raw, features):
    forced = bool(getattr(args, "force", False))
    if version is None:
        message = (
            f"cannot parse OpenClaw version from {raw!r}; "
            "this skill supports OpenClaw 2026.9.9 and newer"
        )
        if not forced:
            raise RuntimeError(message + ". Pass --force to override.")
        print("openclaw_version=unknown warning=unparsed force=true")
    elif version < MIN_OPENCLAW:
        message = (
            f"OpenClaw {format_openclaw_version(version)} is older than 2026.9.9; "
            "this skill supports OpenClaw 2026.9.9 and newer"
        )
        if not forced:
            raise RuntimeError(message + ". Pass --force to override.")
        print(f"openclaw_version={format_openclaw_version(version)} warning=below_minimum force=true")
    if features.get("expected_session_id") is False and not forced:
        raise RuntimeError(
            "this OpenClaw build does not appear to support sessions.reset expectedSessionId; "
            "pass --force to override"
        )
    return features


def detect_openclaw(args):
    version, raw = read_openclaw_version(args)
    features = probe_openclaw_features(args, version)
    require_openclaw_support(args, version, raw, features)
    label_ver = format_openclaw_version(version) if version else "unknown"
    print(
        f"openclaw_version={label_ver} min=2026.9.9 "
        f"expectedSessionId={feature_flag(features.get('expected_session_id'))} "
        f"reset_boundary={feature_flag(features.get('reset_boundary'))} "
        f"path={'full' if features.get('full_path') else 'compat'} "
        f"receipt={features.get('receipt_mode')} "
        f"force={str(bool(getattr(args, 'force', False))).lower()}"
    )
    return version, features


def run_rpc(args, method, params):
    command = [
        "docker", "exec", "-e", f"HOME={args.member_home}", args.container,
        "sh", "-lc",
        'if [ -f "$HOME/.openclaw/gateway.env" ]; then set -a; . "$HOME/.openclaw/gateway.env"; set +a; fi; '
        "openclaw gateway call " + shlex.quote(method) + " --json --params " + shlex.quote(
            json.dumps(params, separators=(",", ":"))
        ) + " --timeout 30000",
    ]
    result = subprocess.run(command, capture_output=True, text=True, timeout=45)
    if result.returncode:
        raise RuntimeError("Gateway RPC failed")
    try:
        response = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError("Gateway RPC returned invalid JSON") from exc
    if not isinstance(response, dict) or response.get("ok") is False:
        raise RuntimeError("Gateway RPC returned an error")
    return response


def list_sessions(args):
    response = run_rpc(args, "sessions.list", {"agentId": args.agent, "limit": 1000})
    sessions = response.get("sessions")
    if not isinstance(sessions, list) or response.get("hasMore"):
        raise RuntimeError("Gateway session listing is incomplete")
    return [session for session in sessions if isinstance(session, dict)]


def label(key):
    digest = hashlib.sha256(key.encode()).hexdigest()[:10]
    parts = key.split(":")
    return ":".join(parts[:3]) + "#" + digest


def numeric(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)) and math.isfinite(value):
        return int(value)
    if isinstance(value, str) and value.isdigit():
        return int(value)
    return None


def active(session):
    return (
        session.get("hasActiveRun") is True
        or bool(session.get("activeRunIds"))
        or str(session.get("status", "")).lower() in {"queued", "running", "processing", "starting", "waiting"}
    )


# --- Busy probe and stuck-queue repair (OpenClaw 2026.12.x SQLite schema) -------------------------------
# Incident 2026-12-09 (VPS3 anhlaptrinhthu): a forced reset hit a Zalo DM session while a turn was running.
# OpenClaw cancelled that turn's pending input with end_cause=user-stop, but the channel ingress event that
# carried it stayed pending. user-stop inputs are not retryable, so every redelivery failed with
# "Pending input idempotency key conflicts with the accepted input" and blocked every later message in the
# lane. The runner therefore (1) never resets a session with an active run, non-terminal pending inputs or
# unsettled ingress events, in idle and force mode alike, and (2) dead-letters such a stuck event the same
# way OpenClaw's drain does after its retry limit (status=failed, failed_reason=retry-limit-exceeded).

CONTAINER_DB_SCRIPT = r"""
import json, os, sqlite3, sys, time
p = json.loads(sys.argv[1])
home = os.environ.get("HOME", "/root")
state_db = os.path.join(home, ".openclaw/state/openclaw.sqlite")
agent_db = os.path.join(home, ".openclaw/agents", p["agent"], "agent/openclaw-agent.sqlite")
TERMINAL = ("cancelled", "consumed", "completed", "failed", "interrupted")
def connect(path, write=False):
    c = sqlite3.connect(path if write else "file:" + path + "?mode=ro", uri=not write, timeout=15)
    c.execute("pragma busy_timeout=15000")
    return c
def has(c, table):
    return c.execute("select 1 from sqlite_master where type='table' and name=?", (table,)).fetchone() is not None
def lane(key):
    parts = key.split(":")
    return (parts[2], ":".join(parts[3:])) if len(parts) >= 5 else (None, None)
if not os.path.exists(state_db):
    print(json.dumps({"ok": False, "reason": "db_missing"})); sys.exit(0)
a = None
agent_error = None
if os.path.exists(agent_db):
    try:
        a = connect(agent_db)
        a.execute("select count(*) from sqlite_master").fetchone()
    except sqlite3.Error as exc:
        # Older bundled SQLite (< 3.38, e.g. Ubuntu 22.04 / Python 3.10) cannot parse generated
        # columns using JSON '->>' syntax: "malformed database schema ... near ">>"".
        a = None
        agent_error = type(exc).__name__
else:
    agent_error = "missing"
s = connect(state_db, write=p["mode"] == "repair" and p.get("apply") is True)
if p["mode"] == "subagents":
    out = {"ok": True, "subagent_runs": [], "task_runs": [], "tables": []}
    if has(s, "subagent_runs"):
        out["tables"].append("subagent_runs")
        cols = {r[1] for r in s.execute("pragma table_info(subagent_runs)")}
        ctrl = "controller_session_key" if "controller_session_key" in cols else "NULL"
        for rid, child, controller, requester, created, payload in s.execute(
                "select run_id, child_session_key, %s, requester_session_key, created_at, payload_json from subagent_runs" % ctrl):
            out["subagent_runs"].append({"child_session_key": child, "controller_session_key": controller,
                                         "requester_session_key": requester, "created_at": created, "payload_json": payload})
    if has(s, "task_runs"):
        out["tables"].append("task_runs")
        for requester, owner, child, runtime, status, ended in s.execute(
                "select requester_session_key, owner_key, child_session_key, runtime, status, ended_at from task_runs "
                "where runtime='subagent' or child_session_key is not null"):
            out["task_runs"].append({"requester_session_key": requester, "owner_key": owner, "child_session_key": child,
                                     "runtime": runtime, "status": status, "ended_at": ended})
    print(json.dumps(out)); sys.exit(0)
if p["mode"] == "probe":
    out = {}
    for key in p["keys"]:
        pending = ingress = 0
        if a is None:
            pending = None
        elif has(a, "session_pending_inputs"):
            q = "select count(*) from session_pending_inputs where session_key=? and state not in (%s)" % ",".join("?" * len(TERMINAL))
            pending = a.execute(q, (key,) + TERMINAL).fetchone()[0]
        channel, lane_key = lane(key)
        if channel and has(s, "channel_ingress_events"):
            ingress = s.execute(
                "select count(*) from channel_ingress_events where channel_id=? and lane_key=? and status in ('pending','claimed')",
                (channel, lane_key)).fetchone()[0]
        out[key] = {"pending_inputs": pending, "ingress_unsettled": ingress}
    print(json.dumps({"ok": True, "sessions": out, "agent_db": "python" if a is not None else "unavailable",
                      "agent_error": agent_error})); sys.exit(0)
found = []
if a is None:
    print(json.dumps({"ok": False, "reason": "agent_db_unavailable", "agent_error": agent_error})); sys.exit(0)
if has(a, "session_pending_inputs") and has(s, "channel_ingress_events"):
    rows = a.execute(
        "select session_key, message_json from session_pending_inputs "
        "where state='cancelled' and end_cause='user-stop' and consumed_event_id is null").fetchall()
    for key, raw in rows:
        if not isinstance(key, str) or not any(key.startswith(x) for x in p["prefixes"]):
            continue
        try:
            transport = json.loads(raw).get("__openclaw", {}).get("transport", {})
        except (ValueError, AttributeError):
            continue
        mid, channel = transport.get("messageId"), transport.get("channel")
        if not isinstance(mid, str) or not isinstance(channel, str) or lane(key)[0] != channel:
            continue
        event_id = mid.split(":")[0]
        row = s.execute(
            "select status, attempts, last_error, claim_token, lane_key from channel_ingress_events where channel_id=? and event_id=?",
            (channel, event_id)).fetchone()
        if not row or row[0] != "pending" or row[3] is not None or row[4] != lane(key)[1]:
            continue
        if row[2] != "turn-abandoned" or (row[1] or 0) < p["min_attempts"]:
            continue
        done = False
        if p.get("apply") is True:
            now = int(time.time() * 1000)
            cur = s.execute(
                "update channel_ingress_events set status='failed', failed_at=?, failed_reason='retry-limit-exceeded', "
                "last_error=?, claim_token=NULL, claim_owner=NULL, claimed_at=NULL, updated_at=? "
                "where channel_id=? and event_id=? and status='pending' and claim_token is null",
                (now, "rotation-runner dead-letter: cancelled user-stop pending input blocks the lane", now, channel, event_id))
            s.commit()
            done = cur.rowcount == 1
        found.append({"key": key, "event": event_id, "attempts": row[1], "repaired": done})
print(json.dumps({"ok": True, "stuck": found}))
"""


def container_db(args, params, timeout=45):
    """Run the bundled SQLite helper inside the member container. Returns parsed JSON or None when unavailable."""
    payload = dict(params, agent=args.agent)
    command = "python3 -c " + shlex.quote(CONTAINER_DB_SCRIPT) + " " + shlex.quote(json.dumps(payload, separators=(",", ":")))
    try:
        result = container_exec(args, command, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode:
        return None
    try:
        data = json.loads((result.stdout or "").strip().splitlines()[-1])
    except (ValueError, IndexError):
        return None
    return data if isinstance(data, dict) and data.get("ok") is True else None



# --- Subagent / busy guard helpers (incident 2026-12-26 Demo_AH) -------------------------------------
NODE_AGENT_QUERY = r"""
const fs = require("fs");
let input = "";
process.stdin.on("data", (c) => { input += c; });
process.stdin.on("end", () => {
  try {
    const req = JSON.parse(input);
    const { DatabaseSync } = require("node:sqlite");
    const db = new DatabaseSync(req.path, { readOnly: true });
    const tables = db.prepare("select name from sqlite_master where type='table'").all().map((r) => r.name);
    const out = { ok: true, pending: {}, children: [] };
    if (tables.includes("session_pending_inputs")) {
      const st = db.prepare("select count(*) as n from session_pending_inputs where session_key=? and state not in ('cancelled','consumed','completed','failed','interrupted')");
      for (const k of req.keys) out.pending[k] = st.get(k).n;
    } else {
      out.pending_missing = true;
    }
    if (tables.includes("session_nodes")) {
      out.children = db.prepare("select session_key, parent_session_key, spawned_by, status, updated_at, last_activity_at from session_nodes where parent_session_key is not null or spawned_by is not null").all();
    } else {
      out.nodes_missing = true;
    }
    console.log(JSON.stringify(out));
  } catch (e) {
    console.log(JSON.stringify({ ok: false, error: String((e && e.message) || e).slice(0, 200) }));
  }
});
"""


def node_agent_query(args, keys):
    """Read-only fallback for openclaw-agent.sqlite through the container's Node (node:sqlite), used when the
    container's Python sqlite3 cannot open the DB (generated column syntax '->>' needs SQLite >= 3.38)."""
    path = f"{args.member_home.rstrip('/')}/.openclaw/agents/{args.agent}/agent/openclaw-agent.sqlite"
    command = [
        "docker", "exec", "-i", "-e", f"HOME={args.member_home}", args.container,
        "node", "-e", NODE_AGENT_QUERY,
    ]
    try:
        result = subprocess.run(command, input=json.dumps({"path": path, "keys": list(keys)}),
                                capture_output=True, text=True, timeout=45)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode:
        return None
    try:
        data = json.loads((result.stdout or "").strip().splitlines()[-1])
    except (ValueError, IndexError):
        return None
    return data if isinstance(data, dict) and data.get("ok") is True else None


SUBAGENT_TERMINAL_EXEC = {"terminal", "done", "completed", "succeeded", "failed", "error", "killed", "cancelled",
                          "canceled", "timeout", "timed_out", "aborted", "interrupted"}
SUBAGENT_SETTLED_DELIVERY = {"delivered", "discarded", "failed", "not_applicable", "not-applicable", "suppressed",
                             "skipped", "none", "expired"}
TASK_TERMINAL = {"succeeded", "failed", "timed_out", "cancelled", "canceled", "lost", "completed", "done", "error",
                 "killed", "timeout"}
ACTIVE_SUBAGENT_RUN_STATES = {"active", "running", "pending", "queued", "starting", "waiting"}


def _subagent_payload(raw):
    try:
        data = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    inner = data.get("parentCompletion")
    return inner if isinstance(inner, dict) else data


def subagent_guard(args, keys, node_children=None):
    """Map parent session key -> list of guard reasons from state/openclaw.sqlite (subagent_runs, task_runs).

    Reasons: subagent_running, subagent_recent(<s>s), subagent_delivery_pending, task_running.
    Returns (result, ok). ok=False means the state DB could not be read.
    """
    grace_ms = getattr(args, "subagent_grace_seconds", 180) * 1000
    pending_max_ms = getattr(args, "subagent_pending_delivery_max_seconds", 1800) * 1000
    now_ms = int(time.time() * 1000)
    params = {"mode": "subagents", "keys": list(keys)}
    data = container_db(args, params)
    if data is None:
        return {}, False
    runs = data.get("subagent_runs") if isinstance(data.get("subagent_runs"), list) else []
    tasks = data.get("task_runs") if isinstance(data.get("task_runs"), list) else []
    keyset = set(keys)
    result = {k: [] for k in keys}

    def add(parent, reason):
        if parent in keyset and reason not in result[parent]:
            result[parent].append(reason)

    child_to_parents = {}
    for row in runs:
        parents = {row.get("requester_session_key"), row.get("controller_session_key")} - {None}
        child = row.get("child_session_key")
        for parent in parents:
            if child:
                child_to_parents.setdefault(child, set()).add(parent)
        relevant = parents & keyset
        if not relevant:
            continue
        payload = _subagent_payload(row.get("payload_json"))
        if payload is None:
            for parent in relevant:
                add(parent, "subagent_state_unreadable")
            continue
        execution = payload.get("execution") if isinstance(payload.get("execution"), dict) else {}
        delivery = payload.get("delivery") if isinstance(payload.get("delivery"), dict) else {}
        status = str(execution.get("status") or "").lower()
        ended = numeric(execution.get("endedAt"))
        created = numeric(row.get("created_at")) or numeric(payload.get("createdAt"))
        expects = payload.get("expectsCompletionMessage") is not False and payload.get("suppressCompletionDelivery") is not True
        dstatus = str(delivery.get("status") or "").lower()
        for parent in relevant:
            if status not in SUBAGENT_TERMINAL_EXEC or (not status and ended is None):
                add(parent, f"subagent_running({status or 'unknown'})")
                continue
            recent_marks = [ended, numeric(delivery.get("deliveredAt")), numeric(delivery.get("announcedAt")),
                            numeric((payload.get("completion") or {}).get("capturedAt")) if isinstance(payload.get("completion"), dict) else None]
            recent = [m for m in recent_marks if m is not None and 0 <= now_ms - m < grace_ms]
            if recent:
                age = (now_ms - max(recent)) // 1000
                add(parent, f"subagent_recent({age}s)")
            if expects and dstatus and dstatus not in SUBAGENT_SETTLED_DELIVERY:
                ref = ended or created
                deadline = numeric(delivery.get("deadlineAt"))
                fresh = ref is not None and 0 <= now_ms - ref < pending_max_ms
                if fresh or (deadline is not None and deadline > now_ms and ref is not None and now_ms - ref < 6 * 3600 * 1000):
                    add(parent, f"subagent_delivery_{dstatus}")
    # Nested subagents: a grandchild still running keeps the top parent guarded too.
    for row in runs:
        payload = _subagent_payload(row.get("payload_json")) or {}
        execution = payload.get("execution") if isinstance(payload.get("execution"), dict) else {}
        status = str(execution.get("status") or "").lower()
        if status in SUBAGENT_TERMINAL_EXEC and status:
            continue
        parents = {row.get("requester_session_key"), row.get("controller_session_key")} - {None}
        frontier = list(parents)
        seen = set(frontier)
        while frontier:
            current = frontier.pop()
            for ancestor in child_to_parents.get(current, ()):
                if ancestor not in seen:
                    seen.add(ancestor)
                    frontier.append(ancestor)
                    add(ancestor, "subagent_running(nested)")
    for row in tasks:
        status = str(row.get("status") or "").lower()
        if status in TASK_TERMINAL:
            ended = numeric(row.get("ended_at"))
            if ended is None or not (0 <= now_ms - ended < grace_ms) or str(row.get("runtime") or "") != "subagent":
                continue
            reason = f"task_recent({(now_ms - ended) // 1000}s)"
        else:
            reason = f"task_running({status or 'unknown'})"
        for parent in {row.get("requester_session_key"), row.get("owner_key")} - {None}:
            add(parent, reason)
    for child in node_children or []:
        status = str(child.get("status") or "").lower()
        parents = {child.get("parent_session_key"), child.get("spawned_by")} - {None}
        if status in {"running", "queued", "pending", "starting"}:
            for parent in parents:
                add(parent, f"child_session_{status}")
        else:
            marks = [numeric(child.get("updated_at")), numeric(child.get("last_activity_at"))]
            recent = [m for m in marks if m is not None and 0 <= now_ms - m < grace_ms]
            if recent:
                for parent in parents:
                    add(parent, f"child_session_recent({(now_ms - max(recent)) // 1000}s)")
    for parent, reasons in result.items():
        seen_kinds = set()
        compact = []
        for reason in reasons:
            kind = reason.split("(", 1)[0]
            if kind in seen_kinds and "(" in reason:
                continue
            seen_kinds.add(kind)
            compact.append(reason)
        result[parent] = compact
    return result, True


def probe_busy(args, keys):
    """Map session key -> {pending_inputs, ingress_unsettled, guard:[...]}; None when disabled or unavailable.

    Reads state/openclaw.sqlite with the container Python. If that Python's sqlite3 cannot open
    openclaw-agent.sqlite (old SQLite + '->>' generated columns), pending inputs and child session_nodes are read
    read-only through the container's Node (node:sqlite). Subagent/task state comes from state/openclaw.sqlite.
    """
    if getattr(args, "no_busy_probe", False) or not keys:
        return None
    keys = list(keys)
    data = container_db(args, {"mode": "probe", "keys": keys})
    sessions = data.get("sessions") if data else None
    if not isinstance(sessions, dict):
        return None
    sessions = {k: dict(v) for k, v in sessions.items() if isinstance(v, dict)}
    node_children = None
    notes = []
    if data.get("agent_db") != "python":
        node = node_agent_query(args, keys)
        if node is None:
            notes.append("agent_db_unreadable")
        else:
            notes.append("agent_db_via_node")
            pending = node.get("pending") if isinstance(node.get("pending"), dict) else {}
            for key in keys:
                if key in sessions and key in pending:
                    sessions[key]["pending_inputs"] = pending[key]
            if isinstance(node.get("children"), list):
                node_children = [c for c in node["children"] if isinstance(c, dict)]
    guard, guard_ok = subagent_guard(args, keys, node_children)
    if not guard_ok:
        notes.append("subagent_probe_unavailable")
    for key in keys:
        info = sessions.setdefault(key, {})
        info["guard"] = list(guard.get(key, []))
        if not guard_ok:
            info["guard"].append("subagent_probe_unavailable")
        if "agent_db_unreadable" in notes:
            info["guard"].append("pending_inputs_unknown")
    probe_busy.last_notes = notes
    return sessions


probe_busy.last_notes = []


def busy_reasons(session, probe, args=None, now_ms=None):
    reasons = []
    if active(session) or session.get("hasActiveRun") is True or session.get("activeRunIds"):
        reasons.append("active_run")
    if session.get("hasActiveSubagentRun") is True or str(session.get("subagentRunState") or "").lower() in ACTIVE_SUBAGENT_RUN_STATES:
        reasons.append("active_subagent")
    grace = getattr(args, "recent_activity_grace_seconds", 120) if args is not None else 120
    if grace and grace > 0:
        now_ms = now_ms if now_ms is not None else int(time.time() * 1000)
        stamps = [numeric(session.get(field)) for field in ("updatedAt", "lastActivityAt", "lastInteractionAt")]
        stamps = [v for v in stamps if v is not None]
        if stamps:
            age = (now_ms - max(stamps)) // 1000
            if age < grace:
                reasons.append(f"recent_activity({max(age, 0)}s<{grace}s)")
    info = (probe or {}).get(session.get("key")) or {}
    if numeric(info.get("pending_inputs")):
        reasons.append(f"pending_inputs={numeric(info.get('pending_inputs'))}")
    if numeric(info.get("ingress_unsettled")):
        reasons.append(f"ingress_unsettled={numeric(info.get('ingress_unsettled'))}")
    for reason in info.get("guard") or []:
        reasons.append(str(reason))
    return reasons


def repair_stuck_queue(args):
    """Dead-letter ingress events that can never be delivered because their pending input was cancelled as user-stop."""
    if getattr(args, "no_busy_probe", False):
        return []
    apply = not args.dry_run and not getattr(args, "no_queue_repair", False)
    data = container_db(args, {
        "mode": "repair",
        "apply": apply,
        "prefixes": active_prefixes(args),
        "min_attempts": getattr(args, "stuck_min_attempts", 2),
    })
    if data is None:
        print("queue_repair=unavailable")
        return []
    stuck = data.get("stuck") if isinstance(data.get("stuck"), list) else []
    for item in stuck:
        event = hashlib.sha256(str(item.get("event")).encode()).hexdigest()[:10]
        verb = "queue_repair_ok" if item.get("repaired") else ("queue_repair_failed" if apply else "would_queue_repair")
        print(f"{verb} session={label(str(item.get('key')))} event=#{event} attempts={numeric(item.get('attempts'))}")
    return stuck


def deferral_path(args):
    digest = getattr(args, "scope_digest", None)
    if not digest:
        return None
    return args.state_dir / f"session_rotation_deferrals_{digest}.json"


def load_deferrals(args):
    path = deferral_path(args)
    if path is None or not path.exists():
        return {}
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in data.items() if isinstance(k, str) and numeric(v) is not None} if isinstance(data, dict) else {}


def save_deferrals(args, deferrals):
    path = deferral_path(args)
    if path is None or args.dry_run:
        return
    try:
        descriptor, name = tempfile.mkstemp(dir=args.state_dir, prefix=".deferrals-")
        with os.fdopen(descriptor, "w") as handle:
            json.dump(deferrals, handle)
        os.replace(name, path)
    except OSError:
        pass


DEFAULT_FORCE_THRESHOLD = 180000


def is_force_candidate(session, args):
    force_threshold = getattr(args, "force_threshold", DEFAULT_FORCE_THRESHOLD)
    if force_threshold is None or force_threshold <= 0:
        return False
    tokens = numeric(session.get("totalTokens"))
    return tokens is not None and tokens >= force_threshold


def active_prefixes(args):
    prefixes = getattr(args, "key_prefixes", None)
    if prefixes:
        return list(prefixes)
    single = getattr(args, "key_prefix", None)
    if single:
        return [single]
    return prefixes_for_channels(getattr(args, "agent", "main"), "both")


def candidate(session, args, now_ms):
    key = session.get("key")
    tokens = numeric(session.get("totalTokens"))
    prefixes = active_prefixes(args)
    if not isinstance(key, str) or not any(key.startswith(prefix) for prefix in prefixes) or tokens is None or tokens < args.threshold:
        return False
    if session.get("totalTokensFresh") is not True or session.get("archived") is True or session.get("incognito") is True:
        return False
    if not session.get("sessionId"):
        return False
    if is_force_candidate(session, args):
        return True
    if active(session) or session.get("hasActiveRun") is not False or session.get("activeRunIds") != []:
        return False
    if str(session.get("status", "")).lower() not in {"done", "completed", "succeeded", "failed", "aborted", "cancelled", "idle"}:
        return False
    timestamps = [numeric(session.get(field)) for field in ("updatedAt", "lastActivityAt", "lastInteractionAt")]
    updated = max((value for value in timestamps if value is not None), default=None)
    return updated is not None and (now_ms - updated) // 1000 >= args.active_window_seconds


def verify_reset_receipt(response, key, previous_session, started_ms, mode):
    entry = response.get("entry")
    if response.get("ok") is not True or not isinstance(entry, dict) or not entry.get("sessionId"):
        return False
    if mode in ("new-session-id", "auto") and entry["sessionId"] != previous_session.get("sessionId"):
        return True
    if mode == "new-session-id":
        return False
    # reset-boundary: same sessionId allowed, but lifecycle revision and counters must prove a fresh boundary.
    if response.get("key") != key:
        return False
    revision = entry.get("lifecycleRevision")
    if not isinstance(revision, str) or not revision:
        return False
    prev_revision = previous_session.get("lifecycleRevision")
    if isinstance(prev_revision, str) and prev_revision and revision == prev_revision:
        return False
    if entry.get("totalTokensFresh") is not True:
        return False
    if any(numeric(entry.get(field)) != 0 for field in ("inputTokens", "outputTokens", "totalTokens")):
        return False
    updated_at = numeric(entry.get("updatedAt"))
    started_at = numeric(entry.get("sessionStartedAt"))
    if updated_at is None or started_at is None or updated_at != started_at:
        return False
    return updated_at >= started_ms - 5000


STALL_PATTERN = re.compile(
    r"(chưa xong|đang làm tiếp|em làm tiếp|làm tiếp|đang chốt|đang xử lý|sẽ làm tiếp|sẽ gửi|in progress|working on it|still working)",
    re.IGNORECASE,
)
SECRET_PATTERNS = (
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}"),
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{16,}"),
    re.compile(r"(?i)\b(password|passwd|mật khẩu|token|secret|api[_ -]?key|cookie)\b\s*[:=]\s*\S+"),
    re.compile(r"\b[A-Za-z0-9+/=_-]{40,}\b"),
)


def redact(text):
    for pattern in SECRET_PATTERNS:
        text = pattern.sub("[redacted]", text)
    return text


def message_text(message):
    content = message.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(part.get("text", "") for part in content if isinstance(part, dict) and part.get("type") == "text")
    return ""


def shorten(text, limit):
    text = " ".join(redact(text).split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def handoff_filename(key):
    parts = key.split(":")  # agent:<agent>:<channel>:<kind>:<peer>
    tail = "-".join(parts[2:]) if len(parts) > 2 else key
    return "handoff-" + re.sub(r"[^A-Za-z0-9_-]+", "-", tail).strip("-") + ".md"


def build_handoff(session, messages, now):
    users, bots = [], []
    for message in messages:
        text = message_text(message).strip()
        if message.get("role") == "user" and text:
            meta = message.get("__openclaw") if isinstance(message.get("__openclaw"), dict) else {}
            who = meta.get("senderName") if isinstance(meta.get("senderName"), str) else "user"
            stamp = numeric(message.get("timestamp"))
            when = datetime.fromtimestamp(stamp / 1000, timezone.utc).strftime("%H:%M") if stamp else "--:--"
            users.append(f"- [{when} UTC] {shorten(who, 40)}: {shorten(text, 300)}")
        elif message.get("role") == "assistant" and text and text.strip() != "NO_REPLY":
            bots.append(shorten(text, 700))
    last_visible = next(
        (
            m for m in reversed(messages)
            if m.get("role") in ("user", "assistant")
            and message_text(m).strip()
            and message_text(m).strip() != "NO_REPLY"
        ),
        None,
    )
    unanswered = bool(last_visible and last_visible.get("role") == "user")
    promised = bool(bots and STALL_PATTERN.search(bots[-1]))
    status = []
    if unanswered:
        status.append("The newest user message had no bot reply yet; answer it first.")
    if promised:
        status.append("The last bot reply promised more work; finish it or spawn a worker, do not just acknowledge.")
    if not status:
        status.append("No explicit unfinished promise detected; confirm with the user before assuming anything is pending.")
    lines = [
        f"# Handoff for {':'.join(str(session['key']).split(':')[2:4])} (auto-generated {now.strftime('%Y-%m-%d %H:%M')} UTC)",
        "",
        f"Written mechanically (no AI summary) from the last {len(messages)} transcript messages just before an automatic "
        f"context reset at {numeric(session.get('totalTokens'))} tokens. The full old transcript is archived by OpenClaw.",
        "Treat this as a hint and trust the user's newest message over it.",
        "",
        "## Latest user requests (newest last)",
        *(users[-5:] or ["- (none found)"]),
        "",
        "## What the bot last said it did or would do (newest last)",
        *([f"- {item}" for item in bots[-2:]] or ["- (none found)"]),
        "",
        "## Open work",
        *[f"- {item}" for item in status],
        "",
        "## Next step on a new session",
        "- Read this file once, tell the user briefly what you are continuing, then continue the task. Delete nothing.",
        "",
    ]
    text = "\n".join(lines)
    return text[:4500]


def write_handoff_in_container(args, filename, text):
    """Write the handoff note through docker exec so overlay/in-container data dirs see it immediately."""
    directory = args.handoff_container_dir.rstrip("/") or "/"
    target = f"{directory}/{filename}"
    prev = target[: -len(".md")] + ".prev.md"
    script = (
        f"set -e; umask 077; mkdir -p {shlex.quote(directory)}; "
        f"tmp=$(mktemp {shlex.quote(directory)}/.handoff-XXXXXX); cat > \"$tmp\"; "
        f"if [ -f {shlex.quote(target)} ]; then mv -f {shlex.quote(target)} {shlex.quote(prev)}; fi; "
        f"mv -f \"$tmp\" {shlex.quote(target)}"
    )
    command = ["docker", "exec", "-i", "-e", f"HOME={args.member_home}", args.container, "sh", "-c", script]
    result = subprocess.run(command, input=text, capture_output=True, text=True, timeout=30)
    if result.returncode:
        raise RuntimeError("in-container handoff write failed")


def write_handoff(args, session, dry_run):
    container_dir = getattr(args, "handoff_container_dir", None)
    if args.handoff_dir is None and container_dir is None:
        return
    key = session["key"]
    try:
        response = run_rpc(args, "sessions.get", {"key": key, "agentId": args.agent, "limit": args.handoff_messages})
        messages = [m for m in response.get("messages", []) if isinstance(m, dict)]
        text = build_handoff(session, messages, datetime.now(timezone.utc))
        if dry_run:
            print(f"would_handoff session={label(key)} bytes={len(text.encode())} messages={len(messages)}")
            return
        if container_dir is not None:
            write_handoff_in_container(args, handoff_filename(key), text)
            print(f"handoff_ok session={label(key)} bytes={len(text.encode())} messages={len(messages)} via=docker_exec")
            return
        target = args.handoff_dir / handoff_filename(key)
        args.handoff_dir.mkdir(parents=True, exist_ok=True)
        if target.exists():
            os.replace(target, target.with_suffix(".prev.md"))
        descriptor, name = tempfile.mkstemp(dir=args.handoff_dir, prefix=".handoff-")
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                handle.write(text)
            os.chmod(name, 0o600)
            if os.geteuid() == 0:
                parent_stat = args.handoff_dir.stat()
                os.chown(name, parent_stat.st_uid, parent_stat.st_gid)
            os.replace(name, target)
        finally:
            if os.path.exists(name):
                os.unlink(name)
        print(f"handoff_ok session={label(key)} bytes={len(text.encode())} messages={len(messages)}")
    except (RuntimeError, OSError, subprocess.TimeoutExpired, ValueError):
        # A missing note must not block context relief, but it is logged loudly.
        print(f"handoff_failed session={label(key)}")


def rotate(args):
    repair_stuck_queue(args)
    sessions = list_sessions(args)
    now_ms = int(time.time() * 1000)
    candidates = [session for session in sessions if candidate(session, args, now_ms)]
    candidates.sort(key=lambda s: (0 if is_force_candidate(s, args) else 1, -(numeric(s.get("totalTokens")) or 0)))
    prefixes = ",".join(active_prefixes(args))
    force_cap = getattr(args, "force_threshold", DEFAULT_FORCE_THRESHOLD)
    print(
        f"scan member={args.container} prefix={prefixes} threshold={args.threshold} "
        f"force_threshold={force_cap} sessions={len(sessions)} candidates={len(candidates)} "
        f"dry_run={str(args.dry_run).lower()}"
    )
    probe = probe_busy(args, [s["key"] for s in candidates])
    if candidates and probe is None and not getattr(args, "no_busy_probe", False):
        print("busy_probe=unavailable fallback=gateway_api_signals")
    elif candidates and getattr(probe_busy, "last_notes", None):
        print("busy_probe_notes=" + ",".join(probe_busy.last_notes))
    deferrals = load_deferrals(args)
    candidate_labels = {label(s["key"]) for s in candidates}
    deferrals = {k: v for k, v in deferrals.items() if k in candidate_labels}
    max_deferral = getattr(args, "max_force_deferral_seconds", 1800)
    reset_count = 0
    deferred_count = 0
    seen = set()
    for session in candidates:
        if session["sessionId"] in seen:
            continue
        seen.add(session["sessionId"])
        key = session["key"]
        tag = label(key)
        forced = is_force_candidate(session, args)
        mode = "force" if forced else "idle"
        reasons = busy_reasons(session, probe, args, now_ms)
        if reasons:
            deferred_count += 1
            first = numeric(deferrals.get(tag)) or now_ms
            deferrals[tag] = first
            waited = max(0, (now_ms - first) // 1000)
            print(f"defer session={tag} mode={mode} tokens={numeric(session.get('totalTokens'))} reason=SKIP:{','.join(reasons)} deferred_for={waited}s")
            if forced and waited >= max_deferral:
                print(f"force_deferral_exceeded session={tag} deferred_for={waited}s limit={max_deferral}s action=still_deferred")
            continue
        if args.dry_run:
            print(f"would_reset session={tag} tokens={numeric(session.get('totalTokens'))}{' mode=force' if forced else ''}")
            write_handoff(args, session, True)
            continue
        if reset_count >= args.max_resets_per_run:
            break
        write_handoff(args, session, False)
        current = next((item for item in list_sessions(args) if item.get("key") == key), None)
        if current is None or current.get("sessionId") != session["sessionId"] or not candidate(current, args, int(time.time() * 1000)):
            print(f"skip=recheck session={tag}")
            continue
        late = busy_reasons(current, probe_busy(args, [key]), args)
        if late:
            deferred_count += 1
            deferrals.setdefault(tag, now_ms)
            print(f"defer session={tag} mode={mode} reason=SKIP:{','.join(late)} stage=pre_reset")
            continue
        rpc_started_ms = int(time.time() * 1000)
        response = run_rpc(args, "sessions.reset", {"key": key, "agentId": args.agent, "expectedSessionId": current["sessionId"]})
        if not verify_reset_receipt(response, key, current, rpc_started_ms, args.reset_receipt_mode):
            raise RuntimeError("Gateway reset receipt did not confirm session reset")
        reset_count += 1
        deferrals.pop(tag, None)
        cur_forced = is_force_candidate(current, args)
        print(f"reset_ok session={tag} tokens={numeric(current.get('totalTokens'))}{' mode=force' if cur_forced else ''}")
    save_deferrals(args, deferrals)
    print(f"summary reset={reset_count} deferred={deferred_count} candidates={len(candidates)}")
    return 0


def main():
    args = parse_args()
    detect_openclaw(args)
    if args.dry_run:
        return rotate(args)
    os.umask(0o077)
    scope = f"{args.container}:{args.agent}:{','.join(active_prefixes(args))}"
    digest = hashlib.sha256(scope.encode()).hexdigest()[:20]
    args.scope_digest = digest
    args.state_dir.mkdir(parents=True, exist_ok=True)
    with (args.state_dir / f"session_rotation_{digest}.lock").open("a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("rotation_skipped reason=lock_busy")
            return 0
        return rotate(args)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (RuntimeError, subprocess.TimeoutExpired, OSError):
        print("rotation_failed reason=rpc_or_receipt_error")
        raise SystemExit(1)
