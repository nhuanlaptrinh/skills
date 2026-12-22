#!/usr/bin/env python3
"""Fetch the latest Muse Video AI module from installer_emtroly and install it into an existing OpenClaw."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


REPO_URL = "https://github.com/workanhlaptrinh123/installer_emtroly.git"
MODULE_REL = Path("modules/beatapi-video-mcp")
HELPER_REL = Path("modules/video_telegram_access.py")
INSTALLER_REL = Path("modules/beatapi-video-mcp/installer/install_beatapi_mcp.py")


def run(cmd: list[str], *, cwd: Path | None = None, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )


def git_available() -> str:
    git = shutil.which("git")
    if not git:
        raise RuntimeError("Không tìm thấy git. Cần git để lấy Muse Video AI mới nhất.")
    return git


def fetch_latest(dest: Path) -> str:
    git = git_available()
    # No branch is pinned here. Git checks out the repository default branch, so
    # the installer follows the branch the repository owner currently publishes.
    clone = run([git, "clone", "--depth", "1", REPO_URL, str(dest)])
    if clone.returncode != 0:
        detail = (clone.stderr or clone.stdout or "").strip()
        raise RuntimeError(f"Không clone được {REPO_URL}: {detail}")
    head = run([git, "rev-parse", "HEAD"], cwd=dest)
    commit = (head.stdout or "").strip()
    if head.returncode != 0 or not commit:
        raise RuntimeError("Clone xong nhưng không đọc được commit.")
    missing = [dest / MODULE_REL, dest / HELPER_REL, dest / INSTALLER_REL]
    absent = [str(path.relative_to(dest)) for path in missing if not path.exists()]
    if absent:
        raise RuntimeError("Repo mới nhất không còn đủ Muse Video AI: " + ", ".join(absent))
    return commit


def resolve_openclaw(explicit: str) -> Path:
    if explicit:
        path = Path(explicit).expanduser().resolve()
        if path.is_file() and path.name == "openclaw.json":
            return path
        candidate = path / "openclaw.json"
        if candidate.is_file():
            return candidate.resolve()
        raise RuntimeError(f"Không thấy openclaw.json tại {explicit}")

    configured = os.environ.get("OPENCLAW_CONFIG_PATH", "").strip()
    if configured and Path(configured).expanduser().is_file():
        return Path(configured).expanduser().resolve()

    home = Path.home()
    candidates = [
        home / ".openclaw" / "openclaw.json",
        home / "openclaw" / "openclaw.json",
        home / ".openclaw-member-emtroly" / "openclaw.json",
    ]
    candidates.extend(sorted(home.glob(".openclaw-member-*/openclaw.json")))
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    raise RuntimeError(
        "Không tìm thấy OpenClaw hiện có. Truyền --openclaw-config /đường/dẫn/openclaw.json."
    )


def build_installer_args(args: argparse.Namespace) -> list[str]:
    forwarded: list[str] = []
    if args.telegram_mode:
        forwarded.append(f"--telegram-mode={args.telegram_mode}")
    if args.bot_token:
        forwarded.append(f"--bot-token={args.bot_token}")
    if args.owner_ids:
        forwarded.append(f"--owner-ids={args.owner_ids}")
    if args.group_ids:
        forwarded.append(f"--group-ids={args.group_ids}")
    if args.telegram_config:
        forwarded.append(f"--telegram-config={args.telegram_config}")
    if args.api_key:
        forwarded.append(f"--api-key={args.api_key}")
    if args.update:
        forwarded.append("--update")
    if args.configure_only:
        forwarded.append("--configure-only")
    if args.sync_env_only:
        forwarded.append("--sync-env-only")
    return forwarded


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Cài Muse Video AI mới nhất từ installer_emtroly vào OpenClaw hiện có."
    )
    parser.add_argument("--openclaw-config", default="", help="Đường dẫn openclaw.json hoặc thư mục state chứa file đó.")
    parser.add_argument("--telegram-mode", default="")
    parser.add_argument("--bot-token", default="")
    parser.add_argument("--owner-ids", default="")
    parser.add_argument("--group-ids", default="")
    parser.add_argument("--telegram-config", default="")
    parser.add_argument("--api-key", default="")
    parser.add_argument("--update", action="store_true")
    parser.add_argument("--configure-only", action="store_true")
    parser.add_argument("--sync-env-only", action="store_true")
    parser.add_argument("--dry-run", action="store_true", help="Chỉ lấy repo, kiểm tra module và in commit. Không sửa OpenClaw.")
    args = parser.parse_args()

    config_path = None if args.dry_run and not args.openclaw_config else resolve_openclaw(args.openclaw_config)
    parent = Path(tempfile.mkdtemp(prefix="muse-video-latest-"))
    checkout = parent / "installer_emtroly"
    try:
        commit = fetch_latest(checkout)
        print(f"Muse Video AI nguồn: {REPO_URL}")
        branch = run([git_available(), "branch", "--show-current"], cwd=checkout).stdout.strip() or "default"
        print(f"Branch: {branch}")
        print(f"Commit: {commit}")
        if config_path:
            print(f"OpenClaw: {config_path}")
        if args.dry_run:
            print("Dry-run: không gọi installer và không sửa OpenClaw.")
            return 0

        env = dict(os.environ)
        env["OPENCLAW_CONFIG_PATH"] = str(config_path)
        env["OPENCLAW_STATE_DIR"] = str(config_path.parent)
        installer = checkout / INSTALLER_REL
        completed = subprocess.run(
            [sys.executable, str(installer), *build_installer_args(args)],
            cwd=str(checkout),
            env=env,
            text=True,
            check=False,
        )
        if completed.stdout:
            print(completed.stdout, end="" if completed.stdout.endswith("\n") else "\n")
        if completed.returncode != 0:
            detail = (completed.stderr or "").strip()
            if detail:
                print(detail, file=sys.stderr)
            raise RuntimeError(f"Installer Muse Video AI thoát với mã {completed.returncode}.")
        print(f"Đã cấu hình Muse Video AI từ commit {commit}.")
        return 0
    finally:
        # The source checkout is disposable. Never leave a downloaded repo behind.
        shutil.rmtree(parent, ignore_errors=True)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"Muse Video AI lỗi: {exc}", file=sys.stderr)
        raise SystemExit(1)

