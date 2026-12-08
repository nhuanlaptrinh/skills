#!/usr/bin/env python3
"""Offline tests for install.py (fake docker via injected runner; no network, no real Docker)."""

import base64
import importlib.util
import io
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("dm_install", HERE / "install.py")
inst = importlib.util.module_from_spec(spec)
spec.loader.exec_module(inst)

BLOCK = inst.canonical_block()
BASE_AGENTS = "# AGENTS.md\n\n## Rules\n\n- hello\n\n<!-- END openclaw-anti-stall -->\n"


class FakeDocker:
    """Simulates `docker inspect` and `docker exec` against a host temp dir acting as the container root."""

    def __init__(self, root, bind_mounted=True, directory_available=True):
        self.root = Path(root)
        self.bind_mounted = bind_mounted
        self.directory_available = directory_available
        self.calls = []

    def host(self, container_path):
        return self.root / container_path.lstrip("/")

    def __call__(self, command, input=None, capture_output=True, timeout=None, text=False):
        self.calls.append(command)
        if command[:2] == ["docker", "inspect"]:
            mounts = [{"Source": "/host/data/member/root", "Destination": "/root"}] if self.bind_mounted else [
                {"Source": "/var/lib/docker/volumes/x", "Destination": "/data"}]
            out = json.dumps({"running": True, "mounts": mounts})
            return subprocess.CompletedProcess(command, 0, out if text else out.encode(), "" if text else b"")
        assert command[0] == "docker" and command[1] == "exec", command
        rest = command[2:]
        if rest[0] == "-i":
            rest = rest[1:]
        rest = rest[1:]  # container name
        if rest[0] == "timeout":
            rest = rest[2:]
        if rest[:2] == ["openclaw", "--version"]:
            return subprocess.CompletedProcess(command, 0, b"OpenClaw 2026.12.1 (x)\n", b"")
        if rest[:3] == ["openclaw", "directory", "groups"]:
            if self.directory_available:
                return subprocess.CompletedProcess(command, 0, b"Usage: openclaw directory groups members\n  --group-id <id>\n", b"")
            return subprocess.CompletedProcess(command, 1, b"", b"unknown command")
        if rest[0] == "sh" and rest[1] == "-c":
            # emulate the backup listing glob inside the fake root
            script = rest[2].replace("/root/_Backups", str(self.host("/root/_Backups")))
            return subprocess.run(["sh", "-c", script], capture_output=True)
        if rest[0] == "python3" and rest[1] == "-c" and "glob" in rest[2]:
            script = rest[2].replace('"/root/_Backups"', repr(str(self.host("/root/_Backups"))))
            args = [str(self.host(a)) if a.startswith("/") else a for a in rest[3:]]
            return subprocess.run(["python3", "-c", script, *args], capture_output=True)
        if rest[0] == "python3" and rest[1] == "-c":
            path = self.host(rest[3])
            data = base64.b64decode(input)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            return subprocess.CompletedProcess(command, 0, b"", b"")
        args = [str(self.host(a)) if a.startswith("/") else a for a in rest[1:]]
        proc = subprocess.run([rest[0], *args], capture_output=True)
        return proc


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.agents = self.root / "root/.openclaw/workspace/AGENTS.md"
        self.agents.parent.mkdir(parents=True)
        self.agents.write_text(BASE_AGENTS, encoding="utf-8")
        os.chmod(self.agents, 0o600)
        self.fake = FakeDocker(self.root)

    def run_cli(self, *extra):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = inst.main(["--container", "user-member", *extra], runner=self.fake)
        return rc, out.getvalue(), err.getvalue()

    def backups(self):
        d = self.root / "root/_Backups"
        return sorted(p for p in d.glob(inst.BACKUP_PREFIX + "*")) if d.exists() else []

    def test_plan_append_replace_unchanged(self):
        new, action = inst.plan(BASE_AGENTS, BLOCK)
        self.assertEqual(action, "installed")
        self.assertIn("<!-- END openclaw-anti-stall -->\n\n" + inst.BEGIN, new)
        same, action = inst.plan(new, BLOCK)
        self.assertEqual(action, "unchanged")
        stale = new.replace("1. **Không chỉ tra", "1. **OLD Không chỉ tra")
        fixed, action = inst.plan(stale, BLOCK)
        self.assertEqual(action, "updated")
        self.assertEqual(fixed, new)

    def test_ambiguous_markers_rejected(self):
        with self.assertRaises(inst.InstallError):
            inst.locate_block(BASE_AGENTS + inst.BEGIN + "\n")
        with self.assertRaises(inst.InstallError):
            inst.locate_block(BASE_AGENTS + inst.END + "\n" + inst.BEGIN + "\n")

    def test_dry_run_is_default_and_writes_nothing(self):
        rc, out, _ = self.run_cli()
        self.assertEqual(rc, 0)
        self.assertIn("plan=installed", out)
        self.assertIn("dry-run", out)
        self.assertEqual(self.agents.read_text(encoding="utf-8"), BASE_AGENTS)
        self.assertEqual(self.backups(), [])

    def test_apply_appends_with_backup_and_is_idempotent(self):
        rc, out, _ = self.run_cli("--apply")
        self.assertEqual(rc, 0, out)
        self.assertIn("apply=installed", out)
        self.assertIn("restart_required=false", out)
        text = self.agents.read_text(encoding="utf-8")
        self.assertEqual(text.count(inst.BEGIN), 1)
        self.assertTrue(text.startswith(BASE_AGENTS.rstrip("\n")))
        self.assertEqual(oct(self.agents.stat().st_mode & 0o777), "0o600")
        backups = self.backups()
        self.assertEqual(len(backups), 1)
        self.assertEqual((backups[0] / "AGENTS.md.before").read_text(encoding="utf-8"), BASE_AGENTS)
        manifest = json.loads((backups[0] / "manifest.json").read_text())
        self.assertEqual(manifest["agents_path"], "/root/.openclaw/workspace/AGENTS.md")
        self.assertEqual(manifest["sha256_after"], inst.sha256(text.encode()))
        rc, out, _ = self.run_cli("--apply")
        self.assertEqual(rc, 0)
        self.assertIn("plan=unchanged", out)
        self.assertEqual(len(self.backups()), 1)
        self.assertEqual(self.agents.read_text(encoding="utf-8"), text)

    def test_check_reports_states(self):
        rc, out, _ = self.run_cli("--check")
        self.assertEqual(rc, 1)
        self.assertIn("check=not-installed", out)
        self.run_cli("--apply")
        rc, out, _ = self.run_cli("--check")
        self.assertEqual(rc, 0)
        self.assertIn("check=installed", out)
        text = self.agents.read_text(encoding="utf-8")
        self.agents.write_text(text.replace(inst.BEGIN + "\n", inst.BEGIN + "\nstale\n"), encoding="utf-8")
        rc, out, _ = self.run_cli("--check")
        self.assertEqual(rc, 1)
        self.assertIn("check=outdated", out)

    def test_apply_replaces_outdated_block_in_place(self):
        self.run_cli("--apply")
        text = self.agents.read_text(encoding="utf-8")
        self.agents.write_text(text.replace(inst.BEGIN + "\n", inst.BEGIN + "\nstale\n") + "\n## After\n", encoding="utf-8")
        rc, out, _ = self.run_cli("--apply")
        self.assertEqual(rc, 0)
        self.assertIn("apply=updated", out)
        new = self.agents.read_text(encoding="utf-8")
        self.assertNotIn("stale", new)
        self.assertEqual(new.count(inst.BEGIN), 1)
        self.assertTrue(new.endswith("\n## After\n"))

    def test_rollback_dry_run_then_apply(self):
        self.run_cli("--apply")
        rc, out, _ = self.run_cli("--rollback")
        self.assertEqual(rc, 0)
        self.assertIn("rollback=dry-run", out)
        self.assertIn(inst.BEGIN, self.agents.read_text(encoding="utf-8"))
        rc, out, _ = self.run_cli("--rollback", "--rollback-apply")
        self.assertEqual(rc, 0, out)
        self.assertIn("rollback=done", out)
        self.assertEqual(self.agents.read_text(encoding="utf-8"), BASE_AGENTS)

    def test_rollback_refuses_when_changed_after_install(self):
        self.run_cli("--apply")
        self.agents.write_text(self.agents.read_text(encoding="utf-8") + "\nextra edit\n", encoding="utf-8")
        rc, _, err = self.run_cli("--rollback", "--rollback-apply")
        self.assertEqual(rc, 2)
        self.assertIn("changed after this install", err)
        rc, out, _ = self.run_cli("--rollback", "--rollback-apply", "--force")
        self.assertEqual(rc, 0)
        self.assertEqual(self.agents.read_text(encoding="utf-8"), BASE_AGENTS)

    def test_missing_directory_command_warns_and_blocks_apply(self):
        self.fake.directory_available = False
        rc, out, _ = self.run_cli("--dry-run")
        self.assertEqual(rc, 0)
        self.assertIn("directory_groups_members=MISSING", out)
        self.assertIn("WARNING", out)
        rc, _, err = self.run_cli("--apply")
        self.assertEqual(rc, 2)
        self.assertIn("directory command missing", err)
        self.assertEqual(self.agents.read_text(encoding="utf-8"), BASE_AGENTS)

    def test_in_container_data_detected_and_written_via_docker_exec(self):
        self.fake.bind_mounted = False
        rc, out, _ = self.run_cli("--apply")
        self.assertEqual(rc, 0)
        self.assertIn("data_location=in-container", out)
        self.assertIn("io=docker-exec", out)
        execs = [c for c in self.fake.calls if c[:2] == ["docker", "exec"]]
        self.assertTrue(any("python3" in c for c in execs))
        self.assertIn(inst.BEGIN, self.agents.read_text(encoding="utf-8"))

    def test_bind_mount_detected(self):
        rc, out, _ = self.run_cli("--check")
        self.assertIn("data_location=bind-mount", out)

    def test_missing_agents_is_error(self):
        self.agents.unlink()
        rc, _, err = self.run_cli("--check")
        self.assertEqual(rc, 2)
        self.assertIn("not found", err)

    def test_custom_workspace(self):
        ws = self.root / "root/.openclaw/workspace-alt"
        ws.mkdir()
        (ws / "AGENTS.md").write_text(BASE_AGENTS, encoding="utf-8")
        rc, out, _ = self.run_cli("--workspace", "/root/.openclaw/workspace-alt", "--apply")
        self.assertEqual(rc, 0)
        self.assertIn("agents=/root/.openclaw/workspace-alt/AGENTS.md", out)
        self.assertEqual(self.agents.read_text(encoding="utf-8"), BASE_AGENTS)


if __name__ == "__main__":
    unittest.main(verbosity=2)
