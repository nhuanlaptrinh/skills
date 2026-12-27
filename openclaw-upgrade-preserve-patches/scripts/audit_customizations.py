#!/usr/bin/env python3
"""Kiểm kê (CHỈ ĐỌC) các tùy biến của một member OpenClaw trước/sau khi nâng cấp.

Chạy TRÊN member (trong container hoặc trên host nếu OpenClaw chạy trực tiếp):
    python3 audit_customizations.py --home /root --snapshot /root/_upgrade-audit/pre.json
    python3 audit_customizations.py --home /root --compare  /root/_upgrade-audit/pre.json

- Không ghi vào cấu hình, code hay dữ liệu của OpenClaw (chỉ ghi file snapshot nếu được chỉ định).
- Không in secret: giá trị apiKey/token/... luôn được thay bằng "<redacted>".
- Tìm code theo NỘI DUNG (marker, import, chuỗi neo), không theo tên file có hash hay số phiên bản.
Mã thoát khi --compare: 0 = không mất gì; 3 = có mục bị mất/đổi so với snapshot.
Mã thoát khi --expect-*-model: 4 = model primary lệch giá trị kỳ vọng.
Kiểm tra thêm lệnh `python` (mục python_command): báo OK nếu `python` chạy được và là Python 3,
nếu thiếu/hỏng thì gợi ý scripts/ensure_python_symlink.py --apply. Chỉ báo, không tự sửa.
Model mặc định là lựa chọn của chủ, script KHÔNG có kỳ vọng gắn cứng; snapshot trước nâng cấp là chuẩn.
Kiểm tra thêm bản vá message_output_param (lỗi `output must be "file" and is supported only for read and
channel-list.` của công cụ message, OpenClaw 2026.12.12/2026.12.13) và tools_by_sender_wildcard
(agents.entries.*.tools.toolsBySender["*"] có deny chặn lượt hoàn tất tác vụ nền hay không). Chỉ báo, không tự sửa.
Riêng anhlaptrinhthu từ 2026-12-17: kỳ vọng defaults + main primary = token-codex/codex.
"""
import argparse, glob, hashlib, json, os, re, shutil, subprocess, sys, time

SECRET_KEY = re.compile(r"(key|token|secret|password|passwd|cookie|imei|credential|auth)", re.I)
GUARD_IMPORT = "tools/zalo-text-delivery-guard/guard.mjs"
TYPING_MARKERS = ("zalouser-typing-fix v2", "zalo-typing-fix-20261127")
EXTRA_MEDIA_HOSTS = ("*.zadn.vn", "*.mdchat.me")
MEDIA_UPLOAD_RETRY_MARKER = "zalo-media-upload-retry v1"
AGENTS_MARKERS = [
    "reliable-media-delivery:start", "uncertain-text-delivery:start", "zalo-file-delivery-order:start",
    "zalo-buffer-file-send:start", "zalo-group-session-finder-fallback:start", "telegram-zalo-owner-login:start",
    "zalo-phone-lookup-wait-continue:start", "BEGIN openclaw-context-handoff", "BEGIN openclaw-anti-stall",
    "zalo-dm-group-member:start",
]


def run(cmd, timeout=60, env=None):
    try:
        p = subprocess.run(cmd, shell=isinstance(cmd, str), capture_output=True, text=True, timeout=timeout, env=env)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except Exception as e:  # noqa
        return 99, str(e)


def read(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read()
    except Exception:
        return None


def sha(path):
    try:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for b in iter(lambda: f.read(1 << 20), b""):
                h.update(b)
        return h.hexdigest()
    except Exception:
        return None


def redact(o, k=""):
    if isinstance(o, dict):
        return {kk: ("<redacted>" if SECRET_KEY.search(kk) and not isinstance(v, (dict, list)) else redact(v, kk)) for kk, v in o.items()}
    if isinstance(o, list):
        return [redact(v, k) for v in o]
    return o


def js_files(root):
    out = []
    for dp, dn, fn in os.walk(root):
        dn[:] = [d for d in dn if d not in ("node_modules", "control-ui") or dp.endswith("dist")]
        for f in fn:
            if f.endswith((".mjs", ".js", ".cjs")) and ".bak" not in f:
                out.append(os.path.join(dp, f))
    return out


def oc_env(home):
    env = dict(os.environ)
    env["HOME"] = home
    return env


def find_core_root(home):
    """Thư mục gói OpenClaw ĐANG chạy: ưu tiên tiến trình gateway, rồi launcher git-install, rồi npm global."""
    info = {"source": None, "root": None}
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        cmd = read(f"/proc/{pid}/cmdline") or ""
        parts = cmd.split("\0")
        if "gateway" in parts and any("openclaw" in p for p in parts):
            for p in parts:
                if p.endswith((".js", ".mjs")) and "/dist/" in p and os.path.exists(p):
                    root = p.split("/dist/")[0]
                    if os.path.exists(os.path.join(root, "package.json")):
                        info.update(source=f"gateway-process pid {pid}", root=os.path.realpath(root))
                        break
        if info["root"]:
            break
    if not info["root"]:
        gi = os.path.join(home, ".openclaw", "git-install", "openclaw")
        if os.path.exists(os.path.join(gi, "package.json")):
            info.update(source="git-install symlink", root=os.path.realpath(gi))
    if not info["root"]:
        exe = shutil.which("openclaw")
        if exe:
            real = os.path.realpath(exe)
            root = os.path.dirname(real)
            if os.path.basename(root) == "openclaw" and os.path.exists(os.path.join(root, "package.json")):
                info.update(source="which openclaw", root=root)
    return info


def find_zalouser_root(home):
    rc, out = run(["openclaw", "plugins", "inspect", "zalouser"], env=oc_env(home))
    m = re.search(r"Install path:\s*(\S+)", out)
    if m:
        p = m.group(1).replace("~", home, 1)
        if os.path.isdir(p):
            return {"source": "plugins inspect", "root": p}
    cands = glob.glob(os.path.join(home, ".openclaw", "npm", "projects", "openclaw-zalouser-*", "node_modules", "@openclaw", "zalouser"))
    cands += glob.glob(os.path.join(home, ".openclaw", "extensions", "zalouser*"))
    cands = [c for c in cands if ".openclaw-install-backups" not in c]
    if len(cands) == 1:
        return {"source": "glob (1 ứng viên)", "root": cands[0]}
    if cands:
        cands.sort(key=lambda c: os.path.getmtime(c), reverse=True)
        return {"source": f"glob ({len(cands)} ứng viên, lấy mới nhất — KIỂM TRA LẠI)", "root": cands[0], "candidates": cands}
    return {"source": None, "root": None}


def pkg_version(root):
    try:
        return json.load(open(os.path.join(root, "package.json"))).get("version")
    except Exception:
        return None


def plugin_files(zroot):
    """Các file runtime của plugin zalouser: dist/ và dist/.setup/ (bỏ node_modules con)."""
    files = []
    for sub in ("dist", os.path.join("dist", ".setup")):
        d = os.path.join(zroot, sub)
        if os.path.isdir(d):
            files += [os.path.join(d, f) for f in os.listdir(d) if f.endswith((".mjs", ".js")) and ".bak" not in f]
    return files


def find_monitor(files):
    hits = []
    for f in files:
        t = read(f) or ""
        if "hostnameAllowlist" in t and "saveRemoteMedia" in t:
            hits.append(f)
    return hits


def allowlist_hosts(text):
    m = re.search(r"hostnameAllowlist\s*:\s*\[(.*?)\]", text, re.S)
    if not m:
        return None
    return re.findall(r'"([^"]+)"', m.group(1))


def python_command_status():
    """Lệnh `python` có dùng được và là Python 3 không (chỉ đọc).

    Image member thường chỉ có `python3`; khi thiếu `python`, bot gõ `python scripts/...`
    bị lỗi `python: command not found`. Sửa bằng scripts/ensure_python_symlink.py --apply.
    """
    info = {"python": shutil.which("python"), "python3": shutil.which("python3")}
    link = "/usr/local/bin/python"
    if os.path.islink(link) and not os.path.exists(link):
        info["broken_symlink"] = os.readlink(link)
    if info["python"]:
        rc, out = run([info["python"], "-c", "import sys; print(sys.version_info[0]); print(sys.version.split()[0])"], timeout=20)
        lines = out.strip().splitlines()
        if rc == 0 and len(lines) >= 2 and lines[0].isdigit():
            info["major"] = int(lines[0])
            info["version"] = lines[1]
            info["status"] = "OK" if info["major"] == 3 else "NOT-PYTHON3"
        else:
            info["status"] = "BROKEN"
            info["detail"] = out.strip()[:200]
    elif info.get("broken_symlink"):
        info["status"] = "BROKEN-SYMLINK"
    else:
        info["status"] = "MISSING"
    info["ok"] = info["status"] == "OK"
    return info


MSG_OUTPUT_ANCHOR = 'output must be "file" and is supported only for read and channel-list.'
_MO_ID = r"[A-Za-z_$][\w$]*"
_MO_Q = r"""[`'"]"""
_MO_WS = r"\s*"


def _mo_q(name):
    return r"(?P<%s>%s)" % (name, _MO_Q)


# Cùng mẫu với scripts/message_output_param_patch.py (tên biến minify tùy ý).
MSG_OUTPUT_RE_ORIG = re.compile(
    r"const" + _MO_WS + r"(?P<b>" + _MO_ID + r")" + _MO_WS + r"=" + _MO_WS + r"(?P<l>" + _MO_ID + r")\.output" + _MO_WS + r"===" + _MO_WS
    + _mo_q("q1") + "file" + r"(?P=q1)" + _MO_WS + r";" + _MO_WS
    + r"if" + _MO_WS + r"\(" + _MO_WS + r"(?P=l)\.output" + _MO_WS + r"!==" + _MO_WS + r"void 0" + _MO_WS + r"&&" + _MO_WS + r"\(" + _MO_WS
    + r"!" + _MO_WS + r"(?P=b)" + _MO_WS + r"\|\|" + _MO_WS + r"(?P<y>" + _MO_ID + r")" + _MO_WS + r"!==" + _MO_WS + _mo_q("q2") + "read" + r"(?P=q2)"
    + _MO_WS + r"&&" + _MO_WS + r"(?P=y)" + _MO_WS + r"!==" + _MO_WS + _mo_q("q3") + "channel-list" + r"(?P=q3)" + _MO_WS + r"\)" + _MO_WS + r"\)" + _MO_WS
    + r"throw new Error" + _MO_WS + r"\(" + _MO_WS + _mo_q("q4") + re.escape(MSG_OUTPUT_ANCHOR) + r"(?P=q4)" + _MO_WS + r"\)" + _MO_WS + r";"
)
MSG_OUTPUT_RE_PATCHED = re.compile(
    r"const" + _MO_WS + r"(?P<b>" + _MO_ID + r")" + _MO_WS + r"=" + _MO_WS + r"(?P<l>" + _MO_ID + r")\.output" + _MO_WS + r"===" + _MO_WS
    + _mo_q("q1") + "file" + r"(?P=q1)" + _MO_WS + r"&&" + _MO_WS + r"\(" + _MO_WS + r"(?P<y>" + _MO_ID + r")" + _MO_WS + r"===" + _MO_WS
    + _mo_q("q2") + "read" + r"(?P=q2)" + _MO_WS + r"\|\|" + _MO_WS + r"(?P=y)" + _MO_WS + r"===" + _MO_WS + _mo_q("q3") + "channel-list" + r"(?P=q3)"
    + _MO_WS + r"\)" + _MO_WS + r";" + _MO_WS
    + r"if" + _MO_WS + r"\(" + _MO_WS + r"(?P=l)\.output" + _MO_WS + r"!==" + _MO_WS + r"void 0" + _MO_WS + r"&&" + _MO_WS
    + r"(?P=l)\.output" + _MO_WS + r"!==" + _MO_WS + _mo_q("q5") + "file" + r"(?P=q5)" + _MO_WS + r"&&" + _MO_WS + r"\(" + _MO_WS
    + r"(?P=y)" + _MO_WS + r"===" + _MO_WS + _mo_q("q6") + "read" + r"(?P=q6)" + _MO_WS + r"\|\|" + _MO_WS + r"(?P=y)" + _MO_WS + r"===" + _MO_WS
    + _mo_q("q7") + "channel-list" + r"(?P=q7)" + _MO_WS + r"\)" + _MO_WS + r"\)" + _MO_WS
    + r"throw new Error" + _MO_WS + r"\(" + _MO_WS + _mo_q("q4") + re.escape(MSG_OUTPUT_ANCHOR) + r"(?P=q4)" + _MO_WS + r"\)" + _MO_WS + r";"
)


def message_output_param_status(core_root, st):
    """Bản vá bỏ qua `output` thừa của công cụ message (chỉ đọc), tìm file theo nội dung trong dist đang chạy."""
    info = {"dist": None, "files": [], "status": "unknown"}
    if core_root:
        dist = os.path.join(core_root, "dist")
        info["dist"] = dist
        states = []
        if os.path.isdir(dist):
            for f in js_files(dist):
                if ".orig" in os.path.basename(f) or ".tmp-" in os.path.basename(f):
                    continue
                t = read(f) or ""
                if MSG_OUTPUT_ANCHOR not in t:
                    continue
                o = len(MSG_OUTPUT_RE_ORIG.findall(t))
                d = len(MSG_OUTPUT_RE_PATCHED.findall(t))
                fs = "patched" if d == 1 and o == 0 else "unpatched" if o == 1 and d == 0 else "unknown"
                states.append(fs)
                info["files"].append({"file": os.path.relpath(f, dist), "status": fs})
        if not states:
            info["status"] = "not_applicable"
        elif all(x == "patched" for x in states):
            info["status"] = "patched"
        elif any(x == "unpatched" for x in states) and not any(x == "unknown" for x in states):
            info["status"] = "unpatched"
        else:
            info["status"] = "unknown"
    logs = sorted(glob.glob(os.path.join(st, "logs", "openclaw-*.log")))[-2:]
    gw = os.path.join(st, "gateway.log")
    if os.path.isfile(gw):
        logs.append(gw)
    per, total, last = {}, 0, None
    for lf in logs:
        t = read(lf) or ""
        n = t.count("supported only for read and channel-list")
        times = re.findall(r'"date":"([^"]+)"[^\n]*supported only for read and channel-list', t)
        if not times:
            times = re.findall(r"(\d{4}-\d\d-\d\dT[\d:.]+Z?)[^\n]*supported only for read and channel-list", t)
        per[os.path.basename(lf)] = n
        total += n
        if times and (last is None or times[-1] > last):
            last = times[-1]
    info["log_occurrences"] = {"total": total, "per_file": per, "last_utc": last}
    return info


TBS_BLOCKING = ("group:runtime", "group:fs", "group:messaging", "exec", "read", "message", "process")


def _tbs_eval(scope, tools):
    if not isinstance(tools, dict) or not isinstance(tools.get("toolsBySender"), dict):
        return None
    tbs = tools["toolsBySender"]
    star = tbs.get("*")
    item = {"scope": scope, "sender_keys": len(tbs), "wildcard_present": "*" in tbs}
    if "*" not in tbs:
        item.update(status="no_wildcard", blocking_deny=[])
        return item
    if not isinstance(star, dict):
        item.update(status="unknown", blocking_deny=[])
        return item
    deny = star.get("deny")
    deny = [d for d in deny if isinstance(d, str)] if isinstance(deny, list) else ([deny] if isinstance(deny, str) else [])
    blocking = [d for d in deny if d in TBS_BLOCKING]
    item.update({
        "wildcard_deny": deny,
        "wildcard_allow": star.get("allow") if isinstance(star.get("allow"), list) else None,
        "wildcard_alsoAllow": star.get("alsoAllow") if isinstance(star.get("alsoAllow"), list) else None,
        "blocking_deny": blocking,
    })
    if blocking:
        item["status"] = "blocking"
    elif deny:
        item["status"] = "deny_other"
    else:
        item["status"] = "safe"
    return item


def tools_by_sender_wildcard_status(cfg):
    """agents.entries.*.tools.toolsBySender["*"] (và agents.defaults) có deny chặn lượt hoàn tất nền không. Chỉ in tên công cụ."""
    if not isinstance(cfg, dict):
        return {"status": "unknown", "entries": []}
    ag = cfg.get("agents") or {}
    found = []
    it = _tbs_eval("agents.defaults", ag.get("defaults", {}).get("tools") if isinstance(ag.get("defaults"), dict) else None)
    if it:
        found.append(it)
    entries = ag.get("entries") or {}
    if not entries and isinstance(ag.get("list"), list):
        entries = {a.get("id", f"#{i}"): a for i, a in enumerate(ag["list"]) if isinstance(a, dict)}
    for k, v in entries.items():
        it = _tbs_eval(f"agents.entries.{k}", (v or {}).get("tools") if isinstance(v, dict) else None)
        if it:
            found.append(it)
    it = _tbs_eval("tools", cfg.get("tools"))
    if it:
        found.append(it)
    sts = [f["status"] for f in found]
    if not found:
        status = "not_configured"
    elif "blocking" in sts:
        status = "blocking"
    elif "unknown" in sts:
        status = "unknown"
    elif "deny_other" in sts:
        status = "deny_other"
    elif "safe" in sts:
        status = "safe"
    else:
        status = "no_wildcard"
    return {"status": status, "entries": found}


def audit(home, member=None):
    st = home.rstrip("/") + "/.openclaw"
    r = {"generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "home": home, "hostname": os.uname().nodename}
    rc, out = run(["openclaw", "--version"], env=oc_env(home))
    r["openclaw_version"] = (out.strip().splitlines() or [""])[0]
    core = find_core_root(home)
    r["core"] = core
    r["core"]["package_version"] = pkg_version(core["root"]) if core["root"] else None
    # launcher: bản mới có thể chuyển sang git-install trong khi npm global vẫn là bản cũ
    launcher = os.path.join("/usr/lib/node_modules/openclaw/.openclaw-launcher")
    r["core"]["launcher"] = (read(launcher) or "").strip() or None
    npm_global = "/usr/lib/node_modules/openclaw"
    r["core"]["npm_global_version"] = pkg_version(npm_global) if os.path.isdir(npm_global) else None

    # --- core dist: file bị sửa sau khi cài / có marker lạ ---
    core_custom = []
    if core["root"]:
        dist = os.path.join(core["root"], "dist")
        base = os.path.getmtime(os.path.join(core["root"], "package.json")) if os.path.exists(os.path.join(core["root"], "package.json")) else 0
        for f in js_files(dist):
            t = read(f) or ""
            marks = [m for m in TYPING_MARKERS if m in t]
            if GUARD_IMPORT in t:
                marks.append("delivery-guard-import")
            if marks or os.path.getmtime(f) > base + 600:
                core_custom.append({"file": f, "markers": marks, "mtime": time.strftime("%F %T", time.localtime(os.path.getmtime(f)))})
    r["core_custom_files"] = core_custom

    # --- zalouser plugin ---
    z = find_zalouser_root(home)
    r["zalouser"] = z
    if z["root"]:
        z["version"] = pkg_version(z["root"])
        files = plugin_files(z["root"])
        typing = [f for f in files if any(m in (read(f) or "") for m in TYPING_MARKERS)]
        upload_retry = [f for f in files if MEDIA_UPLOAD_RETRY_MARKER in (read(f) or "")]
        guard = {}
        for f in files:
            n = (read(f) or "").count(GUARD_IMPORT)
            if n:
                guard[os.path.basename(f)] = n
        mons = find_monitor(files)
        hosts = allowlist_hosts(read(mons[0]) or "") if len(mons) == 1 else None
        bak = sorted(glob.glob(os.path.join(z["root"], "dist", "**", "*.bak*"), recursive=True))
        z.update({
            "typing_fix_files": [os.path.basename(f) for f in typing],
            "typing_fix_present": bool(typing),
            "media_upload_retry_files": [os.path.basename(f) for f in upload_retry],
            "media_upload_retry_present": bool(upload_retry),
            "delivery_guard_imports": guard,
            "delivery_guard_present": len(guard) >= 3,
            "monitor_files": [os.path.basename(f) for f in mons],
            "media_allowlist": hosts,
            "media_extra_hosts_present": {h: (hosts is not None and h in hosts) for h in EXTRA_MEDIA_HOSTS},
            "backup_files_in_plugin": [os.path.basename(b) for b in bak],
        })
    g = os.path.join(st, "tools", "zalo-text-delivery-guard")
    r["delivery_guard_tool"] = {"exists": os.path.isdir(g), "guard_sha256": sha(os.path.join(g, "guard.mjs"))}
    dep = read(os.path.join(g, "deployment.json"))
    if dep:
        try:
            d = json.loads(dep)
            r["delivery_guard_tool"]["deployment"] = {k: d.get(k) for k in ("version", "pluginVersion", "pluginSetup", "coreDist")}
        except Exception:
            pass

    # --- config ---
    cfgp = os.path.join(st, "openclaw.json")
    try:
        cfg = json.load(open(cfgp))
    except Exception as e:
        cfg = None
        r["config_error"] = str(e)
    if cfg is not None:
        ag = cfg.get("agents", {})
        entries = ag.get("entries") or {}
        if not entries and isinstance(ag.get("list"), list):
            entries = {a.get("id", f"#{i}"): a for i, a in enumerate(ag["list"])}
        provs = (cfg.get("models") or {}).get("providers") or {}
        r["config"] = {
            "sha256": sha(cfgp),
            "defaults_model": (ag.get("defaults") or {}).get("model"),
            "defaults_imageModel": (ag.get("defaults") or {}).get("imageModel"),
            "defaults_mediaModels": (ag.get("defaults") or {}).get("mediaModels"),
            "agents_models": {k: v.get("model") for k, v in entries.items()},
            "providers_models": {p: [m.get("id") for m in (v.get("models") or [])] for p, v in provs.items()},
            "providers_baseUrl": {p: v.get("baseUrl") for p, v in provs.items()},
            "zalouser_mediaMaxMb": ((cfg.get("channels") or {}).get("zalouser") or {}).get("mediaMaxMb"),
            "plugins_load_paths": ((cfg.get("plugins") or {}).get("load") or {}).get("paths"),
            "plugins_entries": sorted(((cfg.get("plugins") or {}).get("entries") or {}).keys()),
            "bindings": cfg.get("bindings"),
            "meta": cfg.get("meta"),
        }
        rc, out = run(["openclaw", "config", "validate"], env=oc_env(home))
        r["config"]["validate"] = "valid" if "Config valid" in out else out.strip().splitlines()[-1:]

    # --- workspace / AGENTS.md ---
    ws = None
    if cfg:
        ws = ((cfg.get("agents") or {}).get("defaults") or {}).get("workspace")
    ws = ws or os.path.join(st, "workspace")
    agents_files = {}
    for a in sorted(glob.glob(os.path.join(os.path.dirname(ws), "*", "AGENTS.md"))) + [os.path.join(ws, "AGENTS.md")]:
        t = read(a)
        if t is None:
            continue
        agents_files[a] = {
            "sha256": sha(a),
            "markers": {m: (m in t) for m in AGENTS_MARKERS},
            "all_marker_comments": sorted(set(re.findall(r"<!--\s*([A-Za-z0-9 _:-]+?)(?::start|)\s*-->", t))),
        }
    r["agents_md"] = agents_files
    sk = {}
    for d in (os.path.join(ws, "skills"), os.path.join(home, ".agents", "skills"), os.path.join(st, "skills")):
        if os.path.isdir(d):
            sk[d] = sorted(x for x in os.listdir(d) if os.path.isdir(os.path.join(d, x)))
    r["skills_dirs"] = {d: len(v) for d, v in sk.items()}
    r["skills_names"] = sk

    # --- plugin tùy biến, tools, patches ---
    custom_plugins = []
    for p in (r.get("config") or {}).get("plugins_load_paths") or []:
        custom_plugins.append({"path": p, "exists": os.path.isdir(p), "version": pkg_version(p)})
    r["custom_plugins"] = custom_plugins
    for d in ("tools", "patches", "extensions"):
        p = os.path.join(st, d)
        r[f"dir_{d}"] = sorted(os.listdir(p)) if os.path.isdir(p) else None
    sv = glob.glob("/etc/supervisor/conf.d/*")
    r["supervisor"] = {}
    for f in sv:
        if os.path.isfile(f):
            r["supervisor"][f] = {"realpath": os.path.realpath(f), "sha256": sha(os.path.realpath(f))}
    rc, out = run(["supervisorctl", "status"])
    r["supervisor_status"] = [l for l in out.splitlines() if l.strip()] if rc != 99 else None

    # --- log: typing ---
    logs = sorted(glob.glob(os.path.join(st, "logs", "openclaw-*.log")))[-2:]
    typ = {}
    for lf in logs:
        t = read(lf) or ""
        times = re.findall(r'"time":"([^"]+)"[^\n]*typing start failed', t)
        typ[os.path.basename(lf)] = {"typing_start_failed": t.count("typing start failed"), "last": times[-1] if times else None}
    r["typing_log"] = typ
    gw = os.path.join(st, "gateway.log")
    t = read(gw) or ""
    blocked = re.findall(r"(\d{4}-\d\d-\d\dT[\d:.]+)\S* \[security\] blocked URL[^\n]*?not in allowlist\): ([a-z0-9.-]+)", t)
    r["media_blocked_log"] = {"count": len(blocked), "last": blocked[-3:]}
    r["python_command"] = python_command_status()
    r["message_output_param"] = message_output_param_status(core["root"], st)
    r["tools_by_sender_wildcard"] = tools_by_sender_wildcard_status(cfg)
    return r


def flat_checks(r):
    """Các mục dạng OK/MISSING để so sánh trước/sau."""
    c = {}
    z = r.get("zalouser") or {}
    c["typing_fix"] = bool(z.get("typing_fix_present"))
    c["media_upload_retry"] = bool(z.get("media_upload_retry_present"))
    c["delivery_guard"] = bool(z.get("delivery_guard_present"))
    for h, v in (z.get("media_extra_hosts_present") or {}).items():
        c[f"media_host {h}"] = bool(v)
    for path, a in (r.get("agents_md") or {}).items():
        for m, v in a["markers"].items():
            c[f"AGENTS {os.path.basename(os.path.dirname(path))}: {m}"] = bool(v)
    for p in r.get("custom_plugins") or []:
        c[f"custom_plugin {p['path']}"] = bool(p["exists"])
    cfg = r.get("config") or {}
    c["config_valid"] = cfg.get("validate") == "valid"
    if "python_command" in r:  # snapshot cũ chưa có mục này thì không so
        c["python_command (python -> Python 3)"] = bool((r.get("python_command") or {}).get("ok"))
    mo = (r.get("message_output_param") or {}).get("status")
    if mo in ("patched", "unpatched", "not_applicable"):  # unknown: không so; not_applicable = bản không có kiểm tra đó, coi như không mất
        c["message_output_param (bỏ qua output thừa của message tool)"] = mo != "unpatched"
    tb = (r.get("tools_by_sender_wildcard") or {}).get("status")
    if tb and tb != "unknown":
        c['tools_by_sender_wildcard ("*" không deny chặn lượt nền)'] = tb != "blocking"
    return c


def summary(r):
    lines = []
    lines.append(f"openclaw --version: {r.get('openclaw_version')} | core đang chạy: {r['core'].get('root')} ({r['core'].get('source')}), package {r['core'].get('package_version')}, npm global {r['core'].get('npm_global_version')}")
    z = r.get("zalouser") or {}
    lines.append(f"zalouser: {z.get('root')} v{z.get('version')} ({z.get('source')})")
    for k, v in flat_checks(r).items():
        lines.append(f"  [{'OK ' if v else 'MISSING'}] {k}")
    pc = r.get("python_command") or {}
    pst = pc.get("status")
    if pst == "OK":
        ptxt = f"{pc.get('python')} -> Python {pc.get('version')} (Python 3)"
    elif pst == "MISSING":
        ptxt = "không có lệnh `python` trong PATH -> `python ...` lỗi `python: command not found`; sửa: scripts/ensure_python_symlink.py --apply"
    elif pst == "BROKEN-SYMLINK":
        ptxt = f"/usr/local/bin/python là symlink hỏng -> {pc.get('broken_symlink')}; sửa: scripts/ensure_python_symlink.py --apply"
    elif pst == "NOT-PYTHON3":
        ptxt = f"{pc.get('python')} là Python {pc.get('version')}, không phải Python 3 (không tự sửa)"
    elif pst == "BROKEN":
        ptxt = f"{pc.get('python')} không chạy được: {pc.get('detail')} (không tự sửa)"
    else:
        ptxt = "không rõ"
    lines.append(f"  [{'OK ' if pc.get('ok') else 'MISSING'}] python_command (python -> Python 3): {ptxt}")
    mo = r.get("message_output_param")
    if mo is not None:
        ms = mo.get("status")
        tag = {"patched": "OK ", "not_applicable": "N/A", "unpatched": "MISSING"}.get(ms, "WARN")
        hint = "; sửa: scripts/message_output_param_patch.py --apply (rồi restart khi chủ đồng ý)" if ms == "unpatched" else ""
        files = ", ".join(f"{f['file']}={f['status']}" for f in mo.get("files") or []) or "không có file chứa chuỗi kiểm tra"
        lo = mo.get("log_occurrences") or {}
        lines.append(f"  [{tag}] message_output_param: {ms} ({files}){hint}; log lỗi output: {lo.get('total')} lần"
                     + (f", gần nhất {lo.get('last_utc')} UTC" if lo.get("last_utc") else ""))
    tb = r.get("tools_by_sender_wildcard")
    if tb is not None:
        ts = tb.get("status")
        tag = "MISSING" if ts == "blocking" else "WARN" if ts == "unknown" else "OK "
        det = []
        for e in tb.get("entries") or []:
            d = f"{e['scope']}: {e['status']}"
            if e.get("blocking_deny"):
                d += f" deny chặn={e['blocking_deny']}"
            elif e.get("wildcard_deny"):
                d += f" deny={e['wildcard_deny']}"
            if e.get("wildcard_alsoAllow"):
                d += f" alsoAllow={e['wildcard_alsoAllow']}"
            det.append(d)
        hint = '; lượt hoàn tất tác vụ nền có thể bị chặn exec/read/message — xem lại, cấu hình chuẩn an toàn: {"alsoAllow": ["exec", "process", "message"]}' if ts == "blocking" else ""
        lines.append(f"  [{tag}] tools_by_sender_wildcard: {ts} (" + ("; ".join(det) or "không có toolsBySender") + f"){hint}")
    lines.append(f"  media allowlist hiện tại: {z.get('media_allowlist')}")
    cfg = r.get("config") or {}
    lines.append(f"  model defaults: {json.dumps(cfg.get('defaults_model'), ensure_ascii=False)}")
    lines.append(f"  model agents:   {json.dumps(cfg.get('agents_models'), ensure_ascii=False)}")
    lines.append(f"  zalouser mediaMaxMb: {cfg.get('zalouser_mediaMaxMb')}")
    lines.append(f"  typing log: {json.dumps(r.get('typing_log'))}")
    lines.append(f"  media blocked log: {json.dumps(r.get('media_blocked_log'))}")
    if r.get("core_custom_files"):
        lines.append(f"  core files cần xem: {json.dumps(r['core_custom_files'])[:600]}")
    return "\n".join(lines)


def compare(pre, post):
    a, b = flat_checks(pre), flat_checks(post)
    lost, gained, rows = [], [], []
    for k in sorted(set(a) | set(b)):
        x, y = a.get(k), b.get(k)
        flag = ""
        if x and not y:
            lost.append(k); flag = "LOST"
        elif y and not x:
            gained.append(k); flag = "NEW"
        rows.append(f"  {str(x):5} -> {str(y):5} {flag:4} {k}")
    out = ["So sánh trước -> sau:"] + rows
    pc, qc = pre.get("config") or {}, post.get("config") or {}
    for key in ("defaults_model", "agents_models", "providers_models", "zalouser_mediaMaxMb", "plugins_load_paths", "defaults_mediaModels"):
        if pc.get(key) != qc.get(key):
            out.append(f"  CONFIG ĐỔI {key}: {json.dumps(pc.get(key), ensure_ascii=False)} -> {json.dumps(qc.get(key), ensure_ascii=False)}")
    for d, names in (pre.get("skills_names") or {}).items():
        missing = sorted(set(names) - set((post.get("skills_names") or {}).get(d, [])))
        if missing:
            out.append(f"  SKILL MẤT trong {d}: {missing}")
    for k in ("dir_tools", "dir_patches", "dir_extensions"):
        missing = sorted(set(pre.get(k) or []) - set(post.get(k) or []))
        if missing:
            out.append(f"  MẤT trong {k}: {missing}")
    if (pre.get("supervisor") or {}) != (post.get("supervisor") or {}):
        out.append("  SUPERVISOR conf đổi (so sha256) — kiểm tra thủ công")
    out.append(f"KẾT LUẬN: {'MẤT ' + str(len(lost)) + ' mục: ' + ', '.join(lost) if lost else 'không mất mục nào'}")
    return "\n".join(out), lost


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--home", default=os.environ.get("OPENCLAW_HOME_DIR") or os.path.expanduser("~"))
    ap.add_argument("--snapshot", help="ghi kết quả JSON (đã che secret) ra file này")
    ap.add_argument("--compare", help="so với snapshot trước nâng cấp")
    ap.add_argument("--json", action="store_true", help="in JSON thay vì tóm tắt")
    ap.add_argument("--expect-default-model", help="model primary kỳ vọng của agents.defaults")
    ap.add_argument("--expect-main-model", help="model primary kỳ vọng của agent main")
    a = ap.parse_args()
    r = audit(a.home)
    if a.snapshot:
        os.makedirs(os.path.dirname(os.path.abspath(a.snapshot)), exist_ok=True)
        with open(a.snapshot, "w") as f:
            json.dump(r, f, ensure_ascii=False, indent=1)
        os.chmod(a.snapshot, 0o600)
    print(json.dumps(r, ensure_ascii=False, indent=1) if a.json else summary(r))
    if a.compare:
        pre = json.load(open(a.compare))
        txt, lost = compare(pre, r)
        print(txt)
        code = 3 if lost else 0
    else:
        code = 0
    cfg = r.get("config") or {}

    def prim(m):
        if isinstance(m, dict):
            return m.get("primary")
        return m
    mism = []
    if a.expect_default_model:
        cur = prim(cfg.get("defaults_model"))
        ok = cur == a.expect_default_model
        print(f"  [{'OK ' if ok else 'MODEL-MISMATCH'}] defaults primary = {cur} (kỳ vọng {a.expect_default_model})")
        if not ok:
            mism.append("defaults")
    if a.expect_main_model:
        cur = prim((cfg.get("agents_models") or {}).get("main"))
        ok = cur == a.expect_main_model
        print(f"  [{'OK ' if ok else 'MODEL-MISMATCH'}] main primary = {cur} (kỳ vọng {a.expect_main_model})")
        if not ok:
            mism.append("main")
    if mism and not code:
        code = 4
    if code:
        sys.exit(code)


if __name__ == "__main__":
    main()
