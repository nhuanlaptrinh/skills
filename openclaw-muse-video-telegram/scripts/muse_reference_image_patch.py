#!/usr/bin/env python3
"""Apply the Muse reference-image (--image) support to an installed Muse Video runtime.

Patches scripts/muse_video_client.py, scripts/muse_video_policy.py and AGENTS.md in a workspace.
Idempotent: re-running does not duplicate changes.
"""
from __future__ import annotations

import sys
from pathlib import Path

# ---- from patch_client.py ----
"""Patch muse_video_client.py to support --image reference images (local upload or https URL)."""

MARK = "# cv64-reference-image-support"

HELPERS = '''
__MARK__
REFERENCE_UPLOAD_PATH = "/videos/reference-images"
MAX_REFERENCE_IMAGES = 5
MAX_REFERENCE_IMAGE_BYTES = 10 * 1024 * 1024
REFERENCE_IMAGE_HINT = (
    "Use the supplied reference image(s) as the exact visual reference for the person/avatar, "
    "face, logo and brand; keep them faithful to the reference image."
)


def _sniff_image_mime(data: bytes) -> str:
    if data[:3] == bytes([0xFF, 0xD8, 0xFF]):
        return "image/jpeg"
    if data[:8] == bytes([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A]):
        return "image/png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return ""


def upload_reference_image(source: str) -> dict[str, Any]:
    """Upload a local image file to Token Codex and return the temporary public HTTPS URL."""
    path = Path(str(source or "").strip()).expanduser()
    if not path.is_file():
        raise MuseVideoError(f"Không thấy tệp ảnh tham chiếu: {path}", status="BLOCKED")
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise MuseVideoError(f"Không đọc được tệp ảnh tham chiếu {path}: {exc}", status="BLOCKED") from None
    if not data:
        raise MuseVideoError(f"Tệp ảnh tham chiếu trống: {path}", status="BLOCKED")
    if len(data) > MAX_REFERENCE_IMAGE_BYTES:
        raise MuseVideoError(f"Ảnh tham chiếu tối đa 10 MB: {path}", status="BLOCKED")
    mime = _sniff_image_mime(data)
    if not mime:
        raise MuseVideoError(f"Ảnh tham chiếu chỉ nhận JPEG, PNG hoặc WebP: {path}", status="BLOCKED")
    ext = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}[mime]
    boundary = "----MuseRef" + uuid.uuid4().hex
    safe_name = "reference." + ext
    crlf = chr(13) + chr(10)
    body = (
        f"--{boundary}" + crlf
        + f'Content-Disposition: form-data; name="file"; filename="{safe_name}"' + crlf
        + f"Content-Type: {mime}" + crlf + crlf
    ).encode("utf-8") + data + (crlf + f"--{boundary}--" + crlf).encode("utf-8")
    req = Request(
        API_BASE + REFERENCE_UPLOAD_PATH,
        data=body,
        method="POST",
        headers={
            "Accept": "application/json",
            "Authorization": f"Bearer {read_api_key()}",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        },
    )
    try:
        with urlopen(req, timeout=120) as resp:
            raw = resp.read().decode("utf-8")
    except HTTPError as exc:
        detail = redact_secrets(exc.read().decode("utf-8", errors="replace")[:500])
        raise MuseVideoError(f"Tải ảnh tham chiếu lên thất bại, HTTP {exc.code}: {detail}", status="BLOCKED") from None
    except URLError as exc:
        raise MuseVideoError(f"Không kết nối được Token Codex để tải ảnh: {exc.reason}", status="BLOCKED") from None
    try:
        parsed = json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        raise MuseVideoError("Token Codex trả về dữ liệu không phải JSON khi tải ảnh.", status="BLOCKED") from None
    url = str(parsed.get("url") or "") if isinstance(parsed, dict) else ""
    if not url.startswith("https://"):
        raise MuseVideoError("Token Codex không trả URL https cho ảnh tham chiếu.", status="BLOCKED")
    return {
        "ok": True,
        "source": str(path),
        "url": url,
        "content_type": parsed.get("content_type"),
        "size_bytes": parsed.get("size_bytes"),
        "expires_in_seconds": parsed.get("expires_in_seconds"),
    }


def resolve_reference_images(images: list[str] | None) -> list[dict[str, Any]]:
    items = [str(x or "").strip() for x in (images or []) if str(x or "").strip()]
    if len(items) > MAX_REFERENCE_IMAGES:
        raise MuseVideoError(f"Chỉ gửi tối đa {MAX_REFERENCE_IMAGES} ảnh tham chiếu.", status="BLOCKED")
    resolved = []
    for item in items:
        if item.startswith("https://"):
            resolved.append({"source": item, "url": item, "uploaded": False})
        elif item.startswith(("http://", "data:", "file://")):
            raise MuseVideoError(
                f"Ảnh tham chiếu phải là đường dẫn tệp trên máy hoặc URL https://: {item[:80]}", status="BLOCKED"
            )
        else:
            up = upload_reference_image(item)
            resolved.append({"source": up["source"], "url": up["url"], "uploaded": True})
    return resolved


def compose_prompt(
    prompt: str,
    user_request: str = "",
    approved_dialogue: str = "",
    *,
    has_reference_images: bool = False,
) -> str:
    """Keep the caller's --prompt. Only fall back to the generic default visual template when no reference image is used."""
    prompt = (prompt or "").strip()
    user_request = (user_request or "").strip()
    approved_dialogue = (approved_dialogue or "").strip()
    if not user_request and not approved_dialogue:
        return prompt
    from muse_video_policy import mentions_reference_image

    if has_reference_images or mentions_reference_image(" ".join([prompt, user_request])):
        parts = [prompt] if prompt else []
        if user_request and user_request not in prompt:
            parts.append("Yêu cầu của người dùng: " + user_request)
        if has_reference_images and "reference image" not in prompt.lower() and "ảnh tham chiếu" not in prompt.lower():
            parts.append(REFERENCE_IMAGE_HINT)
        if approved_dialogue and approved_dialogue not in prompt:
            parts.append("Lời thoại: " + approved_dialogue)
        return " ".join(parts).strip()
    return default_visual_prompt(user_request or prompt, approved_dialogue)

'''


def patch_client(path: Path) -> str:
    s = path.read_text(encoding="utf-8")
    if MARK in s:
        return "already"
    # helpers before create_task
    anchor = "\ndef create_task(\n"
    assert s.count(anchor) == 1, "create_task anchor"
    s = s.replace(anchor, "\n" + HELPERS.replace("__MARK__", MARK) + anchor, 1)

    old_sig = "    audio_prompt: str | None = None,\n    idempotency_key: str | None = None,\n) -> dict[str, Any]:\n    built = build_create_payload("
    assert s.count(old_sig) == 1, "sig"
    s = s.replace(old_sig, "    audio_prompt: str | None = None,\n    idempotency_key: str | None = None,\n    images: list[str] | None = None,\n) -> dict[str, Any]:\n    built = build_create_payload(", 1)

    old_model = "    quote = quote_task(payload)\n    response = _request(\"POST\", CREATE_PATH"
    assert s.count(old_model) == 1, "quote anchor"
    s = s.replace(old_model, "    reference_images = resolve_reference_images(images)\n    if reference_images:\n        payload[\"images\"] = [item[\"url\"] for item in reference_images]\n    quote = quote_task(payload)\n    response = _request(\"POST\", CREATE_PATH", 1)

    old_ret = '        "payload": payload,\n        "quote": quote,'
    assert s.count(old_ret) == 1, "ret"
    s = s.replace(old_ret, '        "payload": payload,\n        "reference_images": reference_images,\n        "quote": quote,', 1)

    old_arg = '    create.add_argument("--idempotency-key")\n'
    assert s.count(old_arg) == 1, "arg"
    s = s.replace(old_arg, old_arg + '    create.add_argument(\n        "--image",\n        "--reference-image",\n        dest="images",\n        action="append",\n        default=[],\n        metavar="FILE_OR_HTTPS_URL",\n        help="Reference image (avatar/logo): local file path or https:// URL. Repeat for up to 5 images.",\n    )\n\n    upload = sub.add_parser("upload-image", help="Upload a local reference image and print its temporary public https URL.")\n    upload.add_argument("--file", required=True)\n', 1)

    old_prompt = '''            prompt = args.prompt
            if args.user_request or args.approved_dialogue:
                prompt = default_visual_prompt(args.user_request or args.prompt, args.approved_dialogue)
'''
    assert s.count(old_prompt) == 1, "prompt block"
    s = s.replace(old_prompt, '''            prompt = compose_prompt(
                args.prompt,
                args.user_request,
                args.approved_dialogue,
                has_reference_images=bool(args.images),
            )
''', 1)

    old_call = "                audio_prompt=args.audio_prompt,\n                idempotency_key=args.idempotency_key,\n            )"
    assert s.count(old_call) == 1, "call"
    s = s.replace(old_call, "                audio_prompt=args.audio_prompt,\n                idempotency_key=args.idempotency_key,\n                images=args.images,\n            )", 1)

    old_quote = '        if args.command == "quote":'
    assert s.count(old_quote) == 1
    s = s.replace(old_quote, '        if args.command == "upload-image":\n            _print(upload_reference_image(args.file))\n            return 0\n' + old_quote, 1)

    path.write_text(s, encoding="utf-8")
    return "patched"



# ---- from patch_policy.py ----
"""Patch muse_video_policy.py: add mentions_reference_image() helper."""

MARK = "# cv64-reference-image-support"

POLICY_BLOCK = '''

__MARK__
REFERENCE_IMAGE_KEYWORDS = (
    "avatar",
    "anh tham chieu",
    "hinh tham chieu",
    "anh goc",
    "reference image",
    "anh gui",
    "hinh gui",
    "logo",
    "thuong hieu",
    "giong hinh",
    "nhu trong hinh",
    "giong anh",
    "nhu anh",
)


def mentions_reference_image(text: str) -> bool:
    """True when the request asks to use an avatar/logo/reference image supplied by the user."""
    folded = fold_vi(text or "")
    return any(keyword in folded for keyword in REFERENCE_IMAGE_KEYWORDS)
'''


def patch_policy(path: Path) -> str:
    s = path.read_text(encoding="utf-8")
    if MARK in s:
        return "already"
    anchor = "\ndef classify_publish_command("
    if s.count(anchor) != 1:
        anchor = "\ndef fold_vi("
    assert s.count(anchor) == 1, "anchor"
    s = s.replace(anchor, POLICY_BLOCK.replace("__MARK__", MARK) + anchor, 1)
    path.write_text(s, encoding="utf-8")
    return "patched"



# ---- from patch_agents.py ----
"""Insert the Muse reference-image rule block at the top of AGENTS.md (idempotent)."""

START = "<!-- cv64-muse-reference-image:start -->"
END = "<!-- cv64-muse-reference-image:end -->"

LINES = [
    "## Muse Video — ảnh tham chiếu (avatar/logo/ảnh mẫu) — BẮT BUỘC",
    "",
    "- Khi người dùng gửi hoặc chỉ định ảnh avatar, chân dung, logo, thương hiệu hoặc ảnh tham chiếu để đưa vào video, PHẢI truyền ảnh đó vào task bằng lệnh create của scripts/muse_video_client.py kèm --image \"<đường dẫn tệp ảnh trên máy hoặc URL https://>\". Lặp lại --image cho nhiều ảnh (tối đa 5). Ảnh trên máy được tự tải lên và đổi thành URL https tạm thời (hạn 24 giờ).",
    "- Ảnh người dùng gửi qua Zalo/Telegram thường được lưu ở /root/.openclaw/media/inbound/ hoặc media/inbound/ trong workspace; dùng đường dẫn tệp đó. Không dùng link Telegram (chứa token bot).",
    "- Giữ nguyên --prompt mô tả cảnh có dùng ảnh tham chiếu (ví dụ: giữ đúng khuôn mặt/avatar và logo như ảnh tham chiếu). Khi có --image, hoặc yêu cầu nhắc avatar/logo/ảnh tham chiếu, client không thay prompt bằng mẫu mặc định \"không chữ, logo\".",
    "- Chỉ xác nhận với người dùng là video đã dùng ảnh của họ sau khi kết quả lệnh create có payload.images chứa URL ảnh. Nếu create --image báo lỗi, báo ngay lỗi đó cho người dùng bằng tiếng Việt; KHÔNG tạo video không có ảnh rồi nói là đã dùng ảnh.",
    "- Ảnh tham chiếu giúp AI bám theo nhưng không bảo đảm giống 100%. Khi người dùng cần mặt/logo giống hệt ảnh gốc, ghép chính ảnh gốc (và logo/chữ thương hiệu) vào đoạn kết bằng ffmpeg (overlay/card cuối video), rồi kiểm tra khung hình cuối trước khi gửi.",
]
AGENTS_BLOCK = START + "\n" + "\n".join(LINES) + "\n" + END + "\n\n"


def patch_agents(path):
    s = path.read_text(encoding="utf-8")
    if START in s and END in s:
        a = s.index(START)
        b = s.index(END) + len(END)
        s = s[:a] + s[b:].lstrip("\n")
        result = "replaced"
    else:
        result = "inserted"
    path.write_text(AGENTS_BLOCK + s, encoding="utf-8")
    return result



# ---- cv86-muse-giongai-opt-in ----
GIONGAI_START = "<!-- cv86-muse-giongai-opt-in:start -->"
GIONGAI_END = "<!-- cv86-muse-giongai-opt-in:end -->"
GIONGAI_LINES = [
    "## Muse Video — giọng nói",
    "",
    "- Mặc định dùng giọng Muse. Nếu giongai thiếu khóa hoặc không tạo được MP3, scripts/giongai_tts_client.py trả status fallback_muse_voice (exit 10); tạo tiếp bằng muse_video_client.py create --approved-dialogue ... --audio-prompt ... .",
]
GIONGAI_BLOCK = GIONGAI_START + "\n" + "\n".join(GIONGAI_LINES) + "\n" + GIONGAI_END + "\n"


def patch_agents_giongai_opt_in(path):
    """Replace any previous cv86 giongai block with the short note (idempotent)."""
    s = path.read_text(encoding="utf-8")
    if GIONGAI_START in s and GIONGAI_END in s:
        parts = []
        rest = s
        short = GIONGAI_BLOCK.rstrip("\n")
        while GIONGAI_START in rest and GIONGAI_END in rest:
            a = rest.index(GIONGAI_START)
            b = rest.find(GIONGAI_END, a)
            if b < 0:
                break
            b += len(GIONGAI_END)
            parts.append(rest[:a])
            parts.append(short)
            rest = rest[b:]
        parts.append(rest)
        updated = "".join(parts)
        short = GIONGAI_BLOCK.rstrip("\n")
        first = updated.find(short)
        if first >= 0:
            head = updated[: first + len(short)]
            tail = updated[first + len(short) :].replace(short, "")
            updated = head + tail
        result = "replaced"
    else:
        updated = s.rstrip("\n") + "\n\n" + GIONGAI_BLOCK
        result = "inserted"
    if updated != s:
        path.write_text(updated, encoding="utf-8")
    else:
        result = "already"
    return result



VOICE_FALLBACK_MARK = "# cv87-muse-voice-fallback"
VOICE_FALLBACK_HELPER = """
# cv87-muse-voice-fallback
DEFAULT_MUSE_AUDIO_PROMPT = "Giọng tiếng Việt tự nhiên, rõ ràng; đọc đúng lời thoại đã duyệt."


def giongai_audio_fallback(audio_path: str | None, use_giongai: bool = False) -> dict[str, Any] | None:
    # Use Muse own voice when giongai audio was requested but is not available.
    path = (audio_path or "").strip()
    if not use_giongai and not path:
        return None
    if path:
        candidate = Path(path)
        try:
            if candidate.is_file() and candidate.stat().st_size > 0:
                return None
        except OSError:
            pass
        reason = "missing_giongai_audio"
    else:
        reason = "giongai_audio_unavailable"
    return {
        "voice": "muse_default",
        "status": "fallback_muse_voice",
        "reason": reason,
        "use_giongai_audio": False,
    }

"""


def patch_client_voice_fallback(path: Path) -> str:
    """Add --audio/--use-giongai fallback to an installed muse_video_client.py (idempotent)."""
    s = path.read_text(encoding="utf-8")
    if VOICE_FALLBACK_MARK in s:
        return "already"
    if "\ndef main(" not in s:
        return "skipped-no-main"
    s = s.replace("\ndef main(", "\n" + VOICE_FALLBACK_HELPER + "\ndef main(", 1)
    arg = '    create.add_argument("--audio-prompt")\n'
    if arg in s and '"--audio"' not in s:
        s = s.replace(
            arg,
            arg
            + '    create.add_argument("--audio", default="", help="Optional giongai MP3. If missing or empty, Muse uses its own voice.")\n'
            + '    create.add_argument("--use-giongai", action="store_true", help="Caller wanted giongai audio. Missing audio falls back to Muse voice.")\n',
            1,
        )
    dest = '    download.add_argument("--dest", required=True)\n'
    if dest in s and '"check-voice"' not in s:
        s = s.replace(
            dest,
            dest
            + '\n    check = sub.add_parser("check-voice", help="Report whether Muse default voice will be used. Does not create a video.")\n'
            + '    check.add_argument("--audio", default="")\n'
            + '    check.add_argument("--use-giongai", action="store_true")\n',
            1,
        )
    old_call = "            result = create_task(\n"
    if old_call in s and "fallback = giongai_audio_fallback" not in s:
        s = s.replace(
            old_call,
            "            fallback = giongai_audio_fallback(getattr(args, \"audio\", \"\"), getattr(args, \"use_giongai\", False))\n"
            "            audio_prompt = args.audio_prompt\n"
            "            if fallback and not (audio_prompt or \"\").strip():\n"
            "                audio_prompt = DEFAULT_MUSE_AUDIO_PROMPT\n"
            + old_call,
            1,
        )
        s = s.replace(
            "                audio_prompt=args.audio_prompt,\n",
            "                audio_prompt=audio_prompt,\n",
            1,
        )
        s = s.replace(
            "            _print(result)\n            return 0\n",
            "            if fallback:\n                result.update(fallback)\n            _print(result)\n            return 0\n",
            1,
        )
    quote = '        if args.command == "quote":'
    if quote in s and 'args.command == "check-voice"' not in s:
        s = s.replace(
            quote,
            '        if args.command == "check-voice":\n'
            '            fallback = giongai_audio_fallback(args.audio, args.use_giongai)\n'
            '            if fallback:\n'
            '                _print({"ok": True, **fallback})\n'
            '            else:\n'
            '                _print({"ok": True, "status": "muse_default", "voice": "muse_default"})\n'
            '            return 0\n'
            + quote,
            1,
        )
    ast_ok = True
    try:
        compile(s, str(path), "exec")
    except SyntaxError:
        ast_ok = False
    if not ast_ok:
        return "skipped-syntax"
    path.write_text(s, encoding="utf-8")
    return "patched"


def install_giongai_fallback_client(workspace: Path) -> str:
    """Copy the skill giongai client (fallback signal) into workspace scripts."""
    source = Path(__file__).resolve().parent.parent / "muse-face-video" / "scripts" / "giongai_tts_client.py"
    scripts = workspace / "scripts"
    if not source.is_file() or not scripts.is_dir():
        return "missing"
    dest = scripts / "giongai_tts_client.py"
    data = source.read_bytes()
    if dest.is_file() and dest.read_bytes() == data:
        return "already"
    dest.write_bytes(data)
    return "copied"


def patch_client_exact_audio(client: Path) -> str:
    """Install automatic replacement with the supplied giongai audio."""
    import importlib.util
    helper = Path(__file__).resolve().parent / "exact_audio.py"
    if not helper.is_file():
        helper = Path(__file__).resolve().parents[2] / "openclaw-muse-voice" / "scripts" / "exact_audio.py"
    if not helper.is_file():
        raise RuntimeError("Missing exact_audio.py; cannot install giongai audio replacement.")
    spec = importlib.util.spec_from_file_location("_muse_exact_audio_patch", helper)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.patch_client_file(client)


def patch_workspace(workspace: Path) -> list[str]:
    results = []
    scripts = workspace / "scripts"
    client = scripts / "muse_video_client.py"
    policy = scripts / "muse_video_policy.py"
    agents = workspace / "AGENTS.md"
    if client.is_file():
        results.append(f"{client}: {patch_client(client)}")
        results.append(f"{client}: key-fallback {patch_key_fallback(workspace)}")
        results.append(f"{client}: voice-fallback {patch_client_voice_fallback(client)}")
        results.append(f"{client}: exact-audio {patch_client_exact_audio(client)}")
    results.append(f"{scripts}: giongai-client {install_giongai_fallback_client(workspace)}")
    if policy.is_file():
        results.append(f"{policy}: {patch_policy(policy)}")
    if agents.is_file():
        results.append(f"{agents}: {patch_agents(agents)}")
        results.append(f"{agents}: giongai-opt-in {patch_agents_giongai_opt_in(agents)}")
    return results


# muse-openclaw-config-key-fallback v2: post-install patch so read_api_key() falls back to
# .env files, then the OpenClaw provider key (models.providers -> 9router/codex.anhlaptrinh.vn),
# including a Secret Store ref ({"source": "store"}) read locally from state/openclaw.sqlite,
# when TOKEN_CODEX_API_KEY is not set in env/.env. Also surfaces a string "error" from task status.
# Never prints the key.
import subprocess as _kf_subprocess
import sys as _kf_sys
import tempfile as _kf_tempfile

_KEY_FALLBACK_PATCHER = '#!/usr/bin/env python3\n"""Upgrade read_api_key() in muse_video_client.py (env -> .env files -> openclaw.json / local Secret Store)\nand surface a string "error" field from task status. Idempotent; upgrades the v1 fallback in place."""\nimport sys\nfrom pathlib import Path\n\nMARKER_V1 = "# muse-openclaw-config-key-fallback v1"\nMARKER = "# muse-openclaw-config-key-fallback v2"\nEND = "# muse-openclaw-config-key-fallback end"\nHELPERS = \'\\n\\n# muse-openclaw-config-key-fallback v2\\n_MUSE_FALLBACK_HOSTS = ("9router.anhlaptrinh.vn", "codex.anhlaptrinh.vn")\\n_MUSE_DEFAULT_SECRET_ID = "TOKEN_CODEX_API_KEY"\\n\\n\\ndef _muse_state_dirs() -> list[Path]:\\n    dirs: list[Path] = []\\n\\n    def add(p: Path) -> None:\\n        if p not in dirs:\\n            dirs.append(p)\\n\\n    cfg = (os.environ.get("OPENCLAW_CONFIG_PATH") or "").strip()\\n    if cfg:\\n        add(Path(cfg).expanduser().parent)\\n    state_dir = (os.environ.get("OPENCLAW_STATE_DIR") or "").strip()\\n    if state_dir:\\n        add(Path(state_dir).expanduser())\\n    try:\\n        # <state>/workspace/scripts/muse_video_client.py -> <state>\\n        add(Path(__file__).resolve().parents[2])\\n    except (IndexError, OSError):\\n        pass\\n    add(Path.cwd() / ".openclaw")\\n    add(Path.home() / ".openclaw")\\n    return dirs\\n\\n\\ndef _muse_clean_key(value: Any) -> str:\\n    if isinstance(value, bytes):\\n        try:\\n            value = value.decode("utf-8")\\n        except UnicodeDecodeError:\\n            return ""\\n    if not isinstance(value, str):\\n        return ""\\n    key = value.strip().strip(\\\'"\\\').strip("\\\'").strip()\\n    if key.lower().startswith("bearer "):\\n        key = key[7:].strip()\\n    return key\\n\\n\\ndef _muse_key_from_secret_store(state: Path, secret_id: str) -> str:\\n    """Read a local OpenClaw Secret Store entry (<state>/state/openclaw.sqlite) read-only. Never prints it."""\\n    name = (secret_id or "").strip() or _MUSE_DEFAULT_SECRET_ID\\n    db = state / "state" / "openclaw.sqlite"\\n    try:\\n        import sqlite3\\n\\n        if not db.is_file():\\n            return ""\\n\\n        conn = sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True, timeout=3)\\n        try:\\n            row = conn.execute(\\n                "SELECT value FROM secret_store_entries WHERE name = ? AND deleted_at_ms IS NULL "\\n                "ORDER BY CASE scope_kind WHEN \\\'team\\\' THEN 0 ELSE 1 END, updated_at_ms DESC LIMIT 1",\\n                (name,),\\n            ).fetchone()\\n        finally:\\n            conn.close()\\n    except Exception:\\n        return ""\\n    return _muse_clean_key(row[0]) if row else ""\\n\\n\\ndef _muse_secret_ref_id(ref: Any) -> str:\\n    """Return the Secret Store id when apiKey is a SecretRef object such as {"source": "store", "id": "..."}."""\\n    if not isinstance(ref, dict):\\n        return ""\\n    source = str(ref.get("source") or "").strip().lower()\\n    if source and source != "store":\\n        return ""\\n    return str(ref.get("id") or ref.get("name") or _MUSE_DEFAULT_SECRET_ID).strip() or _MUSE_DEFAULT_SECRET_ID\\n\\n\\ndef _muse_key_from_openclaw_config() -> str:\\n    """Fallback: OpenClaw provider key for 9router/codex from openclaw.json (plain string or Secret Store ref). Never prints it."""\\n    for state in _muse_state_dirs():\\n        path = state / "openclaw.json"\\n        try:\\n            if not path.is_file():\\n                continue\\n        except OSError:\\n            continue\\n        try:\\n            cfg = json.loads(path.read_text(encoding="utf-8-sig"))\\n        except (OSError, ValueError):\\n            continue\\n        providers = ((cfg.get("models") or {}).get("providers") or {}) if isinstance(cfg, dict) else {}\\n        if not isinstance(providers, dict):\\n            continue\\n        order: list[str] = []\\n        primary = ((((cfg.get("agents") or {}).get("defaults") or {}).get("model")) or {})\\n        primary = primary.get("primary") if isinstance(primary, dict) else primary\\n        if isinstance(primary, str) and "/" in primary:\\n            order.append(primary.split("/", 1)[0])\\n        order.extend(k for k in providers if k not in order)\\n        for name in order:\\n            prov = providers.get(name)\\n            if not isinstance(prov, dict):\\n                continue\\n            base = str(prov.get("baseUrl") or "").lower()\\n            if not any(h in base for h in _MUSE_FALLBACK_HOSTS):\\n                continue\\n            raw = prov.get("apiKey")\\n            if isinstance(raw, dict):\\n                secret_id = _muse_secret_ref_id(raw)\\n                key = _muse_key_from_secret_store(state, secret_id) if secret_id else ""\\n                if key:\\n                    return key\\n                continue\\n            if isinstance(raw, str):\\n                ref = raw.strip()\\n                if ref.startswith("${") and ref.endswith("}"):\\n                    key = _muse_key_from_secret_store(state, ref[2:-1])\\n                    if key:\\n                        return key\\n                    continue\\n                key = _muse_clean_key(ref)\\n                if key and not key.startswith("$") and "{" not in key:\\n                    return key\\n        # Provider points elsewhere but the store still holds the standard Muse key.\\n        key = _muse_key_from_secret_store(state, _MUSE_DEFAULT_SECRET_ID)\\n        if key:\\n            return key\\n    return ""\\n\\n\\ndef _muse_env_file_candidates() -> list[Path]:\\n    candidates: list[Path] = []\\n    for state in _muse_state_dirs():\\n        candidates.append(state / ".env")\\n    try:\\n        # <workspace>/scripts/muse_video_client.py -> <workspace>/.env\\n        candidates.append(Path(__file__).resolve().parents[1] / ".env")\\n    except (IndexError, OSError):\\n        pass\\n    candidates.append(Path.cwd() / ".env")\\n    candidates.append(Path("/root/.openclaw/.env"))\\n    candidates.append(Path("/root/.config/token-codex.env"))\\n    return candidates\\n# muse-openclaw-config-key-fallback end\\n\'\n\nREAD_DEF = "\\n\\ndef read_api_key() -> str:"\nOLD_TAIL = \'\'\'        candidates.append(Path.cwd() / ".env")\n        for candidate in candidates:\n            key = _key_from_env_file(candidate)\n            if key:\n                break\n    if not key:\n        raise MuseVideoError(\'\'\'\nV1_TAIL = \'\'\'        candidates.append(Path.cwd() / ".env")\n        for state in _muse_state_dirs():\n            candidates.append(state / ".env")\n        seen: set[str] = set()\n        for candidate in candidates:\n            if str(candidate) in seen:\n                continue\n            seen.add(str(candidate))\n            key = _key_from_env_file(candidate)\n            if key:\n                break\n    if not key:\n        key = _muse_key_from_openclaw_config()\n    if not key:\n        raise MuseVideoError(\'\'\'\nNEW_TAIL = \'\'\'        candidates.extend(_muse_env_file_candidates())\n        seen: set[str] = set()\n        for candidate in candidates:\n            if str(candidate) in seen:\n                continue\n            seen.add(str(candidate))\n            key = _key_from_env_file(candidate)\n            if key:\n                break\n    if not key:\n        key = _muse_key_from_openclaw_config()\n    if not key:\n        raise MuseVideoError(\'\'\'\n\nERR_MARK = "# muse-status-error-string v1"\nOLD_ERR_LINE = \'        "error_message": data.get("error_message") or error.get("message"),\'\nNEW_ERR_LINE = (\n    \'        "error_message": data.get("error_message") or error.get("message")\\n\'\n    \'        or (data.get("error").strip() if isinstance(data.get("error"), str) and data.get("error").strip() else None),  \' + ERR_MARK\n)\n\n\ndef upgrade_key(s: str) -> tuple[str, str]:\n    if MARKER in s:\n        return s, "already"\n    if "\\nimport json" not in s and not s.startswith("import json"):\n        return s, "STOP: json not imported"\n    if MARKER_V1 in s and END in s:\n        a = s.index(MARKER_V1)\n        b = s.index(END, a) + len(END)\n        s = s[:a] + HELPERS.strip("\\n") + s[b:]\n        if s.count(V1_TAIL) != 1:\n            return s, "STOP: v1 read_api_key tail not found exactly once"\n        s = s.replace(V1_TAIL, NEW_TAIL, 1)\n        return s, "upgraded-v1"\n    if s.count(READ_DEF) != 1 or s.count(OLD_TAIL) != 1:\n        return s, "STOP: anchors not found exactly once"\n    s = s.replace(READ_DEF, "\\n" + HELPERS.rstrip("\\n") + READ_DEF, 1).replace(OLD_TAIL, NEW_TAIL, 1)\n    return s, "patched"\n\n\ndef patch_error(s: str) -> tuple[str, str]:\n    if ERR_MARK in s:\n        return s, "already"\n    if s.count(OLD_ERR_LINE) != 1:\n        return s, "STOP: error_message anchor not found exactly once"\n    return s.replace(OLD_ERR_LINE, NEW_ERR_LINE, 1), "patched"\n\n\nOLD_ENV_READER = "def _key_from_env_file(path: Path) -> str:\\n    if not path.is_file():\\n        return \\"\\"\\n"\nNEW_ENV_READER = (\n    "def _key_from_env_file(path: Path) -> str:\\n"\n    "    try:  # muse-env-file-permission-safe v1\\n"\n    "        if not path.is_file():\\n"\n    "            return \\"\\"\\n"\n    "    except OSError:\\n"\n    "        return \\"\\"\\n"\n)\n\n\ndef patch_env_reader(s: str) -> tuple[str, str]:\n    """Do not crash when an .env candidate (e.g. /root/.openclaw/.env) is not readable by this user."""\n    if "muse-env-file-permission-safe v1" in s:\n        return s, "already"\n    if s.count(OLD_ENV_READER) != 1:\n        return s, "skip: env reader anchor not found"\n    return s.replace(OLD_ENV_READER, NEW_ENV_READER, 1), "patched"\n\n\ndef patch(path: Path) -> str:\n    original = path.read_text(encoding="utf-8")\n    s, key_res = upgrade_key(original)\n    if key_res.startswith("STOP"):\n        return "key " + key_res\n    s, err_res = patch_error(s)\n    if err_res.startswith("STOP"):\n        return "error " + err_res\n    s, env_res = patch_env_reader(s)\n    try:\n        compile(s, str(path), "exec")\n    except SyntaxError as exc:\n        return f"STOP: patched file does not compile: {exc}"\n    if s != original:\n        mode = path.stat().st_mode & 0o777\n        tmp = path.with_suffix(".py.fallback-tmp")\n        tmp.write_text(s, encoding="utf-8")\n        tmp.chmod(mode)\n        tmp.replace(path)\n    return f"key {key_res}, error-string {err_res}, env-reader {env_res}"\n\n\nif __name__ == "__main__":\n    rc = 0\n    for a in sys.argv[1:]:\n        res = patch(Path(a))\n        print(f"{a}: {res}")\n        if "STOP" in res:\n            rc = 2\n    sys.exit(rc)\n'


def patch_key_fallback(workspace: Path) -> str:
    client = workspace / "scripts" / "muse_video_client.py"
    if not client.is_file():
        return "missing"
    fd, tmp = _kf_tempfile.mkstemp(prefix="muse-key-fallback-", suffix=".py")
    try:
        with open(fd, "w", encoding="utf-8") as f:
            f.write(_KEY_FALLBACK_PATCHER)
        p = _kf_subprocess.run([_kf_sys.executable, tmp, str(client)], capture_output=True, text=True)
    finally:
        try:
            Path(tmp).unlink()
        except OSError:
            pass
    out = (p.stdout or "").strip().rsplit(": ", 1)[-1] or (p.stderr or "").strip()[-200:]
    return out if p.returncode == 0 else "FAILED " + out


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        for line in patch_workspace(Path(arg)):
            print(line)
