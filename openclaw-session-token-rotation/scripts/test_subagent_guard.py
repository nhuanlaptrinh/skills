#!/usr/bin/env python3
"""Fixtures for the 2026-12-26 Demo_AH incident: never reset a parent session while a child subagent is running,
shortly after it finished (parent still has to deliver the result), while its completion delivery is pending,
while the session was active moments ago, or when the container Python cannot read openclaw-agent.sqlite."""
from pathlib import Path
import importlib.util
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("rotation_subagent", HERE / "rotate_sessions.py")
rotation = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rotation)
sys.path.insert(0, str(HERE))
import test_busy_queue as base  # noqa: E402

PARENT = base.KEY
CHILD = "agent:main:subagent:11111111-2222-3333-4444-555555555555"


def add_subagent_tables(home, runs):
    s = sqlite3.connect(Path(home) / ".openclaw/state/openclaw.sqlite")
    s.execute("create table subagent_runs (run_id text primary key, child_session_key text, controller_session_key text,"
              " requester_session_key text, created_at integer, payload_json text)")
    s.execute("create table task_runs (task_id text primary key, runtime text, requester_session_key text, owner_key text,"
              " child_session_key text, status text, delivery_status text, ended_at integer)")
    for i, (created, payload) in enumerate(runs):
        s.execute("insert into subagent_runs values (?,?,?,?,?,?)",
                  (f"run{i}", CHILD, PARENT, PARENT, created, json.dumps({"parentCompletion": payload})))
    s.commit()
    s.close()


def run_payload(status="terminal", ended=None, delivery="delivered", delivered=None, **extra):
    payload = {"execution": {"status": status, "endedAt": ended}, "delivery": {"status": delivery, "deliveredAt": delivered},
               "expectsCompletionMessage": True}
    payload.update(extra)
    return payload


def local_container_db(home):
    def fake(args, params, timeout=45):
        payload = dict(params, agent="main")
        env = dict(os.environ, HOME=str(home))
        result = subprocess.run([sys.executable, "-c", rotation.CONTAINER_DB_SCRIPT, json.dumps(payload)],
                                capture_output=True, text=True, env=env, timeout=30)
        if result.returncode:
            return None
        data = json.loads(result.stdout.strip().splitlines()[-1])
        return data if data.get("ok") is True else None
    return fake


class SubagentGuardTests(unittest.TestCase):
    def guard(self, runs, node_children=None, **kw):
        with tempfile.TemporaryDirectory() as tmp:
            home = base.build_fixture_home(tmp)
            add_subagent_tables(home, runs)
            args = base.make_args(tmp, subagent_grace_seconds=180, subagent_pending_delivery_max_seconds=1800,
                                  recent_activity_grace_seconds=120, **kw)
            original = rotation.container_db
            rotation.container_db = local_container_db(home)
            try:
                result, ok = rotation.subagent_guard(args, [PARENT], node_children)
            finally:
                rotation.container_db = original
            self.assertTrue(ok)
            return result[PARENT]

    def test_running_child_defers_parent(self):
        now = int(time.time() * 1000)
        self.assertTrue(any(r.startswith("subagent_running") for r in self.guard([(now - 60000, run_payload("running"))])))

    def test_recently_finished_child_defers_parent(self):
        now = int(time.time() * 1000)
        reasons = self.guard([(now - 120000, run_payload(ended=now - 20000, delivered=now - 5000))])
        self.assertTrue(any(r.startswith("subagent_recent") for r in reasons), reasons)

    def test_old_finished_child_does_not_defer(self):
        now = int(time.time() * 1000)
        self.assertEqual(self.guard([(now - 900000, run_payload(ended=now - 600000, delivered=now - 590000))]), [])

    def test_pending_delivery_defers_but_stale_pending_does_not(self):
        now = int(time.time() * 1000)
        fresh = self.guard([(now - 600000, run_payload(ended=now - 400000, delivery="pending"))])
        self.assertIn("subagent_delivery_pending", fresh)
        stale = self.guard([(now - 90000000, run_payload(ended=now - 86400000, delivery="pending"))])
        self.assertEqual(stale, [])

    def test_child_session_node_running_defers_parent(self):
        child = {"session_key": CHILD, "parent_session_key": PARENT, "spawned_by": PARENT, "status": "running"}
        self.assertIn("child_session_running", self.guard([], [child]))

    def test_recent_activity_and_active_subagent_flag(self):
        args = base.make_args("/tmp", recent_activity_grace_seconds=120)
        now = int(time.time() * 1000)
        reasons = rotation.busy_reasons(base.session(tokens=90000, updatedAt=now - 30000), {}, args, now)
        self.assertTrue(any(r.startswith("recent_activity") for r in reasons), reasons)
        reasons = rotation.busy_reasons(base.session(tokens=90000, updatedAt=1, hasActiveSubagentRun=True), {}, args, now)
        self.assertIn("active_subagent", reasons)
        self.assertEqual(rotation.busy_reasons(base.session(tokens=90000, updatedAt=1), {}, args, now), [])

    def test_rotate_defers_parent_with_running_subagent(self):
        gw = base.FakeGateway([base.session()])
        log = base.run_rotate(base.make_args("/tmp", recent_activity_grace_seconds=120), gw,
                              [{PARENT: {"pending_inputs": 0, "ingress_unsettled": 0, "guard": ["subagent_running(running)"]}}])
        self.assertIn("reason=SKIP:subagent_running(running)", log)
        self.assertEqual(gw.resets, [])

    def test_agent_db_unreadable_falls_back_without_failing_probe(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = base.build_fixture_home(tmp)
            add_subagent_tables(home, [])
            db = local_container_db(home)
            data = db(None, {"mode": "probe", "keys": [PARENT]})
            self.assertEqual(data["agent_db"], "python")
            sub = db(None, {"mode": "subagents", "keys": [PARENT]})
            self.assertEqual(sorted(sub["tables"]), ["subagent_runs", "task_runs"])
            # Simulate the Ubuntu 22.04 failure: agent DB present but unreadable by this sqlite3.
            agent = Path(home) / ".openclaw/agents/main/agent/openclaw-agent.sqlite"
            agent.write_bytes(b"not a sqlite database" * 10)
            data = db(None, {"mode": "probe", "keys": [PARENT]})
            self.assertIsNotNone(data)
            self.assertEqual(data["agent_db"], "unavailable")
            self.assertIsNone(data["sessions"][PARENT]["pending_inputs"])
            self.assertEqual(data["sessions"][PARENT]["ingress_unsettled"], 2)


if __name__ == "__main__":
    unittest.main()
