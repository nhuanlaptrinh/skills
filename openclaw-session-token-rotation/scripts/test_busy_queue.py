#!/usr/bin/env python3
"""Fixtures for the 2026-12-09 incident: never reset a busy session, and dead-letter a lane stuck behind a
cancelled user-stop pending input exactly like OpenClaw's own retry-limit dead-letter."""
from pathlib import Path
import contextlib
import importlib.util
import io
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

path = Path(__file__).with_name("rotate_sessions.py")
spec = importlib.util.spec_from_file_location("rotation_busy", path)
rotation = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rotation)

KEY = "agent:main:zalouser:direct:8800000000000000001"
OTHER = "agent:main:zalouser:group:5500000000000000002"


def make_args(state_dir, **extra):
    base = dict(
        container="fixture", member_home="/root", agent="main",
        key_prefixes=["agent:main:zalouser:", "agent:main:telegram:"], key_prefix="agent:main:zalouser:",
        threshold=70000, force_threshold=180000, active_window_seconds=180, dry_run=False,
        state_dir=Path(state_dir), max_resets_per_run=1, reset_receipt_mode="auto",
        handoff_dir=None, handoff_container_dir=None, handoff_messages=40,
        max_force_deferral_seconds=1800, no_busy_probe=False, no_queue_repair=False,
        stuck_min_attempts=2, scope_digest="fixturedigest",
    )
    base.update(extra)
    return SimpleNamespace(**base)


def session(key=KEY, tokens=705005, **extra):
    data = {
        "key": key, "totalTokens": tokens, "updatedAt": 1, "sessionId": "sid-" + key[-4:], "status": "done",
        "hasActiveRun": False, "activeRunIds": [], "totalTokensFresh": True, "archived": False,
    }
    data.update(extra)
    return data


class FakeGateway:
    def __init__(self, sessions):
        self.sessions = sessions
        self.resets = []

    def __call__(self, args, method, params):
        if method == "sessions.list":
            return {"ok": True, "sessions": [dict(s) for s in self.sessions]}
        if method == "sessions.reset":
            self.resets.append(params["key"])
            return {"ok": True, "key": params["key"], "entry": {"sessionId": "new-" + params["key"][-4:]}}
        raise AssertionError(method)


def run_rotate(args, gateway, probe_results):
    probes = list(probe_results)

    def fake_probe(_args, keys):
        value = probes.pop(0) if probes else probe_results[-1]
        return value

    out = io.StringIO()
    with patch.object(rotation, "run_rpc", gateway), patch.object(rotation, "probe_busy", fake_probe), \
            patch.object(rotation, "repair_stuck_queue", lambda _a: []), contextlib.redirect_stdout(out):
        assert rotation.rotate(args) == 0
    return out.getvalue()


class DeferralTests(unittest.TestCase):
    def test_force_candidate_with_pending_inputs_is_deferred_not_reset(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = make_args(tmp)
            gw = FakeGateway([session()])
            log = run_rotate(args, gw, [{KEY: {"pending_inputs": 1, "ingress_unsettled": 0}}])
            self.assertEqual(gw.resets, [])
            self.assertIn("defer session=agent:main:zalouser#", log)
            self.assertIn("mode=force", log)
            self.assertIn("reason=SKIP:pending_inputs=1", log)
            self.assertIn("summary reset=0 deferred=1", log)
            saved = json.loads((Path(tmp) / "session_rotation_deferrals_fixturedigest.json").read_text())
            self.assertEqual(list(saved), [rotation.label(KEY)])

    def test_force_candidate_with_unsettled_ingress_or_active_run_is_deferred(self):
        with tempfile.TemporaryDirectory() as tmp:
            gw = FakeGateway([session()])
            log = run_rotate(make_args(tmp), gw, [{KEY: {"pending_inputs": 0, "ingress_unsettled": 3}}])
            self.assertIn("reason=SKIP:ingress_unsettled=3", log)
            gw2 = FakeGateway([session(hasActiveRun=True, activeRunIds=["r1"], status="running")])
            log2 = run_rotate(make_args(tmp), gw2, [{}])
            self.assertIn("reason=SKIP:active_run", log2)
            self.assertEqual(gw.resets + gw2.resets, [])

    def test_idle_candidate_is_deferred_when_queue_busy(self):
        with tempfile.TemporaryDirectory() as tmp:
            gw = FakeGateway([session(tokens=90000)])
            log = run_rotate(make_args(tmp), gw, [{KEY: {"pending_inputs": 0, "ingress_unsettled": 1}}])
            self.assertIn("mode=idle", log)
            self.assertEqual(gw.resets, [])

    def test_max_deferral_logs_alert_but_still_defers(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = make_args(tmp, max_force_deferral_seconds=60)
            (Path(tmp) / "session_rotation_deferrals_fixturedigest.json").write_text(json.dumps({rotation.label(KEY): 1000}))
            gw = FakeGateway([session()])
            log = run_rotate(args, gw, [{KEY: {"pending_inputs": 2, "ingress_unsettled": 0}}])
            self.assertIn("force_deferral_exceeded", log)
            self.assertIn("action=still_deferred", log)
            self.assertEqual(gw.resets, [])

    def test_reset_happens_once_quiet_and_clears_deferral(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = make_args(tmp)
            (Path(tmp) / "session_rotation_deferrals_fixturedigest.json").write_text(json.dumps({rotation.label(KEY): 1000}))
            gw = FakeGateway([session()])
            quiet = {KEY: {"pending_inputs": 0, "ingress_unsettled": 0}}
            log = run_rotate(args, gw, [quiet, quiet])
            self.assertEqual(gw.resets, [KEY])
            self.assertIn("reset_ok", log)
            saved = json.loads((Path(tmp) / "session_rotation_deferrals_fixturedigest.json").read_text())
            self.assertEqual(saved, {})

    def test_late_busy_signal_just_before_reset_defers(self):
        with tempfile.TemporaryDirectory() as tmp:
            gw = FakeGateway([session()])
            quiet = {KEY: {"pending_inputs": 0, "ingress_unsettled": 0}}
            late = {KEY: {"pending_inputs": 1, "ingress_unsettled": 1}}
            log = run_rotate(make_args(tmp), gw, [quiet, late])
            self.assertIn("stage=pre_reset", log)
            self.assertEqual(gw.resets, [])

    def test_busy_session_does_not_block_other_candidate(self):
        with tempfile.TemporaryDirectory() as tmp:
            gw = FakeGateway([session(), session(key=OTHER, tokens=95000)])
            probe = {KEY: {"pending_inputs": 1, "ingress_unsettled": 0}, OTHER: {"pending_inputs": 0, "ingress_unsettled": 0}}
            log = run_rotate(make_args(tmp), gw, [probe, probe])
            self.assertEqual(gw.resets, [OTHER])
            self.assertIn("summary reset=1 deferred=1", log)

    def test_probe_unavailable_falls_back_to_api_signals(self):
        with tempfile.TemporaryDirectory() as tmp:
            gw = FakeGateway([session()])
            log = run_rotate(make_args(tmp), gw, [None])
            self.assertIn("busy_probe=unavailable", log)
            self.assertEqual(gw.resets, [KEY])


def build_fixture_home(root):
    home = Path(root)
    state = home / ".openclaw/state"
    agent = home / ".openclaw/agents/main/agent"
    state.mkdir(parents=True)
    agent.mkdir(parents=True)
    s = sqlite3.connect(state / "openclaw.sqlite")
    s.execute("""create table channel_ingress_events (queue_name text, event_id text, channel_id text, account_id text,
        status text, lane_key text, payload_json text, metadata_json text, received_at int, updated_at int,
        claim_token text, claim_owner text, claimed_at int, attempts int, last_attempt_at int, last_error text,
        failed_reason text, failed_at int, completed_at int, completed_metadata_json text)""")
    q = '["zalouser","default"]'
    rows = [
        ("100", "pending", "direct:8800000000000000001", None, 29, "turn-abandoned"),   # stuck head
        ("101", "pending", "direct:8800000000000000001", None, 0, None),                # waiting behind it
        ("200", "pending", "group:5500000000000000002", None, 1, "turn-abandoned"),     # below min attempts
        ("300", "claimed", "direct:8800000000000000003", "tok", 5, "turn-abandoned"),   # currently claimed
        ("400", "pending", "direct:8800000000000000004", None, 5, "timeout"),           # other error
    ]
    for eid, st, lane, tok, att, err in rows:
        s.execute("insert into channel_ingress_events (queue_name,event_id,channel_id,account_id,status,lane_key,payload_json,"
                  "received_at,updated_at,claim_token,attempts,last_error) values (?,?,?,?,?,?,?,?,?,?,?,?)",
                  (q, eid, "zalouser", "default", st, lane, '{"version":1}', 1, 1, tok, att, err))
    s.commit()
    a = sqlite3.connect(agent / "openclaw-agent.sqlite")
    a.execute("""create table session_pending_inputs (seq integer primary key, input_id text, session_key text, session_id text,
        idempotency_key text, run_id text, request_hash text, message_json text, lifecycle_generation text, state text,
        accepted_at int, consumed_event_id text, end_cause text, origin_source_json text)""")

    def msg(event):
        return json.dumps({"role": "user", "content": "x", "__openclaw": {"transport": {"channel": "zalouser", "messageId": f"{event}:1796816256018"}}})
    inputs = [
        ("agent:main:zalouser:direct:8800000000000000001", msg("100"), "cancelled", "user-stop"),
        ("agent:main:zalouser:group:5500000000000000002", msg("200"), "cancelled", "user-stop"),
        ("agent:main:zalouser:direct:8800000000000000003", msg("300"), "cancelled", "user-stop"),
        ("agent:main:zalouser:direct:8800000000000000004", msg("400"), "cancelled", "user-stop"),
        ("agent:main:zalouser:direct:8800000000000000001", json.dumps({"role": "user", "content": "exec"}), "cancelled", "failed"),
        ("agent:main:zalouser:group:5500000000000000002", msg("201"), "queued", None),
    ]
    for key, mj, st, cause in inputs:
        a.execute("insert into session_pending_inputs (session_key,message_json,state,end_cause) values (?,?,?,?)", (key, mj, st, cause))
    a.commit()
    return home


def run_container_script(home, params):
    payload = dict(params, agent="main")
    env = dict(os.environ, HOME=str(home))
    result = subprocess.run([sys.executable, "-c", rotation.CONTAINER_DB_SCRIPT, json.dumps(payload)],
                            capture_output=True, text=True, env=env, timeout=30)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout.strip().splitlines()[-1])


def status_of(home, event):
    s = sqlite3.connect(Path(home) / ".openclaw/state/openclaw.sqlite")
    return s.execute("select status, failed_reason, claim_token from channel_ingress_events where event_id=?", (event,)).fetchone()


class ContainerScriptTests(unittest.TestCase):
    def test_probe_counts_pending_inputs_and_unsettled_ingress(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = build_fixture_home(tmp)
            data = run_container_script(home, {"mode": "probe", "keys": [KEY, OTHER, "agent:main:zalouser:direct:9"]})
            self.assertEqual(data["sessions"][KEY], {"pending_inputs": 0, "ingress_unsettled": 2})
            self.assertEqual(data["sessions"][OTHER], {"pending_inputs": 1, "ingress_unsettled": 1})
            self.assertEqual(data["sessions"]["agent:main:zalouser:direct:9"], {"pending_inputs": 0, "ingress_unsettled": 0})

    def test_report_only_does_not_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = build_fixture_home(tmp)
            data = run_container_script(home, {"mode": "repair", "apply": False, "prefixes": ["agent:main:zalouser:"], "min_attempts": 2})
            self.assertEqual([(i["event"], i["repaired"]) for i in data["stuck"]], [("100", False)])
            self.assertEqual(status_of(home, "100")[0], "pending")

    def test_repair_dead_letters_only_the_stuck_head(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = build_fixture_home(tmp)
            data = run_container_script(home, {"mode": "repair", "apply": True, "prefixes": ["agent:main:zalouser:"], "min_attempts": 2})
            self.assertEqual([(i["event"], i["repaired"]) for i in data["stuck"]], [("100", True)])
            self.assertEqual(status_of(home, "100"), ("failed", "retry-limit-exceeded", None))
            self.assertEqual(status_of(home, "101")[0], "pending")   # waiting message is left for the drain
            self.assertEqual(status_of(home, "200")[0], "pending")   # too few attempts
            self.assertEqual(status_of(home, "300")[0], "claimed")   # claimed by the gateway right now
            self.assertEqual(status_of(home, "400")[0], "pending")   # different error, not this failure mode
            again = run_container_script(home, {"mode": "repair", "apply": True, "prefixes": ["agent:main:zalouser:"], "min_attempts": 2})
            self.assertEqual(again["stuck"], [])

    def test_prefix_filter_excludes_other_channels(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = build_fixture_home(tmp)
            data = run_container_script(home, {"mode": "repair", "apply": True, "prefixes": ["agent:main:telegram:"], "min_attempts": 1})
            self.assertEqual(data["stuck"], [])
            self.assertEqual(status_of(home, "100")[0], "pending")

    def test_missing_databases_report_not_ok(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, HOME=tmp)
            out = subprocess.run([sys.executable, "-c", rotation.CONTAINER_DB_SCRIPT, json.dumps({"mode": "probe", "keys": [], "agent": "main"})],
                                 capture_output=True, text=True, env=env).stdout
            self.assertFalse(json.loads(out)["ok"])

    def test_repair_stuck_queue_logs_hashed_ids(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = make_args(tmp)
            out = io.StringIO()
            fake = {"ok": True, "stuck": [{"key": KEY, "event": "100", "attempts": 29, "repaired": True}]}
            with patch.object(rotation, "container_db", lambda _a, _p: fake), contextlib.redirect_stdout(out):
                rotation.repair_stuck_queue(args)
            self.assertIn("queue_repair_ok session=agent:main:zalouser#", out.getvalue())
            self.assertNotIn("8800000000000000001", out.getvalue())
            self.assertNotIn("event=100", out.getvalue())


class HandoffContainerTests(unittest.TestCase):
    def test_handoff_written_via_docker_exec(self):
        args = make_args("/tmp", handoff_container_dir="/root/.openclaw/workspace/memory")
        calls = []

        def fake_run(command, **kw):
            calls.append((command, kw))
            return subprocess.CompletedProcess(command, 0, "", "")
        with patch.object(rotation.subprocess, "run", fake_run):
            rotation.write_handoff_in_container(args, "handoff-zalouser-direct-1.md", "note")
        command, kw = calls[0]
        self.assertEqual(command[:3], ["docker", "exec", "-i"])
        self.assertIn("fixture", command)
        self.assertEqual(kw["input"], "note")
        self.assertIn("/root/.openclaw/workspace/memory/handoff-zalouser-direct-1.md", command[-1])
        self.assertIn("handoff-zalouser-direct-1.prev.md", command[-1])


if __name__ == "__main__":
    unittest.main(verbosity=1)
