#!/usr/bin/env python3
"""Vá công cụ message của OpenClaw: bỏ qua tham số "output" thừa khi action không phải read/channel-list.

Bối cảnh (2026-12-24/25, OpenClaw 2026.12.12 và 2026.12.13):
- Schema của công cụ message có trường tùy chọn "output" (chỉ nhận "file"), nhưng code kiểm tra chỉ cho
  phép dùng nó với action="read" hoặc action="channel-list".
- Một số model tự điền đủ mọi trường tùy chọn, kể cả "output": "file", vào lệnh message(action="send")
  nên bị chặn: output must be "file" and is supported only for read and channel-list.
  Hậu quả: bot không gửi được tin/file (Telegram, cron nhắc lịch...).
- Đã gặp trên user-minhvuong, user-lehuynhphong, user-trolyketoancatminh, user-nndung (VPS1),
  user-longgiaminh (VPS4), user-05_giangle, user-05_quyduc, user-05_sonnguyen (VPS5) và user-avata (VPS1).

Cách vá (giữ nguyên tên biến đã minify và kiểu dấu nháy/backtick):
  gốc : const B=L.output===`file`;if(L.output!==void 0&&(!B||Y!==`read`&&Y!==`channel-list`))throw new Error(...)
  vá  : const B=L.output===`file`&&(Y===`read`||Y===`channel-list`);if(L.output!==void 0&&L.output!==`file`&&(Y===`read`||Y===`channel-list`))throw new Error(...)
Nghĩa là: với action khác read/channel-list, "output" thừa bị bỏ qua (sau đó vẫn bị "delete L.output").
Với read/channel-list, hành vi giữ nguyên: output="file" hợp lệ, giá trị khác "file" vẫn báo lỗi như cũ.

Dùng (chạy bên trong member/host có OpenClaw):
    python3 message_output_param_patch.py --check      # chỉ đọc (mặc định)
    python3 message_output_param_patch.py --dry-run    # chỉ đọc, in đoạn code trước/sau
    python3 message_output_param_patch.py --apply      # backup + vá nguyên tử + node --check (tự khôi phục nếu lỗi)
    python3 message_output_param_patch.py --rollback   # khôi phục file gốc từ backup
Tùy chọn: --home (mặc định $OPENCLAW_HOME_DIR hoặc ~), --dist THƯ_MỤC_DIST, --file FILE (thử trên bản sao),
          --backup-dir (mặc định /root/_Backups/openclaw-message-output-param-patch).
Tìm file theo NỘI DUNG (chuỗi lỗi), không theo tên file có hash.
STATUS: PATCHED | ALREADY_PATCHED | UNPATCHED | NOT_APPLICABLE | STOP. Mã thoát 0, riêng STOP thoát 2.
Không restart gateway. Bản vá chỉ có hiệu lực sau khi restart gateway (chỉ khi chủ đồng ý).
Nâng cấp OpenClaw hoặc tạo lại container từ image sẽ ghi đè bản vá -> chạy lại --check rồi --apply.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import time

ANCHOR = 'output must be "file" and is supported only for read and channel-list.'
DEFAULT_BACKUP_DIR = "/root/_Backups/openclaw-message-output-param-patch"
MANIFEST = "manifest.json"
ID = r"[A-Za-z_$][\w$]*"
Q = r"""[`'"]"""
WS = r"\s*"


def _s(name):
    return r"(?P<%s>%s)" % (name, Q)


# Gốc: const B=L.output===`file`;if(L.output!==void 0&&(!B||Y!==`read`&&Y!==`channel-list`))throw new Error(`...`);
RE_ORIG = re.compile(
    r"const" + WS + r"(?P<b>" + ID + r")" + WS + r"=" + WS + r"(?P<l>" + ID + r")\.output" + WS + r"===" + WS
    + _s("q1") + "file" + r"(?P=q1)" + WS + r";" + WS
    + r"if" + WS + r"\(" + WS + r"(?P=l)\.output" + WS + r"!==" + WS + r"void 0" + WS + r"&&" + WS + r"\(" + WS
    + r"!" + WS + r"(?P=b)" + WS + r"\|\|" + WS + r"(?P<y>" + ID + r")" + WS + r"!==" + WS + _s("q2") + "read" + r"(?P=q2)"
    + WS + r"&&" + WS + r"(?P=y)" + WS + r"!==" + WS + _s("q3") + "channel-list" + r"(?P=q3)" + WS + r"\)" + WS + r"\)" + WS
    + r"throw new Error" + WS + r"\(" + WS + _s("q4") + re.escape(ANCHOR) + r"(?P=q4)" + WS + r"\)" + WS + r";"
)
# Đã vá: const B=L.output===`file`&&(Y===`read`||Y===`channel-list`);if(L.output!==void 0&&L.output!==`file`&&(...))throw ...
RE_PATCHED = re.compile(
    r"const" + WS + r"(?P<b>" + ID + r")" + WS + r"=" + WS + r"(?P<l>" + ID + r")\.output" + WS + r"===" + WS
    + _s("q1") + "file" + r"(?P=q1)" + WS + r"&&" + WS + r"\(" + WS + r"(?P<y>" + ID + r")" + WS + r"===" + WS
    + _s("q2") + "read" + r"(?P=q2)" + WS + r"\|\|" + WS + r"(?P=y)" + WS + r"===" + WS + _s("q3") + "channel-list" + r"(?P=q3)"
    + WS + r"\)" + WS + r";" + WS
    + r"if" + WS + r"\(" + WS + r"(?P=l)\.output" + WS + r"!==" + WS + r"void 0" + WS + r"&&" + WS
    + r"(?P=l)\.output" + WS + r"!==" + WS + _s("q5") + "file" + r"(?P=q5)" + WS + r"&&" + WS + r"\(" + WS
    + r"(?P=y)" + WS + r"===" + WS + _s("q6") + "read" + r"(?P=q6)" + WS + r"\|\|" + WS + r"(?P=y)" + WS + r"===" + WS
    + _s("q7") + "channel-list" + r"(?P=q7)" + WS + r"\)" + WS + r"\)" + WS
    + r"throw new Error" + WS + r"\(" + WS + _s("q4") + re.escape(ANCHOR) + r"(?P=q4)" + WS + r"\)" + WS + r";"
)


def patched_text(m):
    g = m.groupdict()
    b, l, y = g["b"], g["l"], g["y"]
    q1, q2, q3, q4 = g["q1"], g["q2"], g["q3"], g["q4"]
    return (
        f"const {b}={l}.output==={q1}file{q1}&&({y}==={q2}read{q2}||{y}==={q3}channel-list{q3});"
        f"if({l}.output!==void 0&&{l}.output!=={q1}file{q1}&&({y}==={q2}read{q2}||{y}==={q3}channel-list{q3}))"
        f"throw new Error({q4}{ANCHOR}{q4});"
    )


def read(path):
    try:
        with open(path, "r", encoding="utf-8", errors="surrogateescape") as f:
            return f.read()
    except Exception:
        return None


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _dist_from_path(p):
    """Từ một đường dẫn bất kỳ bên trong gói OpenClaw, trả về thư mục dist nếu xác định được."""
    real = os.path.realpath(p)
    marker = "/dist/"
    if marker in real:
        d = real.split(marker)[0] + "/dist"
        if os.path.isdir(d) and ".openclaw-install-backups" not in d:
            return d
    cur = real if os.path.isdir(real) else os.path.dirname(real)
    for _ in range(6):
        pj = os.path.join(cur, "package.json")
        if os.path.isfile(pj):
            try:
                if json.load(open(pj)).get("name") == "openclaw" and os.path.isdir(os.path.join(cur, "dist")):
                    return os.path.join(cur, "dist")
            except Exception:
                pass
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    return None


def find_dist(home, dist=None):
    """dist của OpenClaw ĐANG chạy: tiến trình gateway trước, rồi git-install, rồi npm global."""
    if dist:
        d = os.path.realpath(dist)
        if os.path.isfile(d):
            d = os.path.dirname(d)
        if os.path.basename(d) != "dist" and os.path.isdir(os.path.join(d, "dist")):
            d = os.path.join(d, "dist")
        return d, "--dist"
    try:
        pids = sorted((p for p in os.listdir("/proc") if p.isdigit()), key=int)
    except Exception:
        pids = []
    for pid in pids:
        cmd = read(f"/proc/{pid}/cmdline") or ""
        parts = [x for x in cmd.split("\0") if x]
        if "gateway" not in parts or not any("openclaw" in x for x in parts):
            continue
        for x in parts:
            if "openclaw" not in x or x.startswith("-"):
                continue
            d = _dist_from_path(x)
            if d:
                return d, f"gateway-process pid {pid}"
        # launcher: xem các file .mjs/.js của gói đang được tiến trình mở
        maps = read(f"/proc/{pid}/maps") or ""
        for line in maps.splitlines():
            cols = line.split(None, 5)
            path = cols[5].strip() if len(cols) == 6 else ""
            if "openclaw" in path and "/dist/" in path and ".openclaw-install-backups" not in path:
                d = _dist_from_path(path)
                if d:
                    return d, f"gateway-process pid {pid} (maps)"
    for cand, src in (
        (os.path.join(home, ".openclaw", "git-install", "openclaw", "dist"), "git-install"),
        ("/usr/lib/node_modules/openclaw/dist", "npm global /usr/lib"),
        ("/usr/local/lib/node_modules/openclaw/dist", "npm global /usr/local/lib"),
    ):
        if os.path.isdir(cand):
            return os.path.realpath(cand), src
    exe = shutil.which("openclaw")
    if exe:
        d = _dist_from_path(exe)
        if d:
            return d, "which openclaw"
    return None, None


def find_files(dist):
    hits = []
    for dp, dn, fn in os.walk(dist):
        dn[:] = [d for d in dn if d not in ("node_modules", "control-ui") and "backup" not in d]
        if ".openclaw-install-backups" in dp:
            continue
        for f in fn:
            if not f.endswith((".mjs", ".js")) or ".bak" in f or ".orig" in f or ".tmp-" in f:
                continue
            p = os.path.join(dp, f)
            t = read(p)
            if t and ANCHOR in t:
                hits.append(p)
    return sorted(hits)


def analyse(text):
    """Trả về (status, chi tiết, text_mới hoặc None)."""
    anchors = text.count(ANCHOR)
    orig = list(RE_ORIG.finditer(text))
    done = list(RE_PATCHED.finditer(text))
    if anchors == 0:
        return "NOT_APPLICABLE", "không có chuỗi kiểm tra output", None
    if len(done) == 1 and not orig:
        return "ALREADY_PATCHED", "đã bỏ qua output thừa khi action không phải read/channel-list", None
    if len(orig) == 1 and not done:
        m = orig[0]
        new = text[:m.start()] + patched_text(m) + text[m.end():]
        if len(RE_PATCHED.findall(new)) != 1 or RE_ORIG.search(new):
            return "STOP", "kết quả thay thế không như kỳ vọng", None
        return "UNPATCHED", m, new
    return "STOP", (f"chuỗi lỗi xuất hiện {anchors} lần, khớp mẫu gốc {len(orig)}, khớp mẫu đã vá {len(done)}"
                    " — cấu trúc code khác, không sửa"), None


def node_check(path):
    try:
        r = subprocess.run(["node", "--check", path], capture_output=True, text=True, timeout=120)
        return r.returncode == 0, (r.stderr or r.stdout).strip()
    except Exception as e:  # noqa
        return False, str(e)


def load_manifest(bdir):
    try:
        return json.load(open(os.path.join(bdir, MANIFEST)))
    except Exception:
        return {}


def save_manifest(bdir, man):
    p = os.path.join(bdir, MANIFEST)
    tmp = p + ".tmp"
    with open(tmp, "w") as f:
        json.dump(man, f, indent=1)
    os.replace(tmp, p)


def apply_one(path, new, bdir):
    stamp = time.strftime("%Y%m%d-%H%M%S")
    os.makedirs(bdir, exist_ok=True)
    backup = os.path.join(bdir, f"{os.path.basename(path)}.{stamp}.orig")
    n = 1
    while os.path.exists(backup):
        backup = os.path.join(bdir, f"{os.path.basename(path)}.{stamp}-{n}.orig")
        n += 1
    shutil.copy2(path, backup)
    mode = stat.S_IMODE(os.stat(path).st_mode)
    print("backup:", backup, sha(backup))
    tmp = os.path.join(os.path.dirname(path), f".{os.path.basename(path)}.tmp-message-output-{os.getpid()}.mjs")
    try:
        with open(tmp, "w", encoding="utf-8", errors="surrogateescape") as f:
            f.write(new)
        os.chmod(tmp, mode)
        ok, msg = node_check(tmp)
        if not ok:
            print("STOP: node --check bản vá lỗi, không thay file:", msg)
            return False
        os.replace(tmp, path)  # ghi nguyên tử
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    ok, msg = node_check(path)
    st, _, _ = analyse(read(path) or "")
    if not ok or st != "ALREADY_PATCHED":
        shutil.copy2(backup, path)
        os.chmod(path, mode)
        print("STOP: kiểm tra sau khi ghi lỗi, đã khôi phục backup:", msg or st)
        return False
    man = load_manifest(bdir)
    man.setdefault(os.path.realpath(path), []).append(
        {"backup": backup, "stamp": stamp, "sha_orig": sha(backup), "sha_patched": sha(path)})
    save_manifest(bdir, man)
    print("node --check: OK | mode:", oct(stat.S_IMODE(os.stat(path).st_mode)))
    return True


def rollback(paths, bdir):
    man = load_manifest(bdir)
    rc = 0
    for path in paths:
        rp = os.path.realpath(path)
        entries = man.get(rp) or []
        st, _, _ = analyse(read(path) or "")
        if st != "ALREADY_PATCHED":
            print(f"STATUS: {st} (không cần rollback)", path)
            continue
        if not entries or not os.path.exists(entries[-1]["backup"]):
            print("STOP: không có backup cho", path, "trong", bdir)
            rc = 2
            continue
        mode = stat.S_IMODE(os.stat(path).st_mode)
        shutil.copy2(entries[-1]["backup"], path)
        os.chmod(path, mode)
        ok, msg = node_check(path)
        st2, _, _ = analyse(read(path) or "")
        good = ok and st2 == "UNPATCHED"
        print("STATUS: ROLLED-BACK" if good else "STATUS: ROLLBACK-PROBLEM " + msg, path, "<-", entries[-1]["backup"])
        if not good:
            rc = 2
    if rc == 0:
        print("Nhớ restart gateway (chỉ khi chủ đồng ý).")
    return rc


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--check", action="store_true", help="chỉ đọc (mặc định)")
    g.add_argument("--dry-run", action="store_true", help="chỉ đọc, in đoạn code trước/sau")
    g.add_argument("--apply", action="store_true", help="backup + vá")
    g.add_argument("--rollback", action="store_true", help="khôi phục từ backup")
    ap.add_argument("--home", default=os.environ.get("OPENCLAW_HOME_DIR") or os.path.expanduser("~"))
    ap.add_argument("--dist", help="thư mục dist (hoặc gốc gói) cụ thể, bỏ qua tự dò")
    ap.add_argument("--file", action="append", help="file cụ thể (vd bản sao để thử); lặp lại được")
    ap.add_argument("--backup-dir", default=DEFAULT_BACKUP_DIR)
    a = ap.parse_args()

    if a.file:
        files, where = [os.path.abspath(f) for f in a.file], "--file"
        missing = [f for f in files if not os.path.isfile(f)]
        if missing:
            print("STOP: không thấy file", missing)
            print("STATUS: STOP")
            return 2
    else:
        dist, src = find_dist(a.home, a.dist)
        if not dist or not os.path.isdir(dist):
            print("STOP: không xác định được thư mục dist của OpenClaw")
            print("STATUS: STOP")
            return 2
        where = f"{dist} ({src})"
        files = find_files(dist)
    print("target:", where)
    if not files:
        print("STATUS: NOT_APPLICABLE (không có file .mjs/.js nào chứa chuỗi kiểm tra output — bản OpenClaw cũ hoặc đã đổi code)")
        return 0
    for f in files:
        print("file:", f, "sha256:", sha(f))

    if a.rollback:
        return rollback(files, a.backup_dir)

    results = []
    for f in files:
        st, detail, new = analyse(read(f) or "")
        results.append((f, st, detail, new))

    if not a.apply:
        rc = 0
        for f, st, detail, new in results:
            if st == "UNPATCHED":
                print("đoạn hiện tại:", detail.group(0))
                print("đoạn sau vá :", patched_text(detail))
                print("STATUS: UNPATCHED (WOULD-PATCH)", f)
            elif st == "STOP":
                print("STATUS: STOP", detail, f)
                rc = 2
            else:
                print(f"STATUS: {st}", f)
        return rc

    rc = 0
    patched_now = False
    for f, st, detail, new in results:
        if st == "ALREADY_PATCHED":
            ok, msg = node_check(f)
            print("STATUS: ALREADY_PATCHED" if ok else "STATUS: STOP đã vá nhưng node --check lỗi: " + msg, f)
            rc = rc or (0 if ok else 2)
        elif st == "NOT_APPLICABLE":
            print("STATUS: NOT_APPLICABLE", f)
        elif st == "STOP":
            print("STATUS: STOP", detail, f)
            rc = 2
        else:
            if apply_one(f, new, a.backup_dir):
                print("STATUS: PATCHED (chưa restart gateway)", f)
                patched_now = True
            else:
                print("STATUS: STOP", f)
                rc = 2
    if patched_now and rc == 0:
        print("Có hiệu lực sau khi restart gateway (chỉ khi chủ đồng ý): supervisorctl restart openclaw-gateway")
    return rc


if __name__ == "__main__":
    sys.exit(main())
