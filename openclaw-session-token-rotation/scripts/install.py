#!/usr/bin/env python3
"""Install or upgrade one OpenClaw Docker member's 70k context rotation (Zalo, Telegram, or both); default is read-only dry-run."""

import argparse
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path, PurePosixPath
import re
import shlex
import sqlite3
import subprocess
import sys
import tempfile


SCRIPTS = Path(__file__).resolve().parent
CRON_FIELD_RE = re.compile(r"^[0-9*,/-]+$")

FULL_RUNTIME_NAME = "rotate_sessions_70k_handoff.py"
DEFAULT_RUNTIME_NAME = "rotate_sessions_70k.py"

RULE_BLOCKS = (
    ("openclaw-context-handoff", "agents-md-handoff-rule.md", ("zalo-context-handoff",)),
    ("openclaw-anti-stall", "agents-md-anti-stall-rule.md", ("zalo-anti-stall",)),
)


def execute(command, **kwargs):
    try:
        return subprocess.run(command, capture_output=True, text=True, timeout=90, **kwargs)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError("required command unavailable or timed out") from exc


def crontab():
    result = execute(["crontab", "-l"])
    if result.returncode == 1 and "no crontab" in result.stderr.lower():
        return ""
    if result.returncode:
        raise RuntimeError("cannot read existing crontab")
    return result.stdout


def valid_cron_schedule(expression):
    if not isinstance(expression, str) or "\n" in expression or "\r" in expression or "%" in expression:
        return False
    fields = expression.split()
    return len(fields) == 5 and all(CRON_FIELD_RE.fullmatch(field) is not None for field in fields)


def channel_is_enabled(channel_cfg):
    if not isinstance(channel_cfg, dict):
        return False
    if channel_cfg.get("enabled") is False:
        return False
    accounts = channel_cfg.get("accounts")
    if isinstance(accounts, dict):
        if accounts:
            return any(isinstance(acc, dict) and acc.get("enabled") is not False for acc in accounts.values())
        return bool(channel_cfg.get("botToken") or channel_cfg.get("token"))
    return True


def detect_channels_from_config(config_path):
    try:
        data = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError("cannot parse member openclaw.json for channel detection") from exc
    if not isinstance(data, dict):
        raise RuntimeError("invalid member openclaw.json structure")
    channels_cfg = data.get("channels")
    if not isinstance(channels_cfg, dict):
        channels_cfg = {}
    detected = []
    if channel_is_enabled(channels_cfg.get("zalouser")):
        detected.append("zalouser")
    if channel_is_enabled(channels_cfg.get("telegram")):
        detected.append("telegram")
    if not detected:
        raise RuntimeError("no enabled zalouser or telegram channel found in openclaw.json; pass --channels explicitly")
    return detected


def resolve_prefixes(args):
    preset = getattr(args, "resolved_prefixes", None)
    if preset:
        return list(preset)
    mode = getattr(args, "channels", "auto") or "auto"
    if mode == "zalo":
        channels = ["zalouser"]
    elif mode == "telegram":
        channels = ["telegram"]
    elif mode == "both":
        channels = ["zalouser", "telegram"]
    elif mode == "auto":
        config_path = args.member_data_dir / ".openclaw/openclaw.json"
        if config_path.is_file():
            channels = detect_channels_from_config(config_path)
        else:
            channels = ["zalouser", "telegram"]
    else:
        raise RuntimeError(f"unsupported channels mode: {mode}")
    prefixes = [f"agent:{args.agent}:{channel}:" for channel in channels]
    args.resolved_prefixes = prefixes
    return prefixes


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--container", required=True)
    parser.add_argument("--member-label", required=True)
    parser.add_argument("--member-home", required=True)
    parser.add_argument("--member-data-dir", type=Path, required=True)
    parser.add_argument("--agent", default="main")
    parser.add_argument(
        "--channels",
        choices=("auto", "both", "zalo", "telegram"),
        default="auto",
        help="Which channels to rotate: 'auto' (default) inspects openclaw.json and enables Zalo, Telegram, or both.",
    )
    parser.add_argument("--threshold", type=int, default=70000)
    parser.add_argument(
        "--force-threshold",
        type=int,
        default=180000,
        help="Emergency immediate reset cap (default 180000, 0 to disable).",
    )
    parser.add_argument("--idle-seconds", type=int, default=180)
    parser.add_argument(
        "--cron-schedule",
        default="* * * * *",
        help="5-field cron schedule (default '* * * * *'; during --upgrade, existing schedule is preserved unless explicitly set).",
    )
    parser.add_argument("--center-dir", type=Path, default=Path("/root/Automation/watchdog/shared_self_healing"))
    parser.add_argument("--backup-root", type=Path, default=Path("/root/_Backups"))
    parser.add_argument(
        "--runtime-name",
        default=DEFAULT_RUNTIME_NAME,
        help="File name of the runner under <center>/scripts. Auto-selects rotate_sessions_70k_handoff.py on 2026.10.6+.",
    )
    parser.add_argument(
        "--reset-receipt-mode",
        choices=("auto", "new-session-id", "reset-boundary"),
        help="Receipt proof passed to the runner. Default is auto-detected ('auto').",
    )
    parser.add_argument(
        "--handoff-dir",
        type=Path,
        help="Member workspace memory directory (host path) for pre-reset handoff notes.",
    )
    parser.add_argument(
        "--workspace-dir",
        type=Path,
        help="Member workspace (host path containing AGENTS.md). Appends/upgrades handoff and anti-stall rules idempotently.",
    )
    parser.add_argument(
        "--upgrade",
        action="store_true",
        help="Allow upgrading an existing member_<label>_sessions entry for the same container (e.g. expanding channels or runner).",
    )
    parser.add_argument(
        "--upgrade-runtime",
        action="store_true",
        help="Allow updating the shared runner script under <center>/scripts when bytes differ.",
    )
    parser.add_argument(
        "--resume-paused",
        action="store_true",
        help="Re-enable this member's cron block when its only line is a '# PAUSED ... | <expected cron line>' comment.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Override the OpenClaw 2026.9.9 minimum-version gate and the expectedSessionId probe.",
    )
    parser.add_argument(
        "--no-auto-features",
        action="store_true",
        help="Do not auto-enable the 2026.10.6+ handoff runner, workspace rules or memory directory.",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    for value in (args.container, args.member_label, args.agent):
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", value):
            parser.error("container, member label and agent must be safe identifiers")
    if args.threshold <= 0 or args.idle_seconds < 180:
        parser.error("threshold must be positive; idle must be >= 180 seconds")
    if args.force_threshold < 0 or (args.force_threshold > 0 and args.force_threshold < args.threshold):
        parser.error("force-threshold must be 0 or >= threshold")
    if not valid_cron_schedule(args.cron_schedule):
        parser.error("cron-schedule must be a valid 5-field cron expression using digits and *,/-")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+\.py", args.runtime_name):
        parser.error("runtime name must be a simple .py file name")
    for path in (
        args.member_data_dir,
        args.center_dir,
        args.backup_root,
        Path(args.member_home),
        *(p for p in (args.handoff_dir, args.workspace_dir) if p),
    ):
        if not path.is_absolute() or "\n" in str(path) or "\r" in str(path):
            parser.error("paths must be absolute and single-line")
    if any(character in str(args.center_dir) for character in " \t%"):
        parser.error("center path must be cron-safe (no whitespace or percent)")
    args.runtime_name_explicit = "--runtime-name" in sys.argv
    args.receipt_mode_explicit = "--reset-receipt-mode" in sys.argv
    args.handoff_dir_explicit = "--handoff-dir" in sys.argv
    args.workspace_dir_explicit = "--workspace-dir" in sys.argv
    args.cron_schedule_explicit = "--cron-schedule" in sys.argv
    return args


def runtime_options(args):
    options = []
    force_cap = getattr(args, "force_threshold", 180000)
    if force_cap is not None and force_cap != 180000:
        options += ["--force-threshold", str(force_cap)]
    if args.reset_receipt_mode:
        options += ["--reset-receipt-mode", args.reset_receipt_mode]
    if args.handoff_dir:
        options += ["--handoff-dir", str(args.handoff_dir)]
    if getattr(args, "force", False):
        options += ["--force"]
    return options


def plan_agents(args):
    """Return the new AGENTS.md text (or None when nothing to do). Idempotent via BEGIN/END markers, upgrading legacy zalo-* blocks."""
    if not args.workspace_dir:
        return None
    path = args.workspace_dir / "AGENTS.md"
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    changed = False
    for name, source, legacy_names in RULE_BLOCKS:
        begin, end = f"<!-- BEGIN {name} -->", f"<!-- END {name} -->"
        if text.count(begin) != text.count(end) or text.count(begin) > 1:
            raise RuntimeError("ambiguous AGENTS.md rule marker")
        for legacy in legacy_names:
            l_begin, l_end = f"<!-- BEGIN {legacy} -->", f"<!-- END {legacy} -->"
            if text.count(l_begin) != text.count(l_end) or text.count(l_begin) > 1:
                raise RuntimeError("ambiguous legacy AGENTS.md rule marker")
        if begin in text:
            continue
        body = (SCRIPTS.parent / "references" / source).read_text(encoding="utf-8").strip()
        canonical_block = f"{begin}\n{body}\n{end}"
        replaced_legacy = False
        for legacy in legacy_names:
            l_begin, l_end = f"<!-- BEGIN {legacy} -->", f"<!-- END {legacy} -->"
            if l_begin in text:
                start = text.index(l_begin)
                finish = text.index(l_end) + len(l_end)
                if finish <= start:
                    raise RuntimeError("invalid legacy AGENTS.md rule marker order")
                text = text[:start] + canonical_block + text[finish:]
                replaced_legacy = True
                changed = True
                break
        if not replaced_legacy:
            text = text.rstrip("\n") + f"\n\n{canonical_block}\n"
            changed = True
    return text if changed else None


def load_rotation():
    import importlib.util
    path = SCRIPTS / "rotate_sessions.py"
    spec = importlib.util.spec_from_file_location("_openclaw_rotation_skill", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def apply_detected_features(args, features):
    """Enable the 2026.10.6+ handoff path when detection says it is supported."""
    if getattr(args, "no_auto_features", False) or not features.get("full_path"):
        if not getattr(args, "runtime_name_explicit", True) and not args.runtime_name:
            args.runtime_name = DEFAULT_RUNTIME_NAME
        return "compat"
    if not getattr(args, "runtime_name_explicit", False):
        args.runtime_name = FULL_RUNTIME_NAME
    if not getattr(args, "receipt_mode_explicit", False) and not args.reset_receipt_mode:
        args.reset_receipt_mode = features.get("receipt_mode") or "auto"
    if not getattr(args, "handoff_dir_explicit", False) and args.handoff_dir is None:
        args.handoff_dir = args.member_data_dir / ".openclaw/workspace/memory"
    if not getattr(args, "workspace_dir_explicit", False) and args.workspace_dir is None:
        args.workspace_dir = args.member_data_dir / ".openclaw/workspace"
    return "full"


def verify_target(args):
    config = args.member_data_dir / ".openclaw/openclaw.json"
    database = args.member_data_dir / ".openclaw/state/openclaw.sqlite"
    if not config.is_file() or not database.is_file():
        raise RuntimeError("member-data-dir must directly contain .openclaw/openclaw.json and .openclaw/state/openclaw.sqlite")
    result = execute(["docker", "inspect", "--format", '{"running":{{.State.Running}},"mounts":{{json .Mounts}}}', args.container])
    if result.returncode:
        raise RuntimeError("container inspection failed")
    metadata = json.loads(result.stdout)
    if not metadata.get("running"):
        raise RuntimeError("container is not running")
    internal = PurePosixPath(args.member_home) / ".openclaw/openclaw.json"
    mounts = [mount for mount in metadata["mounts"] if internal.is_relative_to(PurePosixPath(mount["Destination"]))]
    if not mounts:
        raise RuntimeError("active member HOME has no verifiable host mount")
    mount = max(mounts, key=lambda item: len(item["Destination"]))
    expected = Path(mount["Source"]) / str(internal.relative_to(PurePosixPath(mount["Destination"])))
    if expected.resolve() != config.resolve():
        raise RuntimeError("host member data does not match container HOME mount")
    prefixes = resolve_prefixes(args)
    rotation = load_rotation()
    _version, features = rotation.detect_openclaw(args)
    path_kind = apply_detected_features(args, features)
    print(
        f"install_path={path_kind} channels={','.join(p.split(':')[2] for p in prefixes)} "
        f"runtime={args.runtime_name} receipt_mode={args.reset_receipt_mode or 'runner-default'} "
        f"handoff_dir={'set' if args.handoff_dir else 'off'} "
        f"workspace_dir={'set' if args.workspace_dir else 'off'} "
        f"auto_features={'off' if getattr(args, 'no_auto_features', False) else 'on'}"
    )
    prefix_args = []
    for prefix in prefixes:
        prefix_args += ["--key-prefix", prefix]
    command = [
        sys.executable, str(SCRIPTS / "rotate_sessions.py"),
        "--container", args.container,
        "--member-home", args.member_home,
        "--agent", args.agent,
        *prefix_args,
        "--threshold", str(args.threshold),
        "--active-window-seconds", str(args.idle_seconds),
        "--dry-run",
        *runtime_options(args),
    ]
    result = execute(command)
    if result.returncode:
        raise RuntimeError("Gateway read-only rotation preflight failed")
    print(result.stdout.strip())


def read_registry(path):
    data = json.loads(path.read_text()) if path.exists() else {}
    if not isinstance(data, dict):
        raise RuntimeError("invalid watchdog registry")
    return data


def option(command, name):
    tokens = shlex.split(command)
    if name not in tokens:
        return None
    index = tokens.index(name) + 1
    if index >= len(tokens):
        raise RuntimeError("invalid existing registry command")
    return tokens[index]


def option_values(command, name):
    tokens = shlex.split(command)
    values = []
    idx = 0
    while idx < len(tokens):
        if tokens[idx] == name:
            if idx + 1 >= len(tokens):
                raise RuntimeError("invalid existing registry command")
            values.append(tokens[idx + 1])
            idx += 2
        else:
            idx += 1
    return values


def make_plan(args, registry, cron):
    key = f"member_{args.member_label}_sessions"
    prefixes = resolve_prefixes(args)
    upgrade = bool(getattr(args, "upgrade", False))
    for existing_key, entry in registry.items():
        if not isinstance(entry, dict):
            raise RuntimeError("invalid existing registry entry")
        command = entry.get("run_command", "")
        existing_container = option(command, "--container")
        existing_prefixes = option_values(command, "--key-prefix")
        if existing_key == key:
            if existing_container != args.container:
                raise RuntimeError("project key already belongs to another scope")
            if not upgrade and existing_prefixes != prefixes:
                raise RuntimeError("project key already belongs to another scope (pass --upgrade to update channels)")
        elif existing_container == args.container and (set(existing_prefixes) & set(prefixes)):
            raise RuntimeError("another rotation job already covers this member; review before installing")
    runtime = args.center_dir / "scripts" / args.runtime_name
    source_bytes = (SCRIPTS / "rotate_sessions.py").read_bytes()
    if runtime.exists() and runtime.read_bytes() != source_bytes and not getattr(args, "upgrade_runtime", False):
        raise RuntimeError("installed shared runtime differs; review upgrade rather than overwriting other members")
    prefix_flags = []
    for prefix in prefixes:
        prefix_flags += ["--key-prefix", prefix]
    command = shlex.join([
        sys.executable, str(runtime),
        "--container", args.container,
        "--member-home", args.member_home,
        "--agent", args.agent,
        *prefix_flags,
        "--threshold", str(args.threshold),
        "--active-window-seconds", str(args.idle_seconds),
        "--state-dir", str(args.center_dir / "state"),
        "--max-resets-per-run", "1",
        *runtime_options(args),
    ])
    updated = dict(registry)
    updated[key] = {
        "project_root": str(args.center_dir),
        "run_command": command,
        "log_file": str(args.center_dir / f"logs/{key}.log"),
        "lock_file": str(args.center_dir / f"state/{key}.lock"),
        "type": "openclaw_session",
        "ai_on_failure": False,
    }
    marker = f"member_{args.member_label}_sessions_70k"
    begin, end = f"# BEGIN {marker}", f"# END {marker}"
    lines = cron.splitlines()
    if lines.count(begin) != lines.count(end) or lines.count(begin) > 1:
        raise RuntimeError("ambiguous cron marker")
    schedule = getattr(args, "cron_schedule", None) or "* * * * *"
    if not valid_cron_schedule(schedule):
        raise RuntimeError("invalid cron schedule")
    cmd_suffix = f"{shlex.quote(str(args.center_dir / 'run_project.sh'))} {key}"
    if begin in lines:
        start, finish = lines.index(begin), lines.index(end)
        if finish <= start:
            raise RuntimeError("invalid cron marker order")
        outside = lines[:start] + lines[finish + 1:]
        middle = lines[start + 1:finish]
        if (
            upgrade
            and not getattr(args, "cron_schedule_explicit", False)
            and len(middle) == 1
            and not middle[0].lstrip().startswith("#")
            and middle[0].strip().endswith(" " + cmd_suffix)
        ):
            candidate_sched = middle[0].strip()[: -len(cmd_suffix)].strip()
            if valid_cron_schedule(candidate_sched):
                schedule = candidate_sched
        expected = f"{schedule} {cmd_suffix}"
        paused = (
            args.resume_paused
            and len(middle) == 1
            and re.fullmatch(r"#\s*PAUSED[^|]*\|\s*" + re.escape(expected), middle[0].strip()) is not None
        )
        upgradable_line = (
            upgrade
            and len(middle) == 1
            and not middle[0].lstrip().startswith("#")
            and middle[0].strip().endswith(" " + cmd_suffix)
            and valid_cron_schedule(middle[0].strip()[: -len(cmd_suffix)].strip())
        )
        if middle != [expected] and not paused and not upgradable_line:
            raise RuntimeError("existing cron block differs; review it before replacement (use --resume-paused for a PAUSED block)")
        if paused or upgradable_line:
            lines[start + 1:finish] = [expected]
            outside = lines[:start] + lines[finish + 1:]
    else:
        outside = lines
    if any(not line.lstrip().startswith("#") and re.search(r"(?<!\S)" + re.escape(key) + r"(?!\S)", line) for line in outside):
        raise RuntimeError("rotation is scheduled outside its marker; resolve duplicate first")
    block = [begin, f"{schedule} {cmd_suffix}", end]
    if begin not in lines:
        lines.extend(block)
    args.effective_cron_schedule = schedule
    return key, updated, "\n".join(lines) + "\n"


def atomic_write(path, content, mode=0o600):
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(dir=path.parent, prefix=".rotation-")
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(name, mode)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def apply_plan(args, path, key, registry, cron, previous_cron, previous_registry=None):
    if previous_registry is not None and read_registry(path) != previous_registry:
        raise RuntimeError("registry changed before apply; inspect before retry")
    registry_before = path.read_bytes() if path.exists() else None
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    backup = args.backup_root / f"{key}-70k" / stamp
    backup.mkdir(parents=True, mode=0o700)
    print(f"backup={backup}", flush=True)
    atomic_write(backup / "crontab.before", previous_cron.encode())
    if path.exists():
        atomic_write(backup / "project_config.json.before", path.read_bytes())
    else:
        atomic_write(backup / "registry-was-absent", b"\n")
    atomic_write(backup / "openclaw.json", (args.member_data_dir / ".openclaw/openclaw.json").read_bytes())
    source = args.member_data_dir / ".openclaw/state/openclaw.sqlite"
    with sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True) as database:
        with sqlite3.connect(backup / "openclaw.sqlite") as destination:
            database.backup(destination)
    (backup / "openclaw.sqlite").chmod(0o600)
    agents_text = plan_agents(args)
    if args.workspace_dir and (args.workspace_dir / "AGENTS.md").exists():
        atomic_write(backup / "AGENTS.md.before", (args.workspace_dir / "AGENTS.md").read_bytes())
    launcher = args.center_dir / "run_project.sh"
    if not launcher.exists():
        atomic_write(launcher, (SCRIPTS / "run_project.sh").read_bytes(), 0o750)
    elif not launcher.is_file() or not os.access(launcher, os.X_OK):
        raise RuntimeError("existing shared launcher is not executable")
    atomic_write(args.center_dir / "scripts" / args.runtime_name, (SCRIPTS / "rotate_sessions.py").read_bytes(), 0o750)
    if args.handoff_dir:
        created_handoff = not args.handoff_dir.exists()
        args.handoff_dir.mkdir(parents=True, exist_ok=True)
        if created_handoff and os.geteuid() == 0 and args.handoff_dir.parent.exists():
            p_stat = args.handoff_dir.parent.stat()
            os.chown(args.handoff_dir, p_stat.st_uid, p_stat.st_gid)
    if agents_text is not None:
        agents_path = args.workspace_dir / "AGENTS.md"
        owner_ref = agents_path.stat() if agents_path.exists() else args.workspace_dir.stat()
        mode = (agents_path.stat().st_mode & 0o777) if agents_path.exists() else 0o600
        atomic_write(agents_path, agents_text.encode("utf-8"), mode)
        if os.geteuid() == 0:
            os.chown(agents_path, owner_ref.st_uid, owner_ref.st_gid)
        print("agents_rules=updated", flush=True)
    if (path.read_bytes() if path.exists() else None) != registry_before:
        raise RuntimeError("registry changed concurrently; inspect before retry")
    if crontab() != previous_cron:
        raise RuntimeError("crontab changed concurrently; inspect backup and registry before retry")
    atomic_write(path, (json.dumps(registry, ensure_ascii=False, indent=2) + "\n").encode())
    if cron != previous_cron and execute(["crontab", "-"], input=cron).returncode:
        raise RuntimeError("cron installation failed; inspect backup and registry before retry")
    if crontab() != cron:
        raise RuntimeError("cron readback differs; inspect before retry")
    prefixes = resolve_prefixes(args)
    channels_str = ",".join(p.split(":")[2] for p in prefixes)
    sched = getattr(args, "effective_cron_schedule", getattr(args, "cron_schedule", "* * * * *"))
    print(f"installed={key} channels={channels_str} schedule={sched!r} threshold={args.threshold} reset_limit=1")


def main():
    args = arguments()
    verify_target(args)
    path = args.center_dir / "project_config.json"
    if not args.apply:
        key, _unused_registry, _unused_cron = make_plan(args, read_registry(path), crontab())
        agents_text = plan_agents(args)
        prefixes = resolve_prefixes(args)
        channels_str = ",".join(p.split(":")[2] for p in prefixes)
        sched = getattr(args, "effective_cron_schedule", getattr(args, "cron_schedule", "* * * * *"))
        print(
            f"mode=dry-run project={key} channels={channels_str} schedule={sched!r} "
            f"threshold={args.threshold} runtime={args.runtime_name} "
            f"receipt_mode={args.reset_receipt_mode or 'runner-default'} "
            f"handoff_dir={'set' if args.handoff_dir else 'off'} "
            f"agents_rules={'would_update' if agents_text is not None else ('up_to_date' if args.workspace_dir else 'off')} "
            f"writes=none"
        )
        return 0
    if os.geteuid() != 0:
        raise RuntimeError("apply requires root for host cron, private backups and Docker")
    os.umask(0o077)
    args.center_dir.mkdir(parents=True, exist_ok=True)
    with (args.center_dir / ".session-rotation-install.lock").open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        registry = read_registry(path)
        cron = crontab()
        key, updated, scheduled = make_plan(args, registry, cron)
        apply_plan(args, path, key, updated, scheduled, cron, registry)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except RuntimeError as exc:
        print(f"installation_failed: {exc}; review any printed backup path before retry", file=sys.stderr)
        raise SystemExit(1)
    except (ValueError, OSError, sqlite3.Error):
        print("installation_failed: malformed metadata, file access or backup failure; inspect any printed backup before retry", file=sys.stderr)
        raise SystemExit(1)
