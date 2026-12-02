// usage: node behaviour_test.mjs <patched-module.mjs>   (module must export als, startZaloListener, sendZaloTypingEvent)
import { pathToFileURL } from "node:url";
import assert from "node:assert/strict";
const m = await import(pathToFileURL(process.argv[2]).href);
const calls = [];
const api = { sendTypingEvent: async (id, type) => { calls.push([id, type]); } };
// 1) before any listener: no live api -> must NOT throw, must NOT call
await m.sendZaloTypingEvent("thread-1", { profile: "default" });
assert.equal(calls.length, 0, "no live session -> skip silently");
// 2) listener starts INSIDE plugin scope; typing is requested OUTSIDE scope (core keepalive)
const state = { apiByProfile: new Map(), activeListeners: new Map() };
await m.als.run(state, () => m.startZaloListener({ profile: "default", api }));
await m.sendZaloTypingEvent("thread-1", { profile: "Default", isGroup: true });
await m.sendZaloTypingEvent("thread-2", { profile: undefined });
assert.deepEqual(calls, [["thread-1", 1], ["thread-2", 0]], "typing sent via remembered live api, outside scope");
// 3) listener known but explicitly not connected -> skip
calls.length = 0;
const st2 = { apiByProfile: new Map(), activeListeners: new Map() };
await m.als.run(st2, () => m.startZaloListener({ profile: "other", api, connected: false }));
await m.sendZaloTypingEvent("t", { profile: "other" });
assert.equal(calls.length, 0, "listener not connected -> skip");
console.log("behaviour OK");
