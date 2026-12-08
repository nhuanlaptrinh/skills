#!/usr/bin/env python3
"""Unit tests for OpenClaw version and feature detection."""

import importlib.util
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch


path = Path(__file__).with_name("rotate_sessions.py")
spec = importlib.util.spec_from_file_location("rotation", path)
rotation = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rotation)

install_path = Path(__file__).with_name("install.py")
install_spec = importlib.util.spec_from_file_location("installer", install_path)
installer = importlib.util.module_from_spec(install_spec)
install_spec.loader.exec_module(installer)


def args(**kwargs):
    values = dict(
        container="user-avata",
        member_home="/root",
        force=False,
        force_threshold=180000,
        runtime_name="rotate_sessions_70k.py",
        reset_receipt_mode=None,
        handoff_dir=None,
        workspace_dir=None,
        no_auto_features=False,
        runtime_name_explicit=False,
        receipt_mode_explicit=False,
        handoff_dir_explicit=False,
        workspace_dir_explicit=False,
        member_data_dir=Path("/data/member/root"),
    )
    values.update(kwargs)
    return SimpleNamespace(**values)


class VersionParseTests(unittest.TestCase):
    def test_parses_official_cli_output(self):
        self.assertEqual(
            rotation.parse_openclaw_version("OpenClaw 2026.10.6 (fe06181)"),
            (2026, 10, 6),
        )
        self.assertEqual(rotation.parse_openclaw_version("OpenClaw 2026.9.9"), (2026, 9, 9))
        self.assertEqual(rotation.parse_openclaw_version("OpenClaw 2026.11.13 (abc)"), (2026, 11, 13))

    def test_rejects_garbage(self):
        self.assertIsNone(rotation.parse_openclaw_version(""))
        self.assertIsNone(rotation.parse_openclaw_version("not a version"))
        self.assertIsNone(rotation.parse_openclaw_version("OpenClaw 2026.13.1"))
        self.assertIsNone(rotation.parse_openclaw_version("OpenClaw 2026.0.1"))

    def test_format(self):
        self.assertEqual(rotation.format_openclaw_version((2026, 9, 9)), "2026.9.9")


class VersionGateTests(unittest.TestCase):
    def test_refuses_older_than_minimum(self):
        with self.assertRaisesRegex(RuntimeError, "older than 2026.9.9"):
            rotation.require_openclaw_support(
                args(), (2026, 9, 7), "OpenClaw 2026.9.7", {"expected_session_id": True},
            )

    def test_force_allows_older(self):
        rotation.require_openclaw_support(
            args(force=True), (2026, 9, 7), "OpenClaw 2026.9.7", {"expected_session_id": True},
        )

    def test_refuses_unparsed_without_force(self):
        with self.assertRaisesRegex(RuntimeError, "cannot parse OpenClaw version"):
            rotation.require_openclaw_support(args(), None, "??? ", {"expected_session_id": True})

    def test_force_allows_unparsed(self):
        rotation.require_openclaw_support(args(force=True), None, "???", {"expected_session_id": True})

    def test_accepts_minimum_and_newer(self):
        for version in ((2026, 9, 9), (2026, 10, 6), (2026, 11, 13), (2027, 1, 1)):
            rotation.require_openclaw_support(
                args(), version, f"OpenClaw {rotation.format_openclaw_version(version)}",
                {"expected_session_id": True},
            )

    def test_refuses_missing_expected_session_id(self):
        with self.assertRaisesRegex(RuntimeError, "expectedSessionId"):
            rotation.require_openclaw_support(
                args(), (2026, 10, 6), "OpenClaw 2026.10.6", {"expected_session_id": False},
            )

    def test_force_allows_missing_expected_session_id(self):
        rotation.require_openclaw_support(
            args(force=True), (2026, 10, 6), "OpenClaw 2026.10.6", {"expected_session_id": False},
        )


class FeatureProbeTests(unittest.TestCase):
    def test_reset_boundary_from_version(self):
        fake = SimpleNamespace(returncode=0, stdout="expectedSessionId=yes", stderr="")
        with patch.object(rotation, "container_exec", return_value=fake):
            features = rotation.probe_openclaw_features(args(), (2026, 10, 6))
        self.assertTrue(features["expected_session_id"])
        self.assertTrue(features["reset_boundary"])
        self.assertTrue(features["full_path"])
        self.assertEqual(features["receipt_mode"], "auto")
        self.assertFalse(features["new_session_id_proof"])

    def test_compat_path_before_reset_boundary(self):
        fake = SimpleNamespace(returncode=0, stdout="expectedSessionId=yes", stderr="")
        with patch.object(rotation, "container_exec", return_value=fake):
            features = rotation.probe_openclaw_features(args(), (2026, 9, 9))
        self.assertTrue(features["expected_session_id"])
        self.assertFalse(features["reset_boundary"])
        self.assertFalse(features["full_path"])
        self.assertTrue(features["new_session_id_proof"])

    def test_version_fallback_when_probe_unknown(self):
        fake = SimpleNamespace(returncode=0, stdout="expectedSessionId=unknown", stderr="")
        with patch.object(rotation, "container_exec", return_value=fake):
            features = rotation.probe_openclaw_features(args(), (2026, 9, 9))
        self.assertTrue(features["expected_session_id"])

    def test_detect_prints_and_returns(self):
        version_result = SimpleNamespace(returncode=0, stdout="OpenClaw 2026.10.6 (fe06181)\n", stderr="")
        probe_result = SimpleNamespace(returncode=0, stdout="expectedSessionId=yes\n", stderr="")
        with patch.object(rotation, "container_exec", side_effect=[version_result, probe_result]):
            version, features = rotation.detect_openclaw(args())
        self.assertEqual(version, (2026, 10, 6))
        self.assertTrue(features["full_path"])

    def test_detect_refuses_old_version(self):
        version_result = SimpleNamespace(returncode=0, stdout="OpenClaw 2026.9.7\n", stderr="")
        probe_result = SimpleNamespace(returncode=0, stdout="expectedSessionId=yes\n", stderr="")
        with patch.object(rotation, "container_exec", side_effect=[version_result, probe_result]):
            with self.assertRaisesRegex(RuntimeError, "older than 2026.9.9"):
                rotation.detect_openclaw(args())

    def test_read_version_failure(self):
        failed = SimpleNamespace(returncode=1, stdout="", stderr="not found")
        with patch.object(rotation, "container_exec", return_value=failed):
            with self.assertRaisesRegex(RuntimeError, "openclaw --version failed"):
                rotation.read_openclaw_version(args())


class InstallerAdaptTests(unittest.TestCase):
    def test_full_path_fills_defaults(self):
        target = args()
        kind = installer.apply_detected_features(target, {
            "full_path": True, "receipt_mode": "auto",
        })
        self.assertEqual(kind, "full")
        self.assertEqual(target.runtime_name, "rotate_sessions_70k_handoff.py")
        self.assertEqual(target.reset_receipt_mode, "auto")
        self.assertEqual(target.handoff_dir, Path("/data/member/root/.openclaw/workspace/memory"))
        self.assertEqual(target.workspace_dir, Path("/data/member/root/.openclaw/workspace"))

    def test_compat_path_does_not_fill_handoff(self):
        target = args()
        kind = installer.apply_detected_features(target, {
            "full_path": False, "receipt_mode": "auto",
        })
        self.assertEqual(kind, "compat")
        self.assertEqual(target.runtime_name, "rotate_sessions_70k.py")
        self.assertIsNone(target.reset_receipt_mode)
        self.assertIsNone(target.handoff_dir)
        self.assertIsNone(target.workspace_dir)

    def test_explicit_flags_are_kept(self):
        target = args(
            runtime_name_explicit=True,
            receipt_mode_explicit=True,
            handoff_dir_explicit=True,
            workspace_dir_explicit=True,
            runtime_name="custom_runner.py",
            reset_receipt_mode="new-session-id",
            handoff_dir=Path("/custom/memory"),
            workspace_dir=Path("/custom/ws"),
        )
        installer.apply_detected_features(target, {"full_path": True, "receipt_mode": "auto"})
        self.assertEqual(target.runtime_name, "custom_runner.py")
        self.assertEqual(target.reset_receipt_mode, "new-session-id")
        self.assertEqual(target.handoff_dir, Path("/custom/memory"))
        self.assertEqual(target.workspace_dir, Path("/custom/ws"))

    def test_no_auto_features_skips_full_path(self):
        target = args(no_auto_features=True)
        kind = installer.apply_detected_features(target, {"full_path": True, "receipt_mode": "auto"})
        self.assertEqual(kind, "compat")
        self.assertEqual(target.runtime_name, "rotate_sessions_70k.py")
        self.assertIsNone(target.handoff_dir)

    def test_runtime_options_include_force(self):
        self.assertIn("--force", installer.runtime_options(args(force=True)))
        self.assertNotIn("--force", installer.runtime_options(args(force=False)))


if __name__ == "__main__":
    unittest.main(verbosity=2)
