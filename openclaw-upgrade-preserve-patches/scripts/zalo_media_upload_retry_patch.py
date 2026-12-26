#!/usr/bin/env python3
"""Vá plugin zalouser: tự thử lại khi upload media (video/ảnh/file) lên Zalo bị lỗi mạng tạm thời.

Bối cảnh (anhlaptrinhthu, 2026-12-26):
- Demo_Bac 19:35 ICT: gửi MP4 lỗi "fetch failed | Connect Timeout Error (attempted addresses:
  42.119.138.22:443, 14.225.216.133:443, timeout: 10000ms) | UND_ERR_CONNECT_TIMEOUT".
- Demo_Rrr 21:17 ICT: gửi MP4 lỗi "fetch failed | other side closed | UND_ERR_SOCKET".
- Cả hai lần, lần gửi lại của bot bị chặn "Stable delivery intent is already queued", rồi hàng đợi
  delivery-recovery từ chối phát lại ("unknown_after_send; refusing blind replay") vì media không
  được tự phát lại khi chưa rõ đã gửi hay chưa. Kết quả: video không tới nhóm.

Cách vá: trong hàm fetch dùng chung của zalouser (fetchWithZaloSendContext, file zalo-js-*.mjs),
CHỈ với request POST upload file lên Zalo (/api/group|message/asyncfile/upload hoặc
photo_original/upload):
- dùng dispatcher undici riêng với connect timeout 30 s (mặc định 10 s), chỉ IPv4;
- nếu lỗi mạng xảy ra TRƯỚC khi có response (connect timeout, other side closed, ECONNRESET,
  ETIMEDOUT, EAI_AGAIN...) thì thử lại tối đa 3 lần, chờ 2 s rồi 3 s.
Upload chỉ đưa file lên kho file của Zalo, tin nhắn chỉ được tạo ở request sau
(/asyncfile/msg, /photo_original/send). Bản vá KHÔNG thử lại các request tạo tin nhắn đó,
nên không thể gây gửi trùng tin/video. Các request khác giữ nguyên hành vi cũ.

Dùng (chạy bên trong member):
    python3 zalo_media_upload_retry_patch.py --check
    python3 zalo_media_upload_retry_patch.py --apply
    python3 zalo_media_upload_retry_patch.py --rollback
Backup nằm ở /root/_Backups/anhlaptrinhthu-zalo-media-timeout-20261226/.
Không restart gateway. Cần restart gateway (khi chủ đồng ý) thì bản vá mới có hiệu lực.
"""
import argparse
import glob
import hashlib
import os
import shutil
import subprocess
import sys
import time

MARKER = "/* zalo-media-upload-retry v1 */"
BACKUP_DIR = "/root/_Backups/anhlaptrinhthu-zalo-media-timeout-20261226"
BACKUP_NAME = "zalo-js-before-media-upload-retry.mjs"

ANCHOR = """const fetchWithZaloSendContext = async (input, init) => {
	const effect = captureEffectAuthority();
	const fetchImpl = resolveFetch();
	if (!fetchImpl) throw new Error("fetch is not available");
	const context = sendContext.getStore();
	if (context) {
		assertCurrent(context);
		if (context.onPlatformSendDispatch) {
			const method = init?.method ?? (input instanceof Request ? input.method : "GET");
			const url = new URL(input instanceof Request ? input.url : input);
			if (method === "POST" && MESSAGE_REQUEST_PATH.test(url.pathname)) await context.onPlatformSendDispatch();
		}
	}
	return effect.initiate(() => {
		if (context) assertCurrent(context);
		return fetchImpl(input, init);
	});
};"""

PATCHED = """/* zalo-media-upload-retry v1 */
const ZALO_UPLOAD_REQUEST_PATH = /^\\/api\\/(?:message|group)\\/(?:asyncfile|photo_original)\\/upload$/u;
const ZALO_UPLOAD_RETRY_CODES = new Set(["UND_ERR_CONNECT_TIMEOUT", "UND_ERR_SOCKET", "UND_ERR_CONNECT", "ECONNRESET", "ECONNREFUSED", "ETIMEDOUT", "EAI_AGAIN", "EPIPE", "ENETUNREACH", "EHOSTUNREACH", "UND_ERR_DNS_RESOLVE_FAILED"]);
const ZALO_UPLOAD_MAX_ATTEMPTS = 3;
const ZALO_UPLOAD_BACKOFF_MS = [2000, 3000];
const ZALO_UPLOAD_CONNECT_TIMEOUT_MS = 30000;
let zaloUploadDispatcher;
function isZaloUploadRequest(input, init) {
	try {
		if (typeof Request !== "undefined" && input instanceof Request) return false;
		const method = String(init?.method ?? "GET").toUpperCase();
		if (method !== "POST") return false;
		const body = init?.body;
		if (body != null && typeof body === "object" && typeof body.pipe === "function") return false;
		const url = new URL(typeof input === "string" ? input : input instanceof URL ? input.href : String(input));
		if (url.protocol !== "https:") return false;
		if (!(url.hostname === "zalo.me" || url.hostname.endsWith(".zalo.me"))) return false;
		return ZALO_UPLOAD_REQUEST_PATH.test(url.pathname);
	} catch {
		return false;
	}
}
function getZaloUploadDispatcher() {
	if (zaloUploadDispatcher !== undefined) return zaloUploadDispatcher;
	zaloUploadDispatcher = null;
	try {
		const key = Object.getOwnPropertySymbols(globalThis).find((s) => String(s) === "Symbol(undici.globalDispatcher.1)") ?? Object.getOwnPropertySymbols(globalThis).find((s) => String(s).includes("undici.globalDispatcher"));
		const current = key ? globalThis[key] : null;
		const AgentClass = current?.constructor;
		if (typeof AgentClass === "function" && AgentClass.name === "Agent") zaloUploadDispatcher = new AgentClass({
			connect: {
				timeout: ZALO_UPLOAD_CONNECT_TIMEOUT_MS,
				family: 4
			}
		});
	} catch {
		zaloUploadDispatcher = null;
	}
	return zaloUploadDispatcher;
}
function isRetryableZaloUploadError(error) {
	const seen = new Set();
	const stack = [error];
	let transient = false;
	while (stack.length) {
		const e = stack.pop();
		if (!e || typeof e !== "object" || seen.has(e)) continue;
		seen.add(e);
		const code = typeof e.code === "string" ? e.code.toUpperCase() : "";
		const name = typeof e.name === "string" ? e.name : "";
		if (name === "AbortError" || name === "TimeoutError" || code === "ABORT_ERR" || code === "UND_ERR_ABORTED") return false;
		if (ZALO_UPLOAD_RETRY_CODES.has(code)) transient = true;
		const msg = typeof e.message === "string" ? e.message : "";
		if (/Connect Timeout|other side closed|socket hang up|ECONNRESET|ETIMEDOUT/i.test(msg)) transient = true;
		if (e.cause) stack.push(e.cause);
		if (Array.isArray(e.errors)) stack.push(...e.errors);
	}
	return transient;
}
function zaloUploadSleep(ms) {
	return new Promise((resolve) => setTimeout(resolve, ms));
}
async function fetchZaloUploadWithRetry(fetchImpl, input, init, context) {
	let uploadInit = init;
	const dispatcher = getZaloUploadDispatcher();
	if (dispatcher && !(init && init.dispatcher)) uploadInit = {
		...(init ?? {}),
		dispatcher
	};
	let lastError;
	for (let attempt = 1; attempt <= ZALO_UPLOAD_MAX_ATTEMPTS; attempt++) {
		try {
			return await fetchImpl(input, uploadInit);
		} catch (error) {
			lastError = error;
			if (uploadInit && uploadInit !== init && attempt === 1 && error?.cause?.code === "UND_ERR_INVALID_ARG") {
				uploadInit = init;
				attempt--;
				continue;
			}
			if (attempt >= ZALO_UPLOAD_MAX_ATTEMPTS || !isRetryableZaloUploadError(error)) break;
			if (context && !context.active) break;
			if (init?.signal?.aborted) break;
			const wait = ZALO_UPLOAD_BACKOFF_MS[Math.min(attempt - 1, ZALO_UPLOAD_BACKOFF_MS.length - 1)];
			let host = "";
			try {
				host = new URL(String(input)).hostname;
			} catch {}
			console.warn("[zalouser-media-upload-retry] upload attempt " + attempt + "/" + ZALO_UPLOAD_MAX_ATTEMPTS + " failed (" + (error?.cause?.code ?? error?.code ?? error?.message ?? "unknown") + ") host=" + host + "; retrying in " + wait + "ms");
			await zaloUploadSleep(wait);
		}
	}
	throw lastError;
}
const fetchWithZaloSendContext = async (input, init) => {
	const effect = captureEffectAuthority();
	const fetchImpl = resolveFetch();
	if (!fetchImpl) throw new Error("fetch is not available");
	const context = sendContext.getStore();
	if (context) {
		assertCurrent(context);
		if (context.onPlatformSendDispatch) {
			const method = init?.method ?? (input instanceof Request ? input.method : "GET");
			const url = new URL(input instanceof Request ? input.url : input);
			if (method === "POST" && MESSAGE_REQUEST_PATH.test(url.pathname)) await context.onPlatformSendDispatch();
		}
	}
	return effect.initiate(() => {
		if (context) assertCurrent(context);
		if (isZaloUploadRequest(input, init)) return fetchZaloUploadWithRetry(fetchImpl, input, init, context);
		return fetchImpl(input, init);
	});
};"""


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        h.update(f.read())
    return h.hexdigest()


def find_targets(home):
    roots = glob.glob(os.path.join(home, ".openclaw", "npm", "projects", "openclaw-zalouser-*", "node_modules", "@openclaw", "zalouser"))
    roots += glob.glob(os.path.join(home, ".openclaw", "extensions", "zalouser*"))
    roots = [r for r in roots if ".openclaw-install-backups" not in r]
    hits = []
    for root in roots:
        for dp, dn, fn in os.walk(root):
            dn[:] = [d for d in dn if d != "node_modules"]
            for f in fn:
                if not f.endswith((".mjs", ".js")) or ".bak" in f:
                    continue
                p = os.path.join(dp, f)
                try:
                    t = open(p, encoding="utf-8").read()
                except Exception:
                    continue
                if "const fetchWithZaloSendContext = async" in t and "MESSAGE_REQUEST_PATH" in t:
                    hits.append(p)
    return hits


def node_check(path):
    r = subprocess.run(["node", "--check", path], capture_output=True, text=True)
    return r.returncode == 0, (r.stderr or r.stdout).strip()


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--rollback", action="store_true")
    ap.add_argument("--home", default="/root")
    ap.add_argument("--backup-dir", default=BACKUP_DIR)
    a = ap.parse_args()

    targets = find_targets(a.home)
    if len(targets) != 1:
        print("STOP: tìm thấy %d file chứa fetchWithZaloSendContext: %s" % (len(targets), targets))
        return 2
    target = targets[0]
    text = open(target, encoding="utf-8").read()
    patched = MARKER in text
    backup = os.path.join(a.backup_dir, BACKUP_NAME)
    print("target:", target)
    print("sha256:", sha(target))

    if a.check:
        if patched:
            ok, msg = node_check(target)
            print("STATUS: PATCHED" if ok else "STATUS: PATCHED-BUT-SYNTAX-ERROR " + msg)
            return 0 if ok else 2
        n = text.count(ANCHOR)
        print("anchor occurrences:", n)
        print("STATUS: NOT-PATCHED" + (" (WOULD-PATCH)" if n == 1 else " (STOP: anchor không khớp)"))
        return 0 if n == 1 else 2

    if a.rollback:
        if not os.path.exists(backup):
            print("STOP: không có backup", backup)
            return 2
        if not patched:
            print("STATUS: NOT-PATCHED (không cần rollback)")
            return 0
        shutil.copy2(backup, target)
        ok, msg = node_check(target)
        print("STATUS: ROLLED-BACK" if ok and MARKER not in open(target, encoding="utf-8").read() else "STATUS: ROLLBACK-PROBLEM " + msg)
        print("sha256:", sha(target))
        return 0

    # apply
    if patched:
        ok, msg = node_check(target)
        print("STATUS: ALREADY" if ok else "STATUS: PATCHED-BUT-SYNTAX-ERROR " + msg)
        return 0 if ok else 2
    if text.count(ANCHOR) != 1:
        print("STOP: anchor fetchWithZaloSendContext không khớp đúng 1 lần (%d). Không sửa." % text.count(ANCHOR))
        return 2
    os.makedirs(a.backup_dir, exist_ok=True)
    if not os.path.exists(backup):
        shutil.copy2(target, backup)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    shutil.copy2(target, os.path.join(a.backup_dir, "zalo-js-before-apply-%s.mjs" % stamp))
    print("backup:", backup, sha(backup))
    new = text.replace(ANCHOR, PATCHED, 1)
    tmp = target + ".tmp-media-upload-retry.mjs"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(new)
    shutil.copymode(target, tmp)
    ok, msg = node_check(tmp)
    if not ok:
        os.remove(tmp)
        print("STOP: node --check lỗi, không thay file:", msg)
        return 2
    os.replace(tmp, target)
    ok, msg = node_check(target)
    if not ok or MARKER not in open(target, encoding="utf-8").read():
        shutil.copy2(backup, target)
        print("STOP: kiểm tra sau khi ghi lỗi, đã khôi phục backup:", msg)
        return 2
    print("node --check: OK")
    print("sha256:", sha(target))
    print("STATUS: PATCHED (chưa restart gateway)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
