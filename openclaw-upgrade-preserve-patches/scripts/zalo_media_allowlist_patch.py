#!/usr/bin/env python3
"""Vá allowlist media đến của Zalo Personal (zalouser): thêm *.zadn.vn và *.mdchat.me.

Bối cảnh: ảnh/video Zalo gửi từ CDN *.zadn.vn (ảnh) và *.mdchat.me (video) bị core chặn
"Domain policy: Blocked hostname (not in allowlist)" → log "Failed to download Zalo video/image".
Bản vá thủ công thêm 2 host này vào `ssrfPolicy: { hostnameAllowlist: [...] }` của lệnh
`saveRemoteMedia` trong file monitor của plugin. Plugin cài lại khi nâng cấp → mất bản vá.

Chạy TRÊN member:
    python3 zalo_media_allowlist_patch.py --check          # chỉ đọc
    python3 zalo_media_allowlist_patch.py --apply          # backup + vá (chưa restart)
    python3 zalo_media_allowlist_patch.py --rollback STAMP # khôi phục file từ backup
Tùy chọn: --home /root, --plugin-root <thư mục plugin>, --hosts '*.zadn.vn,*.mdchat.me'
Tìm file theo NỘI DUNG (saveRemoteMedia + hostnameAllowlist), không theo tên hash/phiên bản.
Không restart gateway (việc restart phải được chủ sở hữu đồng ý).
Kết quả: ALREADY / WOULD-PATCH / PATCHED / STOP (mã thoát 2 nếu STOP).
"""
import argparse, glob, json, os, re, shutil, subprocess, sys, time

DEFAULT_HOSTS = ["*.zadn.vn", "*.mdchat.me"]
ANCHOR_HOST = '"*.zdn.vn"'


def read(p):
    with open(p, "r", encoding="utf-8") as f:
        return f.read()


def find_plugin_root(home):
    env = dict(os.environ, HOME=home)
    try:
        out = subprocess.run(["openclaw", "plugins", "inspect", "zalouser"], capture_output=True, text=True, timeout=60, env=env)
        m = re.search(r"Install path:\s*(\S+)", out.stdout + out.stderr)
        if m:
            p = m.group(1).replace("~", home, 1)
            if os.path.isdir(p):
                return p, "plugins inspect"
    except Exception:
        pass
    c = [x for x in glob.glob(os.path.join(home, ".openclaw", "npm", "projects", "openclaw-zalouser-*", "node_modules", "@openclaw", "zalouser")) if ".openclaw-install-backups" not in x]
    c += glob.glob(os.path.join(home, ".openclaw", "extensions", "zalouser*"))
    if len(c) == 1:
        return c[0], "glob"
    return None, f"không xác định được plugin đang chạy ({len(c)} ứng viên) — truyền --plugin-root"


def find_targets(root):
    hits = []
    for dp, dn, fn in os.walk(root):
        if os.path.basename(dp) == "node_modules" and dp != os.path.join(root, "node_modules"):
            dn[:] = []
            continue
        dn[:] = [d for d in dn if d != "node_modules" or dp == root]
        for f in fn:
            if not f.endswith((".mjs", ".js")) or ".bak" in f:
                continue
            p = os.path.join(dp, f)
            try:
                t = read(p)
            except Exception:
                continue
            if "saveRemoteMedia" in t and "hostnameAllowlist" in t:
                hits.append(p)
    return hits


def analyse(path, hosts):
    t = read(path)
    blocks = list(re.finditer(r"hostnameAllowlist\s*:\s*\[(.*?)\]", t, re.S))
    blocks = [b for b in blocks if ANCHOR_HOST in b.group(1)]
    if len(blocks) != 1:
        return "STOP", f"cần đúng 1 khối hostnameAllowlist chứa {ANCHOR_HOST}, thấy {len(blocks)}", None
    b = blocks[0]
    body = b.group(1)
    missing = [h for h in hosts if f'"{h}"' not in body]
    if not missing:
        return "ALREADY", "đã có đủ host", None
    # chèn ngay sau "*.zdn.vn", giữ nguyên thụt lề của dòng đó
    m = re.search(r'([ \t]*)"\*\.zdn\.vn",?', body)
    if not m:
        return "STOP", "không thấy dòng neo *.zdn.vn", None
    indent = m.group(1)
    line_has_comma = body[m.end() - 1] == ","
    ins = "".join(f'\n{indent}"{h}",' for h in missing)
    if not line_has_comma:
        # "*.zdn.vn" là phần tử cuối: thêm dấu phẩy sau nó
        new_body = body[: m.end()] + "," + ins.rstrip(",") + body[m.end():]
    else:
        new_body = body[: m.end()] + ins + body[m.end():]
    new = t[: b.start(1)] + new_body + t[b.end(1):]
    return "PATCH", "thiếu: " + ", ".join(missing), new


def node_check(path):
    tmp = path + ".check.mjs"
    shutil.copyfile(path, tmp)
    try:
        p = subprocess.run(["node", "--check", tmp], capture_output=True, text=True)
        return p.returncode == 0, (p.stderr or "").strip()[:400]
    finally:
        os.remove(tmp)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--home", default=os.environ.get("OPENCLAW_HOME_DIR") or os.path.expanduser("~"))
    ap.add_argument("--plugin-root")
    ap.add_argument("--hosts", default=",".join(DEFAULT_HOSTS))
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--rollback", metavar="STAMP")
    a = ap.parse_args()
    hosts = [h.strip() for h in a.hosts.split(",") if h.strip()]
    root, src = (a.plugin_root, "--plugin-root") if a.plugin_root else find_plugin_root(a.home)
    if not root:
        print("STOP", src); sys.exit(2)
    stampfile = os.path.join(root, ".media-allowlist-backups.json")
    if a.rollback:
        rec = json.load(open(stampfile)) if os.path.exists(stampfile) else {}
        items = rec.get(a.rollback)
        if not items:
            print("STOP không có STAMP", a.rollback, "các STAMP:", list(rec)); sys.exit(2)
        for it in items:
            shutil.copy2(it["backup"], it["file"])
            print("RESTORED", it["file"])
        print("Nhớ restart gateway (chỉ khi chủ đồng ý).")
        return
    targets = find_targets(root)
    print(f"plugin: {root} ({src}); file ứng viên: {[os.path.basename(t) for t in targets]}")
    if len(targets) != 1:
        print("STOP cần đúng 1 file có saveRemoteMedia + hostnameAllowlist"); sys.exit(2)
    path = targets[0]
    status, msg, new = analyse(path, hosts)
    cur = re.search(r"hostnameAllowlist\s*:\s*\[(.*?)\]", read(path), re.S)
    print("allowlist hiện tại:", re.findall(r'"([^"]+)"', cur.group(1)) if cur else None)
    if status != "PATCH":
        print(status, msg); sys.exit(0 if status == "ALREADY" else 2)
    if not a.apply:
        print("WOULD-PATCH", msg); return
    stamp = time.strftime("%Y%m%d-%H%M%S")
    bak = f"{path}.bak-mediaallow-{stamp}"
    shutil.copy2(path, bak)
    with open(path, "w", encoding="utf-8") as f:
        f.write(new)
    ok, err = node_check(path)
    st2, _, _ = analyse(path, hosts)
    if not ok or st2 != "ALREADY":
        shutil.copy2(bak, path)
        print("STOP kiểm tra sau vá lỗi, đã khôi phục:", err); sys.exit(2)
    rec = json.load(open(stampfile)) if os.path.exists(stampfile) else {}
    rec[stamp] = [{"file": path, "backup": bak}]
    json.dump(rec, open(stampfile, "w"), indent=1)
    print("PATCHED", msg, "| backup:", bak, "| STAMP:", stamp)
    print("Có hiệu lực sau khi restart gateway (chỉ khi chủ đồng ý): supervisorctl restart openclaw-gateway")


if __name__ == "__main__":
    main()
