#!/usr/bin/env python3
from pathlib import Path
import importlib.util
import tempfile
import time
from types import SimpleNamespace
from unittest.mock import patch


path = Path(__file__).with_name("rotate_sessions.py")
spec = importlib.util.spec_from_file_location("rotation", path)
rotation = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rotation)

args = SimpleNamespace(
    container="fixture",
    member_home="/root",
    agent="main",
    key_prefixes=["agent:main:zalouser:", "agent:main:telegram:"],
    key_prefix="agent:main:zalouser:",
    threshold=70000,
    force_threshold=180000,
    active_window_seconds=180,
    dry_run=False,
    state_dir=Path("/tmp"),
    max_resets_per_run=1,
    reset_receipt_mode="auto",
    handoff_dir=None,
    handoff_messages=40,
)

zalo_base = {
    "key": "agent:main:zalouser:direct:fixture",
    "totalTokens": 70000,
    "updatedAt": 700000,
    "sessionId": "old-zalo",
    "status": "done",
    "hasActiveRun": False,
    "activeRunIds": [],
    "totalTokensFresh": True,
    "archived": False,
}
telegram_base = dict(
    zalo_base,
    key="agent:main:telegram:group:-100987654321",
    sessionId="old-tg",
    totalTokens=75000,
)

assert rotation.candidate(zalo_base, args, 1000000)
assert rotation.candidate(telegram_base, args, 1000000)
assert not rotation.candidate(dict(zalo_base, key="agent:other:zalouser:direct:1"), args, 1000000)

# Single-channel restriction works too
zalo_only_args = SimpleNamespace(**dict(args.__dict__, key_prefixes=["agent:main:zalouser:"]))
assert rotation.candidate(zalo_base, zalo_only_args, 1000000)
assert not rotation.candidate(telegram_base, zalo_only_args, 1000000)

tg_only_args = SimpleNamespace(**dict(args.__dict__, key_prefixes=["agent:main:telegram:"]))
assert rotation.candidate(telegram_base, tg_only_args, 1000000)
assert not rotation.candidate(zalo_base, tg_only_args, 1000000)

for changes in (
    {"totalTokens": 69999},
    {"hasActiveRun": True},
    {"activeRunIds": ["run"]},
    {"status": "running"},
    {"updatedAt": 900000},
    {"totalTokensFresh": False},
    {"archived": True},
    {"sessionId": None},
):
    assert not rotation.candidate(dict(zalo_base, **changes), args, 1000000)

# Multi-channel rotation picks highest-token candidate first (telegram_base = 75k > zalo_base = 70k)
reset_keys = []
def record_rpc(_a, method, params):
    if method == "sessions.reset":
        reset_keys.append(params["key"])
    return {"ok": True, "entry": {"sessionId": "new-id"}}

with patch.object(rotation, "list_sessions", side_effect=[[zalo_base, telegram_base], [zalo_base, telegram_base]]), \
     patch.object(rotation, "run_rpc", side_effect=record_rpc):
    assert rotation.rotate(args) == 0
assert reset_keys == [telegram_base["key"]], reset_keys

args.dry_run = True
with patch.object(rotation, "list_sessions", return_value=[zalo_base, telegram_base]), \
     patch.object(rotation, "run_rpc") as rpc:
    assert rotation.rotate(args) == 0
    rpc.assert_not_called()

# --- 2026.10.6+ receipt: same sessionId, new lifecycleRevision, zeroed fresh counters
now_ms = int(time.time() * 1000)
prev = dict(telegram_base, lifecycleRevision="rev-old")
boundary = {
    "ok": True,
    "key": telegram_base["key"],
    "entry": {
        "sessionId": "old-tg",
        "lifecycleRevision": "rev-new",
        "totalTokensFresh": True,
        "inputTokens": 0,
        "outputTokens": 0,
        "totalTokens": 0,
        "updatedAt": now_ms,
        "sessionStartedAt": now_ms,
    },
}
assert rotation.verify_reset_receipt(boundary, telegram_base["key"], prev, now_ms, "reset-boundary")
assert rotation.verify_reset_receipt(boundary, telegram_base["key"], prev, now_ms, "auto")
assert not rotation.verify_reset_receipt(boundary, telegram_base["key"], prev, now_ms, "new-session-id")
same_rev = dict(boundary, entry=dict(boundary["entry"], lifecycleRevision="rev-old"))
assert not rotation.verify_reset_receipt(same_rev, telegram_base["key"], prev, now_ms, "auto")
assert not rotation.verify_reset_receipt(dict(boundary, entry=dict(boundary["entry"], totalTokens=5)), telegram_base["key"], prev, now_ms, "auto")
assert rotation.verify_reset_receipt({"ok": True, "entry": {"sessionId": "new"}}, telegram_base["key"], prev, now_ms, "new-session-id")

# --- handoff note for both Zalo and Telegram
messages = [
    {"role": "user", "content": "làm tiếp biểu 35-72, password: hunter2", "timestamp": now_ms, "__openclaw": {"senderName": "Kiên"}},
    {"role": "assistant", "content": [{"type": "text", "text": "Chưa xong anh, em đang chốt lại."}]},
]
note = rotation.build_handoff(telegram_base, messages, rotation.datetime.now(rotation.timezone.utc))
assert "hunter2" not in note and "promised more work" in note and "Kiên" in note
assert rotation.handoff_filename("agent:main:zalouser:group:42") == "handoff-zalouser-group-42.md"
assert rotation.handoff_filename("agent:main:telegram:group:-100987654321") == "handoff-telegram-group--100987654321.md"

with tempfile.TemporaryDirectory() as directory:
    args.handoff_dir = Path(directory)
    args.dry_run = False
    calls = []
    def fake_rpc(_a, method, _params):
        calls.append(method)
        if method == "sessions.get":
            return {"messages": messages}
        return {
            "ok": True,
            "key": telegram_base["key"],
            "entry": {
                "sessionId": "old-tg",
                "lifecycleRevision": "rev-new",
                "totalTokensFresh": True,
                "inputTokens": 0,
                "outputTokens": 0,
                "totalTokens": 0,
                "updatedAt": int(time.time() * 1000),
                "sessionStartedAt": int(time.time() * 1000),
            },
        }
    with patch.object(rotation, "list_sessions", side_effect=[[prev], [prev]]), \
         patch.object(rotation, "run_rpc", side_effect=fake_rpc):
        assert rotation.rotate(args) == 0
    assert calls == ["sessions.get", "sessions.reset"], calls
    written = list(Path(directory).glob("handoff-*.md"))
    assert len(written) == 1 and (written[0].stat().st_mode & 0o777) == 0o600
    written[0].unlink()
    args.dry_run = True
    calls.clear()
    with patch.object(rotation, "list_sessions", return_value=[prev]), \
         patch.object(rotation, "run_rpc", side_effect=fake_rpc):
        assert rotation.rotate(args) == 0
    assert calls == ["sessions.get"] and not list(Path(directory).glob("handoff-*.md"))
    args.dry_run = False
    def failing_rpc(a, method, params):
        if method == "sessions.get":
            raise RuntimeError("boom")
        return fake_rpc(a, method, params)
    with patch.object(rotation, "list_sessions", side_effect=[[prev], [prev]]), \
         patch.object(rotation, "run_rpc", side_effect=failing_rpc):
        assert rotation.rotate(args) == 0

# --- 180k emergency force-threshold cap overrides active/idle window
runaway = dict(zalo_base, totalTokens=185000, hasActiveRun=True, activeRunIds=["run-loop"], status="running", updatedAt=999000)
assert rotation.candidate(runaway, args, 1000000)
assert not rotation.candidate(dict(runaway, totalTokensFresh=False), args, 1000000)
assert not rotation.candidate(dict(runaway, archived=True), args, 1000000)
args.force_threshold = 0
assert not rotation.candidate(runaway, args, 1000000)
args.force_threshold = 180000
print("rotation_fixtures=all_passed multi_channel_handoff_and_receipt_fixtures_passed")
