#!/usr/bin/env python3
"""Append/verify/roll back the `zalo-dm-group-member` guidance block in a Docker member's workspace AGENTS.md.

The block teaches the Zalo Personal bot to DM a group member who is not a friend by resolving the member's
Zalo userId from the group member list and sending with an explicit threadId.

All reads/writes of AGENTS.md go through `docker exec` inside the container (never the host bind-mount or
/proc/<pid>/root overlay path), so the container sees the new file immediately. No restart is needed or done.
Default mode is --dry-run.
"""

import argparse
import base64
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import shlex
import subprocess
import sys

SKILL_DIR = Path(__file__).resolve().parent.parent
ASSET = SKILL_DIR / "assets" / "agents-md-dm-group-member.md"
BEGIN = "<!-- zalo-dm-group-member:start -->"
END = "<!-- zalo-dm-group-member:end -->"
BACKUP_PREFIX = "zalo-dm-nonfriend-"
SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")


class InstallError(RuntimeError):
    pass


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def utc_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


class DockerTarget:
    """Runs commands inside one container through docker exec."""

    def __init__(self, container, runner=None):
        if not SAFE_ID.fullmatch(container or ""):
            raise InstallError("container must be a safe identifier")
        self.container = container
        self.runner = runner or subprocess.run

    def run(self, argv, input_bytes=None, timeout=120):
        command = ["docker", "exec"]
        if input_bytes is not None:
            command.append("-i")
        command += [self.container, *argv]
        try:
            return self.runner(command, input=input_bytes, capture_output=True, timeout=timeout)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise InstallError(f"docker exec failed or timed out: {argv[0]}") from exc

    def exists(self, path):
        return self.run(["test", "-e", path]).returncode == 0

    def read(self, path) -> bytes:
        result = self.run(["cat", path])
        if result.returncode:
            raise InstallError(f"cannot read {path} in {self.container}")
        return result.stdout

    def stat_mode(self, path):
        result = self.run(["stat", "-c", "%a %u %g", path])
        if result.returncode:
            return None
        parts = result.stdout.decode().split()
        return parts if len(parts) == 3 else None

    def write(self, path, data: bytes, mode=None):
        # atomic replace inside the container; keeps the existing mode/owner when the file exists
        script = (
            "import base64,os,sys,tempfile\n"
            "path=sys.argv[1]\n"
            "data=base64.b64decode(sys.stdin.buffer.read())\n"
            "st=os.stat(path) if os.path.exists(path) else None\n"
            "d=os.path.dirname(path)\n"
            "fd,tmp=tempfile.mkstemp(prefix='.agents-md-',dir=d)\n"
            "with os.fdopen(fd,'wb') as f:\n"
            "    f.write(data); f.flush(); os.fsync(f.fileno())\n"
            "if st is not None:\n"
            "    os.chmod(tmp, st.st_mode & 0o777)\n"
            "    try: os.chown(tmp, st.st_uid, st.st_gid)\n"
            "    except PermissionError: pass\n"
            "os.replace(tmp,path)\n"
        )
        result = self.run(["python3", "-c", script, path], input_bytes=base64.b64encode(data))
        if result.returncode:
            raise InstallError(f"cannot write {path} in {self.container}")

    def mkdir(self, path, mode="700"):
        result = self.run(["mkdir", "-p", "-m", mode, path])
        if result.returncode:
            raise InstallError(f"cannot create {path} in {self.container}")

    def copy(self, src, dst):
        result = self.run(["cp", "-p", src, dst])
        if result.returncode:
            raise InstallError(f"cannot copy {src} to {dst} in {self.container}")


def canonical_block() -> str:
    text = ASSET.read_text(encoding="utf-8").strip("\n")
    if not text.startswith(BEGIN) or not text.endswith(END):
        raise InstallError("canonical asset is missing its begin/end markers")
    if text.count(BEGIN) != 1 or text.count(END) != 1:
        raise InstallError("canonical asset has duplicate markers")
    return text


def locate_block(text: str):
    """Return (start, end) offsets of the existing block, or None. Raises on ambiguous markers."""
    begins = [m.start() for m in re.finditer(re.escape(BEGIN), text)]
    ends = [m.start() for m in re.finditer(re.escape(END), text)]
    if not begins and not ends:
        return None
    if len(begins) != 1 or len(ends) != 1 or ends[0] < begins[0]:
        raise InstallError("ambiguous zalo-dm-group-member markers in AGENTS.md")
    return begins[0], ends[0] + len(END)


def plan(text: str, block: str):
    """Return (new_text, action) where action is installed|updated|unchanged."""
    span = locate_block(text)
    if span is None:
        base = text.rstrip("\n")
        new_text = (base + "\n\n" if base else "") + block + "\n"
        return new_text, "installed"
    current = text[span[0]:span[1]]
    if current == block:
        return text, "unchanged"
    return text[:span[0]] + block + text[span[1]:], "updated"


def inspect_container(container, runner=None):
    runner = runner or subprocess.run
    result = runner(["docker", "inspect", "--format", '{"running":{{.State.Running}},"mounts":{{json .Mounts}}}', container],
                    capture_output=True, text=True, timeout=30)
    if result.returncode:
        raise InstallError("container inspection failed (is the container name correct?)")
    meta = json.loads(result.stdout)
    if not meta.get("running"):
        raise InstallError("container is not running")
    return meta.get("mounts") or []


def data_location(mounts, member_home):
    home = PurePosixPath(member_home)
    for mount in mounts:
        dest = PurePosixPath(mount.get("Destination", "/"))
        if home == dest or dest in home.parents:
            return "bind-mount", mount.get("Source")
    return "in-container", None


def check_directory_command(target):
    """Return (ok, detail). Read-only: runs the help of `openclaw directory groups members`."""
    result = target.run(["timeout", "90", "openclaw", "directory", "groups", "members", "--help"], timeout=120)
    out = (result.stdout or b"").decode(errors="replace") + (result.stderr or b"").decode(errors="replace")
    version = target.run(["timeout", "60", "openclaw", "--version"], timeout=90)
    ver = (version.stdout or b"").decode(errors="replace").strip().splitlines()
    ver = ver[0] if ver else "unknown"
    if result.returncode == 0 and "--group-id" in out:
        return True, ver
    return False, ver


def resolve_agents_path(args):
    if args.workspace:
        workspace = args.workspace
    else:
        workspace = str(PurePosixPath(args.member_home) / ".openclaw/workspace")
    if not workspace.startswith("/"):
        raise InstallError("workspace path must be absolute (inside the container)")
    return str(PurePosixPath(workspace) / "AGENTS.md")


def list_backups(target, backup_root):
    script = (
        "import glob,os,sys\n"
        "root=sys.argv[1]; prefix=sys.argv[2]\n"
        "for p in sorted(glob.glob(os.path.join(root, prefix + '*'))):\n"
        "    if os.path.isfile(os.path.join(p, 'manifest.json')) and 'rollback-' not in os.path.basename(p):\n"
        "        print(os.path.basename(p))\n"
    )
    result = target.run(["python3", "-c", script, backup_root, BACKUP_PREFIX])
    root = backup_root.rstrip("/")
    return [f"{root}/{line.strip()}" for line in result.stdout.decode().splitlines() if line.strip()]


def do_rollback(target, args, agents_path):
    backups = list_backups(target, args.backup_root)
    backup = args.backup or (backups[-1] if backups else None)
    if not backup:
        raise InstallError("no zalo-dm-nonfriend backup found")
    manifest_raw = target.read(f"{backup}/manifest.json")
    manifest = json.loads(manifest_raw)
    if manifest.get("agents_path") != agents_path:
        raise InstallError("backup manifest points to a different AGENTS.md path")
    before = target.read(f"{backup}/AGENTS.md.before")
    if sha256(before) != manifest.get("sha256_before"):
        raise InstallError("backup AGENTS.md.before does not match manifest hash")
    current = target.read(agents_path)
    if current == before:
        print(f"rollback=noop reason=already-restored backup={backup}")
        return 0
    if sha256(current) != manifest.get("sha256_after") and not args.force:
        raise InstallError("AGENTS.md changed after this install; review it, then pass --force to restore anyway")
    if not args.rollback_apply:
        print(f"rollback=dry-run backup={backup} agents={agents_path} (pass --rollback-apply to restore)")
        return 0
    safety = f"{args.backup_root}/{BACKUP_PREFIX}rollback-{utc_stamp()}"
    target.mkdir(safety)
    target.copy(agents_path, f"{safety}/AGENTS.md.before-rollback")
    target.write(agents_path, before)
    if target.read(agents_path) != before:
        raise InstallError("rollback verification failed")
    print(f"rollback=done backup={backup} safety_copy={safety} restart_required=false")
    return 0


def main(argv=None, runner=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--container", required=True, help="Docker container, e.g. user-<member>")
    parser.add_argument("--member", "--member-label", dest="member", help="member label (defaults to container without 'user-')")
    parser.add_argument("--member-home", default="/root", help="OpenClaw HOME inside the container (default /root)")
    parser.add_argument("--workspace", help="workspace directory inside the container (default <member-home>/.openclaw/workspace)")
    parser.add_argument("--backup-root", default="/root/_Backups", help="backup root inside the container")
    parser.add_argument("--backup", help="backup directory (inside the container) to roll back to; default latest")
    parser.add_argument("--skip-directory-check", action="store_true", help="skip the `openclaw directory groups members` probe")
    parser.add_argument("--force", action="store_true", help="rollback: restore even if AGENTS.md changed after install")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="show the planned change (default)")
    mode.add_argument("--check", action="store_true", help="report whether the canonical block is installed; never writes")
    mode.add_argument("--apply", action="store_true", help="apply the change")
    parser.add_argument("--rollback", action="store_true", help="restore AGENTS.md from a backup (dry-run unless --rollback-apply)")
    parser.add_argument("--rollback-apply", action="store_true", help="with --rollback: actually restore")
    args = parser.parse_args(argv)
    if args.rollback and (args.apply or args.check):
        parser.error("--rollback cannot be combined with --apply/--check; use --rollback-apply")
    if args.rollback_apply and not args.rollback:
        parser.error("--rollback-apply requires --rollback")
    try:
        target = DockerTarget(args.container, runner=runner)
        member = args.member or re.sub(r"^user-", "", args.container)
        agents_path = resolve_agents_path(args)
        mounts = inspect_container(args.container, runner=runner)
        location, source = data_location(mounts, args.member_home)
        print(f"container={args.container} member={member} data_location={location}"
              + (f" host_source={source}" if source and location == "bind-mount" else "") + " io=docker-exec")

        if args.rollback:
            return do_rollback(target, args, agents_path)

        if not target.exists(agents_path):
            raise InstallError(f"{agents_path} not found in {args.container}")
        block = canonical_block()
        original = target.read(agents_path)
        text = original.decode("utf-8")
        new_text, action = plan(text, block)

        directory_ok = None
        if not args.skip_directory_check:
            directory_ok, version = check_directory_command(target)
            print(f"openclaw_version={version} directory_groups_members={'available' if directory_ok else 'MISSING'}")
            if not directory_ok:
                print("WARNING: `openclaw directory groups members` is not available on this OpenClaw; the bot cannot "
                      "resolve group member userIds with it. Install the guidance anyway only if another lookup exists.")

        if args.check:
            status = {"unchanged": "installed", "installed": "not-installed", "updated": "outdated"}[action]
            print(f"check={status} agents={agents_path} sha256={sha256(original)}")
            return 0 if status == "installed" else 1

        if action == "unchanged":
            print(f"plan=unchanged agents={agents_path} (canonical block already present)")
            return 0
        if not args.apply:
            print(f"plan={action} agents={agents_path} (dry-run; pass --apply to write)")
            return 0
        if directory_ok is False and not args.force:
            raise InstallError("directory command missing; pass --force to install the guidance anyway")

        backup = f"{args.backup_root}/{BACKUP_PREFIX}{utc_stamp()}"
        target.mkdir(backup)
        target.copy(agents_path, f"{backup}/AGENTS.md.before")
        new_bytes = new_text.encode("utf-8")
        manifest = {
            "skill": "openclaw-zalouser-dm-group-member",
            "container": args.container,
            "member": member,
            "agents_path": agents_path,
            "action": action,
            "sha256_before": sha256(original),
            "sha256_after": sha256(new_bytes),
            "created_at_utc": datetime.now(timezone.utc).isoformat(),
        }
        target.write(f"{backup}/manifest.json", json.dumps(manifest, indent=2).encode())
        if target.read(agents_path) != original:
            raise InstallError("AGENTS.md changed during install; aborting")
        target.write(agents_path, new_bytes)
        verify = target.read(agents_path).decode("utf-8")
        span = locate_block(verify)
        if verify != new_text or span is None or verify[span[0]:span[1]] != block:
            raise InstallError(f"post-write verification failed; restore from {backup}")
        print(f"apply={action} agents={agents_path} backup={backup} restart_required=false")
        return 0
    except InstallError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
