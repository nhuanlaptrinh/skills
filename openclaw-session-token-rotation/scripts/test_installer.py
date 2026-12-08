#!/usr/bin/env python3
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch


source = Path(__file__).with_name("install.py")
spec = importlib.util.spec_from_file_location("installer", source)
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        root = Path(self.directory.name)
        self.args = SimpleNamespace(
            container="user-fixture",
            member_label="fixture",
            member_home="/root",
            member_data_dir=root / "member",
            center_dir=root / "center",
            backup_root=root / "backup",
            agent="main",
            channels="auto",
            threshold=70000,
            force_threshold=180000,
            idle_seconds=180,
            cron_schedule="* * * * *",
            cron_schedule_explicit=False,
            apply=False,
            upgrade=False,
            upgrade_runtime=False,
            runtime_name="rotate_sessions_70k.py",
            reset_receipt_mode=None,
            handoff_dir=None,
            workspace_dir=None,
            resume_paused=False,
            force=False,
            no_auto_features=False,
            runtime_name_explicit=False,
            receipt_mode_explicit=False,
            handoff_dir_explicit=False,
            workspace_dir_explicit=False,
        )
        self.registry = {"unrelated": {"run_command": "true", "type": "python"}}
        self.cron = "15 6 * * * /usr/bin/true\n"

    def _write_member_files(self, channels_obj):
        home = self.args.member_data_dir / ".openclaw"
        (home / "state").mkdir(parents=True, exist_ok=True)
        (home / "openclaw.json").write_text(json.dumps({"channels": channels_obj}))
        with sqlite3.connect(home / "state/openclaw.sqlite") as database:
            database.execute("create table if not exists fixture (value text)")
            database.execute("insert into fixture values ('preserved')")

    def test_auto_channel_detection(self):
        self._write_member_files({"zalouser": {"enabled": True}})
        self.args.resolved_prefixes = None
        self.assertEqual(installer.resolve_prefixes(self.args), ["agent:main:zalouser:"])

        self._write_member_files({"telegram": {"enabled": True, "accounts": {"bot1": {"enabled": True}}}})
        self.args.resolved_prefixes = None
        self.assertEqual(installer.resolve_prefixes(self.args), ["agent:main:telegram:"])

        self._write_member_files({
            "telegram": {"enabled": True, "accounts": {"bot1": {"enabled": True}}},
            "zalouser": {"enabled": True},
        })
        self.args.resolved_prefixes = None
        self.assertEqual(
            installer.resolve_prefixes(self.args),
            ["agent:main:zalouser:", "agent:main:telegram:"],
        )

        self._write_member_files({"telegram": {"enabled": False}})
        self.args.resolved_prefixes = None
        with self.assertRaisesRegex(RuntimeError, "no enabled zalouser or telegram"):
            installer.resolve_prefixes(self.args)

    def test_plan_preserves_unrelated_and_is_idempotent(self):
        key, updated, cron = installer.make_plan(self.args, self.registry, self.cron)
        self.assertEqual(updated["unrelated"], self.registry["unrelated"])
        self.assertIn(self.cron.strip(), cron)
        self.assertIn("--key-prefix agent:main:zalouser: --key-prefix agent:main:telegram:", updated[key]["run_command"])
        self.assertEqual(installer.make_plan(self.args, updated, cron), (key, updated, cron))
        self.assertEqual(cron.count("# BEGIN member_fixture_sessions_70k"), 1)

    def test_upgrade_expands_channels_and_preserves_staggered_cron(self):
        old_registry = {
            "member_fixture_sessions": {
                "run_command": "python3 /old/rotate_zalo_sessions_70k.py --container user-fixture --key-prefix agent:main:zalouser:",
                "type": "openclaw_session",
            }
        }
        staggered = f"# BEGIN member_fixture_sessions_70k\n5-59/15 * * * * {self.args.center_dir}/run_project.sh member_fixture_sessions\n# END member_fixture_sessions_70k\n"
        # Without --upgrade, channel expansion is refused
        with self.assertRaisesRegex(RuntimeError, "--upgrade"):
            installer.make_plan(self.args, old_registry, staggered)
        # With --upgrade, channel scope expands to both and staggered schedule is preserved
        self.args.upgrade = True
        key, updated, new_cron = installer.make_plan(self.args, old_registry, staggered)
        self.assertIn("--key-prefix agent:main:zalouser: --key-prefix agent:main:telegram:", updated[key]["run_command"])
        self.assertIn(f"5-59/15 * * * * {self.args.center_dir}/run_project.sh member_fixture_sessions", new_cron)

    def test_duplicate_scope_is_rejected(self):
        registry = {"another_job": {"run_command": "python3 rotate.py --container user-fixture --key-prefix agent:main:telegram:"}}
        with self.assertRaisesRegex(RuntimeError, "already covers"):
            installer.make_plan(self.args, registry, self.cron)

    def test_conflicting_cron_block_is_rejected(self):
        cron = "# BEGIN member_fixture_sessions_70k\n* * * * * unexpected-command\n# END member_fixture_sessions_70k\n"
        with self.assertRaisesRegex(RuntimeError, "differs"):
            installer.make_plan(self.args, self.registry, cron)

    def test_dry_run_makes_no_files(self):
        with patch.object(installer, "arguments", return_value=self.args), \
             patch.object(installer, "verify_target"), \
             patch.object(installer, "crontab", return_value=self.cron):
            self.assertEqual(installer.main(), 0)
        self.assertFalse(self.args.center_dir.exists())
        self.assertFalse(self.args.backup_root.exists())

    def test_mount_mismatch_stops_before_rpc(self):
        self._write_member_files({"telegram": {"enabled": True}})
        result = SimpleNamespace(returncode=0, stdout=json.dumps({
            "running": True, "mounts": [{"Destination": "/root", "Source": "/different/member"}],
        }))
        with patch.object(installer, "execute", return_value=result) as execute:
            with self.assertRaisesRegex(RuntimeError, "does not match"):
                installer.verify_target(self.args)
            self.assertEqual(execute.call_count, 1)

    def test_apply_backs_up_and_repeat_does_not_reschedule(self):
        self._write_member_files({"telegram": {"enabled": True}, "zalouser": {"enabled": True}})
        path = self.args.center_dir / "project_config.json"
        installer.atomic_write(path, json.dumps(self.registry).encode())
        key, registry, cron = installer.make_plan(self.args, self.registry, self.cron)
        with patch.object(installer, "crontab", side_effect=[self.cron, cron]), \
             patch.object(installer, "execute", return_value=SimpleNamespace(returncode=0)) as execute:
            installer.apply_plan(self.args, path, key, registry, cron, self.cron)
            self.assertEqual(execute.call_count, 1)
        backups = list(self.args.backup_root.glob("*/*"))
        self.assertEqual(len(backups), 1)
        backup = backups[0]
        self.assertEqual((backup / "crontab.before").read_text(), self.cron)
        self.assertEqual((backup / "openclaw.json").stat().st_mode & 0o777, 0o600)
        with sqlite3.connect(backup / "openclaw.sqlite") as database:
            self.assertEqual(database.execute("select value from fixture").fetchone()[0], "preserved")
        self.assertTrue(os.access(self.args.center_dir / "run_project.sh", os.X_OK))
        with patch.object(installer, "crontab", return_value=cron), \
             patch.object(installer, "execute") as execute:
            installer.apply_plan(self.args, path, key, registry, cron, cron)
            execute.assert_not_called()

    def test_paused_block_needs_resume_flag_and_is_reenabled(self):
        line = f"* * * * * {self.args.center_dir}/run_project.sh member_fixture_sessions"
        cron = (
            "# BEGIN member_fixture_sessions_70k\n# PAUSED 2026-10-26: reduce host load | "
            + line
            + "\n# END member_fixture_sessions_70k\n"
        )
        with self.assertRaisesRegex(RuntimeError, "PAUSED"):
            installer.make_plan(self.args, self.registry, cron)
        self.args.resume_paused = True
        _key, _updated, resumed = installer.make_plan(self.args, self.registry, cron)
        self.assertIn("\n" + line + "\n", resumed)
        self.assertNotIn("PAUSED", resumed)
        self.assertEqual(resumed.count("# BEGIN member_fixture_sessions_70k"), 1)

    def test_agents_rules_added_once_and_upgrades_legacy_zalo_markers(self):
        workspace = Path(self.directory.name) / "ws"
        workspace.mkdir()
        legacy_md = (
            "# Mine\n\nkeep me\n\n"
            "<!-- BEGIN zalo-context-handoff -->\nold zalo handoff\n<!-- END zalo-context-handoff -->\n\n"
            "<!-- BEGIN zalo-anti-stall -->\nold anti stall\n<!-- END zalo-anti-stall -->\n"
        )
        (workspace / "AGENTS.md").write_text(legacy_md)
        self.args.workspace_dir = workspace
        upgraded = installer.plan_agents(self.args)
        self.assertIn("keep me", upgraded)
        self.assertNotIn("zalo-context-handoff", upgraded)
        self.assertNotIn("zalo-anti-stall", upgraded)
        self.assertIn("<!-- BEGIN openclaw-context-handoff -->", upgraded)
        self.assertIn("<!-- BEGIN openclaw-anti-stall -->", upgraded)
        self.assertIn("handoff-telegram-", upgraded)
        (workspace / "AGENTS.md").write_text(upgraded)
        self.assertIsNone(installer.plan_agents(self.args))


if __name__ == "__main__":
    unittest.main(verbosity=2)
