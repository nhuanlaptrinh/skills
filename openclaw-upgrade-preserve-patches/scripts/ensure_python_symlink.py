#!/usr/bin/env python3
"""Đảm bảo lệnh `python` tồn tại và là Python 3 (pure Python, không cần shell).

Bối cảnh: image member OpenClaw (Debian/Ubuntu) chỉ có `python3`, không có `python`.
Bot/LLM hay gõ `python scripts/muse_video_client.py ...` theo hướng dẫn cũ và bị lỗi
`python: command not found` (đã gặp trên anhlaptrinhthu ở Demo_Rrr 2026-12-26 và
Demo_Ngoc 2026-12-27), mỗi lần mất thêm 10-15 giây thử lại.

Chạy TRÊN member (trong container hoặc trên host nếu OpenClaw chạy trực tiếp):
    python3 ensure_python_symlink.py            # chỉ kiểm tra (mặc định, chỉ đọc)
    python3 ensure_python_symlink.py --check    # như trên
    python3 ensure_python_symlink.py --apply    # tạo /usr/local/bin/python -> <python3> nếu thiếu/hỏng

Quy tắc an toàn:
- Không bao giờ ghi đè file thường (binary thật) hay symlink đang chạy được.
- Chỉ tạo mới khi `python` không có; chỉ thay symlink `python` đã HỎNG (đích không tồn tại).
- Nếu `python` có nhưng là Python 2 hoặc không chạy được: chỉ báo, không sửa.
- Không restart dịch vụ nào, không gửi tin nhắn.

Mã thoát: 0 = `python` là Python 3 (hoặc vừa tạo xong); 1 = thiếu/hỏng và chưa sửa;
2 = `python` tồn tại nhưng không phải Python 3 / không chạy được, hoặc không tìm thấy python3;
3 = lỗi khi tạo symlink (ví dụ không đủ quyền).
"""
import argparse
import os
import shutil
import subprocess
import sys

LINK_DIR = "/usr/local/bin"
LINK_PATH = os.path.join(LINK_DIR, "python")


def python_version(exe):
    """Trả (major, dòng version) của trình thông dịch, hoặc (None, lý do)."""
    try:
        p = subprocess.run(
            [exe, "-c", "import sys; print(sys.version_info[0]); print(sys.version.split()[0])"],
            capture_output=True, text=True, timeout=20,
        )
    except Exception as e:  # noqa
        return None, f"không chạy được: {e}"
    lines = (p.stdout or "").strip().splitlines()
    if p.returncode != 0 or len(lines) < 2 or not lines[0].isdigit():
        msg = ((p.stderr or "") + (p.stdout or "")).strip()[:200]
        return None, f"không chạy được (exit {p.returncode}): {msg}"
    return int(lines[0]), lines[1]


def find_python3():
    if os.path.exists("/usr/bin/python3"):
        return "/usr/bin/python3"
    found = shutil.which("python3")
    if found:
        return os.path.realpath(found)
    return None


def inspect():
    """Trạng thái hiện tại của lệnh python. Chỉ đọc."""
    info = {}
    found = shutil.which("python")
    info["python"] = found
    info["python3"] = find_python3()
    link_state = "absent"
    if os.path.islink(LINK_PATH):
        link_state = "symlink" if os.path.exists(LINK_PATH) else "broken-symlink"
        info["link_target"] = os.readlink(LINK_PATH)
    elif os.path.lexists(LINK_PATH):
        link_state = "regular-file"
    info["link_state"] = link_state
    if found:
        major, ver = python_version(found)
        info["major"] = major
        info["version"] = ver
        info["status"] = "OK" if major == 3 else ("PYTHON2" if major == 2 else "BROKEN")
    elif link_state == "broken-symlink":
        info["status"] = "BROKEN-SYMLINK"
    else:
        info["status"] = "MISSING"
    return info


def describe(info):
    st = info["status"]
    if st == "OK":
        return f"[OK ] lệnh python: {info['python']} -> Python {info['version']} (Python 3)"
    if st == "MISSING":
        return "[MISSING] lệnh python: không có trong PATH -> bot gõ `python ...` sẽ lỗi `python: command not found`"
    if st == "BROKEN-SYMLINK":
        return f"[BROKEN] {LINK_PATH} là symlink hỏng -> {info.get('link_target')}"
    if st == "PYTHON2":
        return f"[WARN] lệnh python: {info['python']} là Python {info['version']} (Python 2), không tự sửa"
    return f"[WARN] lệnh python: {info['python']} không chạy được ({info.get('version')}), không tự sửa"


def apply(info):
    st = info["status"]
    if st == "OK":
        print("Không cần làm gì: `python` đã là Python 3.")
        return 0
    if st in ("PYTHON2", "BROKEN"):
        print("Không sửa: `python` đã tồn tại nhưng không phải Python 3 chạy được; không ghi đè. Cần chủ xem xét.")
        return 2
    py3 = info.get("python3")
    if not py3:
        print("Không sửa: không tìm thấy python3 trên máy này.")
        return 2
    major, ver = python_version(py3)
    if major != 3:
        print(f"Không sửa: {py3} không phải Python 3 ({ver}).")
        return 2
    # `python` có thể nằm ngoài PATH trong khi /usr/local/bin/python đã là file/symlink khác: không ghi đè.
    if info["link_state"] == "regular-file":
        print(f"Không sửa: {LINK_PATH} là file thường (binary thật), không ghi đè.")
        return 2
    if info["link_state"] == "symlink":
        print(f"Không sửa: {LINK_PATH} là symlink còn đích nhưng `python` không thấy trong PATH; kiểm tra PATH thủ công.")
        return 2
    try:
        os.makedirs(LINK_DIR, exist_ok=True)
        if info["link_state"] == "broken-symlink":
            os.unlink(LINK_PATH)
        os.symlink(py3, LINK_PATH)
    except OSError as e:
        print(f"Lỗi khi tạo symlink {LINK_PATH}: {e}")
        return 3
    print(f"Đã tạo {LINK_PATH} -> {py3}")
    after = inspect()
    print(describe(after))
    return 0 if after["status"] == "OK" else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--check", action="store_true", help="chỉ kiểm tra (mặc định)")
    g.add_argument("--apply", action="store_true", help="tạo symlink nếu python thiếu hoặc symlink hỏng")
    a = ap.parse_args()
    info = inspect()
    print(describe(info))
    if a.apply:
        sys.exit(apply(info))
    sys.exit(0 if info["status"] == "OK" else (1 if info["status"] in ("MISSING", "BROKEN-SYMLINK") else 2))


if __name__ == "__main__":
    main()
