MARK = "/* zalo-typing-fix-20261127 */"
old_typing = """async function sendZaloTypingEvent(threadId, options = {}) {
	const trimmedThreadId = threadId.trim();
	if (!trimmedThreadId) throw new Error("No threadId provided");
	await withZaloApi(options.profile, async (api) => {
		const type = options.isGroup ? ThreadType.Group : ThreadType.User;
		await api.sendTypingEvent(trimmedThreadId, type);
	});
}"""
new_typing = MARK + """
let __zaloTypingScopedState = null;
function __zaloTypingLiveApi(profile) {
	let api = getConnectedZalouserApi(profile);
	if (api) return api;
	const st = __zaloTypingScopedState;
	if (st && st.activeListeners.get(profile)?.connected) api = st.apiByProfile.get(profile) ?? null;
	return api;
}
async function sendZaloTypingEvent(threadId, options = {}) {
	const trimmedThreadId = threadId.trim();
	if (!trimmedThreadId) throw new Error("No threadId provided");
	const profile = normalizeZalouserCredentialProfile(options.profile);
	const api = __zaloTypingLiveApi(profile);
	if (!api || typeof api.sendTypingEvent !== "function") return;
	const type = options.isGroup ? ThreadType.Group : ThreadType.User;
	await api.sendTypingEvent(trimmedThreadId, type);
}"""
old_listen = """	const state = getZaloSessionState();
	const { activeListeners } = state;
	const profile = normalizeZalouserCredentialProfile(params.profile);
	const api = await withZaloApi(profile, async (apiLocal) => apiLocal);"""
new_listen = """	const state = getZaloSessionState();
	__zaloTypingScopedState = state;
	const { activeListeners } = state;
	const profile = normalizeZalouserCredentialProfile(params.profile);
	const api = await withZaloApi(profile, async (apiLocal) => apiLocal);"""

import glob
def targets(argv):
    fs = argv or glob.glob("/root/.openclaw/npm/projects/openclaw-zalouser-*/node_modules/@openclaw/zalouser/dist/.setup/zalo-js-*.mjs")
    return [f for f in fs if ".bak" not in f]
