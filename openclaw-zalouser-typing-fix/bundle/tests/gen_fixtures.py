#!/usr/bin/env python3
"""Generate synthetic zalouser-like modules (different shapes) into DIR to test zalouser_typing_patch.py."""
import sys, os
out = sys.argv[1]; os.makedirs(out, exist_ok=True)
HEAD = '''import { AsyncLocalStorage } from "node:async_hooks";
export const als = new AsyncLocalStorage();
const emptySlot = { apiByProfile: new Map(), activeListeners: new Map() };
function getZaloSessionState%(SUF)s() { return als.getStore() ?? emptySlot; }
const ThreadType = { User: 0, Group: 1 };
%(NORM)s
async function ensureApi(profile) {
	const { apiByProfile } = getZaloSessionState%(SUF)s();
	const cached = apiByProfile.get(profile);
	if (cached) return cached;
	throw new Error(`No saved Zalo session for profile "${profile}"`);
}
async function withZaloApi(profileInput, operation) {
	const api = await ensureApi(%(PNORM)s);
	return await operation(api);
}
'''
NORM_FN = 'function normalizeZalouserCredentialProfile(p) { return (p ?? "").toLowerCase().trim() || "default"; }'
TYPING_STD = '''%(EXP)sasync function sendZaloTypingEvent(threadId, options = {}) {
	const trimmedThreadId = threadId.trim();
	if (!trimmedThreadId) throw new Error("No threadId provided");
	await withZaloApi(options.profile, async (api) => {
		const type = options.isGroup ? ThreadType.Group : ThreadType.User;
		await api.sendTypingEvent(trimmedThreadId, type);
	});
}
'''
LISTEN_STATE = '''export async function startZaloListener(params) {
	const state = getZaloSessionState%(SUF)s();
	const { activeListeners } = state;
	const profile = params.profile ?? "default";
	state.apiByProfile.set(profile, params.api);
	activeListeners.set(profile, { accountId: "a", connected: params.connected ?? true });
	return { stop() {} };
}
'''
LISTEN_DESTR = '''export async function startZaloListener(params) {
	const { activeListeners, apiByProfile } = getZaloSessionState%(SUF)s();
	const profile = params.profile ?? "default";
	apiByProfile.set(profile, params.api);
	activeListeners.set(profile, { accountId: "a", connected: params.connected ?? true });
	return { stop() {} };
}
'''
TAIL = 'export { sendZaloTypingEvent };\n'
def w(name, text): open(os.path.join(out, name), "w").write(text)
def fill(t, **kw):
    d = dict(SUF="", NORM=NORM_FN, PNORM="normalizeZalouserCredentialProfile(profileInput)", EXP=""); d.update(kw); return t % d
# affected variants (behavioural tests apply)
w("v1_std.mjs", fill(HEAD + TYPING_STD + LISTEN_STATE + TAIL))
w("v2_alias_destructured.mjs", fill(HEAD + TYPING_STD + LISTEN_DESTR + TAIL, SUF="$1"))
w("v3_nonorm_exported.mjs", fill(HEAD + TYPING_STD + LISTEN_STATE.replace("export async", "async") + TAIL.replace("{ sendZaloTypingEvent }", "{ startZaloListener }") + "export { sendZaloTypingEvent };\n",
   NORM="", PNORM='String(profileInput ?? "").trim().toLowerCase() || "default"'))
# non-patch variants
w("n1_not_affected.mjs", 'const apiByProfile = new Map();\n' + (TYPING_STD % dict(EXP="")) + "async function withZaloApi(p, op){ return op(apiByProfile.get(p)); }\n")
w("n2_fixed_upstream.mjs", fill(HEAD + '''async function sendZaloTypingEvent(threadId, options = {}) {
	const api = getConnectedZalouserApi(options.profile);
	if (!api) return;
	const type = options.isGroup ? ThreadType.Group : ThreadType.User;
	await api.sendTypingEvent(threadId, type);
}
function getConnectedZalouserApi(p) { return getZaloSessionState().apiByProfile.get(p) ?? null; }
''' + LISTEN_STATE + TAIL))
# stop variants
w("s1_duplicate_def.mjs", fill(HEAD + TYPING_STD + TYPING_STD + LISTEN_STATE + TAIL))
w("s2_no_listener.mjs", fill(HEAD + TYPING_STD + TAIL))
w("s3_no_type_line.mjs", fill(HEAD + TYPING_STD.replace("const type = options.isGroup ? ThreadType.Group : ThreadType.User;", "") + LISTEN_STATE + TAIL))
w("s4_listener_no_state.mjs", fill(HEAD + TYPING_STD + 'export async function startZaloListener(params) { return { stop() {} }; }\n' + TAIL))
