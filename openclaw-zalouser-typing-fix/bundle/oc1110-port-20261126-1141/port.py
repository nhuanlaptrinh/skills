#!/usr/bin/env python3
"""Port anhlaptrinhthu Zalo customizations onto @openclaw/zalouser 2026.11.10.
Usage: port.py <pristine-package-dir> <out-package-dir>
Exact-anchor replacements only; aborts on any missing/ambiguous anchor."""
import sys, shutil, json, re
from pathlib import Path
src, out = Path(sys.argv[1]), Path(sys.argv[2])
GUARD = "/root/.openclaw/tools/zalo-text-delivery-guard/guard.mjs"
TPATCH = Path(sys.argv[3])  # tools patch (api.js body extracted)
S = "dist/.setup/"
F = {"send": S+"send-pZM09l4B.mjs", "monitor": S+"monitor-CgiEZlTh.mjs", "low": S+"zalo-js-CarmVXWA.mjs",
     "channel": S+"channel-B4uMhrLj.mjs", "index": "dist/index.js", "api": "dist/api.js", "manifest": "openclaw.plugin.json"}
code = {k: (src/v).read_text() for k, v in F.items()}
def rep(k, old, new):
    c = code[k].count(old)
    if c != 1: raise SystemExit(f"anchor {k}: count={c}: {old[:80]!r}")
    code[k] = code[k].replace(old, new, 1)

# ---------- low-level zalo-js ----------
rep("low", 'import { randomUUID } from "node:crypto";\n', 'import { randomUUID } from "node:crypto";\n' + f'import {{ numericErrorCode }} from {json.dumps(GUARD)};\n')
# mention entity support (reply-mention skill, 2026.11.3 patch ported)
rep("low", """		const textStyles = sliceTextStyles(options.textStyles, 0, payloadText.length);
		if (media?.kind === "audio") {
			if (payloadText) {
				textMessageId = extractSendMessageId(await api.sendMessage(textStyles ? {
					msg: payloadText,
					styles: textStyles
				} : payloadText, trimmedThreadId, type));""", """		const textStyles = sliceTextStyles(options.textStyles, 0, payloadText.length);
		const mentions = options.isGroup && Array.isArray(options.mentions) ? options.mentions : void 0;
		if (media?.kind === "audio") {
			if (payloadText) {
				textMessageId = extractSendMessageId(await api.sendMessage(textStyles || mentions ? {
					msg: payloadText,
					...textStyles ? { styles: textStyles } : {},
					...mentions ? { mentions } : {}
				} : payloadText, trimmedThreadId, type));""")
rep("low", """		const messageId = extractSendMessageId(await api.sendMessage(media ? {
			msg: payloadText,
			...textStyles ? { styles: textStyles } : {},
			attachments
		} : textStyles ? {
			msg: payloadText,
			styles: textStyles
		} : payloadText, trimmedThreadId, type));""", """		const messageId = extractSendMessageId(await api.sendMessage(media ? {
			msg: payloadText,
			...textStyles ? { styles: textStyles } : {},
			...mentions ? { mentions } : {},
			attachments
		} : textStyles || mentions ? {
			msg: payloadText,
			...textStyles ? { styles: textStyles } : {},
			...mentions ? { mentions } : {}
		} : payloadText, trimmedThreadId, type));""")
# text-delivery-guard: keep numeric API error code/kind on the thrown error (2026.11.x throws instead of returning ok:false)
rep("low", """	} catch (error) {
		throw toStringifiedError(formatErrorMessage(error) || "Failed to send Zalouser message");
	}""", """	} catch (error) {
		const sendError = toStringifiedError(formatErrorMessage(error) || "Failed to send Zalouser message");
		try {
			const zaloErrorCode = numericErrorCode(error?.code);
			sendError.zaloErrorCode = zaloErrorCode;
			sendError.zaloErrorKind = (error?.name === "ZcaApiError" || error?.name === "ZaloApiError") && zaloErrorCode !== null && zaloErrorCode !== 0 ? "api_rejected" : "unknown";
		} catch {}
		throw sendError;
	}""")
rep("low", "const LISTENER_WATCHDOG_MAX_GAP_MS = 35e3;", "const LISTENER_WATCHDOG_MAX_GAP_MS = 180e3;")
# connected-listener accessor for custom tools (ported from local-1106 patch; state now via getZaloSessionState)
rep("low", """	let stopped = false;
	let lastWatchdogTickAt = Date.now();
	const onConnected = () => clearTimeout(connectTimer);""", """	let stopped = false;
	let connected = false;
	let lastWatchdogTickAt = Date.now();
	const onConnected = () => {
		connected = true;
		clearTimeout(connectTimer);
	};""")
rep("low", """	activeListeners.set(profile, {
		accountId: params.accountId,
		stop: cleanup
	});""", """	activeListeners.set(profile, {
		accountId: params.accountId,
		get connected() {
			return connected;
		},
		stop: cleanup
	});""")
rep("low", "async function startZaloListener(params) {", """function getConnectedZalouserApi(profileInput) {
	const { activeListeners, apiByProfile } = getZaloSessionState();
	const profile = normalizeZalouserCredentialProfile(profileInput);
	if (!activeListeners.get(profile)?.connected) return null;
	return apiByProfile.get(profile) ?? null;
}
async function startZaloListener(params) {""")
m = re.search(r"\nexport \{ ([^\n]*) \};\n?$", code["low"])
if not m: raise SystemExit("low export")
code["low"] = code["low"][:m.start()] + "\nexport { " + m.group(1) + ", getConnectedZalouserApi };\n"

# ---------- send ----------
rep("send", 'import { randomUUID } from "node:crypto";\n', 'import { randomUUID } from "node:crypto";\n'
    + f'import {{ sendGuardedText, numericErrorCode }} from {json.dumps(GUARD)};\n'
    + 'import { createMessageReceiptFromOutboundResults } from "openclaw/plugin-sdk/channel-outbound";\n')
rep("send", "const ZALO_TEXT_LIMIT = 2e3;\n", '''const ZALO_TEXT_LIMIT = 2e3;
function preparePlainZalouserText(input) {
	return renderMarkdownWithAttributedRanges(parseSharedIR(input), {
		styleMap: {},
		renderLink: (link, label) => link.href === label ? "" : ` (${link.href})`,
		trimEnd: false
	}).text;
}
function resolveZalouserMentionLabel(target, limit) {
	if (typeof target?.id !== "string" || !/^\\d+$/.test(target.id) || typeof target.name !== "string") return "";
	const name = target.name.replace(/[\\x00-\\x1f\\x7f]/g, " ").replace(/\\s+/g, " ").trim().replace(/^@+/, "");
	let label = "";
	for (const character of Array.from(name).slice(0, 80)) {
		if (label.length + character.length > limit - 3) break;
		label += character;
	}
	return label;
}
''')
anchor = "\tconst { onDeliveryResult, ...transportOptions } = options;\n"
rep("send", anchor, anchor + '''	if (!transportOptions.mediaUrl && typeof text === "string" && text.length > 0) {
		const { mentionTarget, ...guardOptions } = transportOptions;
		let guardedText = guardOptions.textMode === "markdown" ? preparePlainZalouserText(text) : text;
		let guardedMention;
		const mentionLabel = guardOptions.isGroup ? resolveZalouserMentionLabel(mentionTarget, 1e3) : "";
		if (mentionLabel && guardedText) {
			const mentionText = `@${mentionLabel}`;
			guardedText = `${mentionText} ${guardedText}`;
			guardedMention = { uid: mentionTarget.id, text: mentionText };
		}
		if (guardedText) {
			let mentionDelivered = false;
			return sendGuardedText({
				threadId,
				text: guardedText,
				options: guardOptions,
				send: async (partThreadId, partText, partOptions) => {
					let mentions;
					if (guardedMention && !mentionDelivered) {
						const pos = partText.indexOf(guardedMention.text);
						if (pos >= 0) mentions = [{ uid: guardedMention.uid, pos, len: guardedMention.text.length }];
					}
					try {
						const result = await sendZaloTextMessage(partThreadId, partText, { ...partOptions, mentions });
						if (mentions) mentionDelivered = true;
						return { ok: true, ...result };
					} catch (error) {
						return {
							ok: false,
							error: String(error?.message ?? error),
							errorCode: numericErrorCode(error?.zaloErrorCode),
							errorKind: error?.zaloErrorKind === "api_rejected" ? "api_rejected" : "unknown"
						};
					}
				},
				onDeliveryResult,
				createReceipt: ({ threadId: receiptThreadId, kind, platformMessageIds }) => createMessageReceiptFromOutboundResults({
					results: platformMessageIds.map((messageId) => ({ channel: "zalouser", messageId, conversationId: receiptThreadId })),
					threadId: receiptThreadId,
					kind
				}),
				createPartialError: (error, details) => createChannelPartialDeliveryError(error, createAcceptedChannelDeliveryResult({
					results: [{ receipt: details.receipt }],
					kind: "text"
				}))
			});
		}
	}
''')
# native (media) path: keep mention on first chunk as in 2026.11.3 patch
rep("send", """	const prepared = transportOptions.textMode === "markdown" ? parseZalouserTextStyles(text) : {
		text,
		styles: transportOptions.textStyles
	};
	const textChunkLimit = transportOptions.textChunkLimit ?? ZALO_TEXT_LIMIT;
	const chunkText = prepared.text;""", """	let prepared = transportOptions.textMode === "markdown" ? parseZalouserTextStyles(text) : {
		text,
		styles: transportOptions.textStyles
	};
	const textChunkLimit = transportOptions.textChunkLimit ?? ZALO_TEXT_LIMIT;
	let mentions;
	const mediaMentionLabel = transportOptions.isGroup && prepared.text ? resolveZalouserMentionLabel(transportOptions.mentionTarget, textChunkLimit) : "";
	if (mediaMentionLabel) {
		const mentionText = `@${mediaMentionLabel}`;
		const prefix = `${mentionText} `;
		prepared = {
			text: prefix + prepared.text,
			styles: prepared.styles?.map((style) => ({ ...style, start: style.start + prefix.length }))
		};
		mentions = [{ uid: transportOptions.mentionTarget.id, pos: 0, len: mentionText.length }];
	}
	const chunkText = prepared.text;""")
rep("send", """			const chunkOptions = index === 0 ? {
				...transportOptions,
				textStyles: chunk.styles
			} : {
				...transportOptions,
				caption: void 0,""", """			const chunkOptions = index === 0 ? {
				...transportOptions,
				mentions: mentions && (chunk.text.length >= mentions[0].len) ? mentions : void 0,
				textStyles: chunk.styles
			} : {
				...transportOptions,
				mentions: void 0,
				caption: void 0,""")

# ---------- monitor ----------
rep("monitor", "", "") if False else None
code["monitor"] = f'import {{ getTextDeliveryContext }} from {json.dumps(GUARD)};\n' + code["monitor"]
a = "\t\t\tconst normalizedTo = isGroup ? `zalouser:group:${chatId}` : `zalouser:${chatId}`;\n"
rep("monitor", a, a + "\t\t\tconst textDeliveryContext = getTextDeliveryContext(chatId, { profile: account.profile, isGroup });\n")
rep("monitor", """					body: combinedBody,
					bodyForAgent,
					rawBody,""", """					body: combinedBody,
					bodyForAgent: textDeliveryContext ? `${bodyForAgent}\\n\\n${textDeliveryContext}` : bodyForAgent,
					rawBody,""")
rep("monitor", "\t\t\t\t\tdurable: () => ({ to: normalizedTo }),", """					durable: () => ({
						to: normalizedTo,
						...isGroup ? { identity: { zalouserReplyMention: { id: senderId, name: senderName, threadId: chatId, accountId: account.accountId } } } : {}
					}),""")
rep("monitor", """							await sendMessageZalouser(chatId, text, {
								profile,
								mediaMaxBytes,""", """							await sendMessageZalouser(chatId, text, {
								profile,
								...isGroup ? { mentionTarget: { id: senderId, name: senderName } } : {},
								mediaMaxBytes,""")

# ---------- channel (durable adapter) ----------
rep("channel", "mediaReadFile, signal, assertDirectAdapterHandoff, onPlatformSendDispatch, onDeliveryResult }) {\n\tconst { sendMessageZalouser } = await loadZalouserChannelRuntime();",
    "mediaReadFile, signal, assertDirectAdapterHandoff, onPlatformSendDispatch, onDeliveryResult, identity }) {\n\tconst { sendMessageZalouser } = await loadZalouserChannelRuntime();")
rep("channel", """	const target = parseZalouserOutboundTarget(to);
	return await sendMessageZalouser(target.threadId, text, {
		profile: account.profile,
		signal,""", """	const target = parseZalouserOutboundTarget(to);
	const mention = identity?.zalouserReplyMention;
	return await sendMessageZalouser(target.threadId, text, {
		profile: account.profile,
		...target.isGroup && mention?.threadId === target.threadId && mention.accountId === account.accountId ? { mentionTarget: { id: mention.id, name: mention.name } } : {},
		signal,""")

# ---------- custom tools (index/api/manifest) ----------
rep("index", """function createZalouserTool(context) {
	return loadBundledEntryExportSync(import.meta.url, {
		specifier: "./api.js",
		exportName: "createZalouserTool"
	})(context);
}
""", """function createZalouserTool(context) {
	return loadBundledEntryExportSync(import.meta.url, {
		specifier: "./api.js",
		exportName: "createZalouserTool"
	})(context);
}
function createZalouserFindUserByPhoneTool(context) {
	return loadBundledEntryExportSync(import.meta.url, {
		specifier: "./api.js",
		exportName: "createZalouserFindUserByPhoneTool"
	})(context);
}
function createZalouserGetGroupMembersTool(context) {
	return loadBundledEntryExportSync(import.meta.url, {
		specifier: "./api.js",
		exportName: "createZalouserGetGroupMembersTool"
	})(context);
}
""")
rep("index", """		api.registerTool((ctx) => createZalouserTool(ctx), { name: "zalouser" });
""", """		api.registerTool((ctx) => createZalouserTool(ctx), { name: "zalouser" });
		api.registerTool({
			contextVersion: 2,
			create: (ctx) => createZalouserFindUserByPhoneTool(ctx)
		}, { name: "zalouser_find_user_by_phone" });
		api.registerTool({
			contextVersion: 2,
			create: (ctx) => createZalouserGetGroupMembersTool(ctx)
		}, { name: "zalouser_get_group_members" });
""")
lines = TPATCH.read_text().split("\n")
start = next(i for i, l in enumerate(lines) if l.startswith("@@ -129,6 +129,342 @@"))
end = next(i for i, l in enumerate(lines) if l.startswith("@@ -139,4 +475,4 @@"))
body = [l[1:] for l in lines[start+1:end] if l.startswith("+")]
toolcode = "\n".join(body) + "\n"
rep("api", 'import { h as sendZaloLink, i as listZaloFriendsMatching, n as getZaloUserInfo, s as listZaloGroupsMatching, t as checkZaloAuthenticated } from "./.setup/zalo-js-CarmVXWA.mjs";',
    'import { getConnectedZalouserApi, h as sendZaloLink, i as listZaloFriendsMatching, n as getZaloUserInfo, s as listZaloGroupsMatching, t as checkZaloAuthenticated } from "./.setup/zalo-js-CarmVXWA.mjs";')
rep("api", "function createZalouserTool(context) {", toolcode + "function createZalouserTool(context) {")
rep("api", "export { collectZalouserSecurityAuditFindings, createZalouserSetupWizardProxy, createZalouserTool,",
    "export { collectZalouserSecurityAuditFindings, createZalouserSetupWizardProxy, createZalouserFindUserByPhoneTool, createZalouserGetGroupMembersTool, createZalouserTool,")
rep("manifest", '''    "tools": [
      "zalouser"
    ]''', '''    "tools": [
      "zalouser",
      "zalouser_find_user_by_phone",
      "zalouser_get_group_members"
    ]''')
for k, v in F.items():
    (out/v).write_text(code[k])
print("ported", len(F), "files")
