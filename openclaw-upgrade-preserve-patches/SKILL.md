---
name: openclaw-upgrade-preserve-patches
description: Nâng cấp OpenClaw (member Docker hoặc host) lên bản mới mà vẫn giữ các tùy biến đã làm — vá "đang gõ" zalouser, Zalo text delivery guard, allowlist media video/ảnh Zalo, retry upload media Zalo khi lỗi mạng, vá công cụ message bỏ qua tham số output thừa (lỗi `output must be "file" and is supported only for read and channel-list.`), cấu hình toolsBySender["*"], khối hướng dẫn trong AGENTS.md, cấu hình model/provider, plugin tùy biến, supervisord, cron xoay session. Gồm kiểm kê chỉ-đọc trước/sau, backup, áp lại bản vá theo nội dung code, kiểm tra và rollback. Dùng khi chuẩn bị nâng cấp OpenClaw hoặc khi sau nâng cấp bot mất "đang gõ", không nhận video/ảnh Zalo, mất guard gửi tin, hoặc gửi video/ảnh Zalo lỗi timeout upload, hoặc bot không gửi được tin/file vì lỗi `output must be "file"`, hoặc bot im lặng sau khi tác vụ nền chạy xong vì lượt hoàn tất nền bị chặn exec/read/message.
---

# Nâng cấp OpenClaw mà vẫn giữ các tùy biến

Skill này tổng hợp từ lần nâng **anhlaptrinhthu (VPS3) 2026.12.1 → 2026.12.12 ngày 2026-12-16**. Viết chung cho mọi VPS/member: thay `<C>` = tên container (`user-<member>`), `<HOME>` = HOME của OpenClaw trong member (thường `/root`). Bỏ `docker exec <C>` nếu OpenClaw chạy trực tiếp trên host.

## Nguyên tắc
- **Chỉ đọc** ở bước kiểm kê. Mọi restart gateway, dừng/khởi động container, nâng cấp đều **phải được chủ sở hữu đồng ý rõ ràng**.
- Không in/ghi mật khẩu, API key, token, cookie, imei, nội dung `.env`. Script kiểm kê tự che các khóa `*key*/*token*/*secret*...`.
- Tìm code theo **nội dung** (marker, import, chuỗi neo), không theo tên file có hash hay số phiên bản — tên file `monitor-XXXXXXXX.mjs` đổi theo từng bản.
- Không bao giờ gửi tin Zalo/Telegram để thử nếu chủ không yêu cầu.
- Không xóa backup trong `/root/_Backups/` hay `/root/backups/`.

## 1. Bản đồ tùy biến: cái gì bị ghi đè, cái gì còn

| # | Tùy biến | Nằm ở đâu | Nâng cấp có làm mất? | Phát hiện | Áp lại bằng |
|---|---|---|---|---|---|
| 1 | **Vá "đang gõ..." zalouser** (typing fix v2) | Code plugin `zalouser` đang chạy: file định nghĩa `sendZaloTypingEvent` (thường `dist/.setup/zalo-js-*.mjs`) | **MẤT** — plugin được cài lại thành generation mới | marker `zalouser-typing-fix v2`; log `typing start failed ... No saved Zalo session` | skill `openclaw-zalouser-typing-fix` (`--check-only` rồi áp) |
| 2 | **Zalo text delivery guard** (chia tin ≤1000, retry, watchdog 180 s) | 3 file plugin `zalouser` (send / monitor / low-level) import `<HOME>/.openclaw/tools/zalo-text-delivery-guard/guard.mjs`; bản thân `guard.mjs` nằm trong `tools/` | **Hook trong plugin MẤT**; `tools/zalo-text-delivery-guard/` còn | số file plugin import `tools/zalo-text-delivery-guard/guard.mjs` (đủ = 3) | skill `openclaw-zalo-text-delivery-guard` (`--dry-run` rồi `--apply`) |
| 3 | **Allowlist media đến của Zalo** (nhận ảnh từ `*.zadn.vn`, video từ `*.mdchat.me`) | File monitor của plugin `zalouser` (file có `saveRemoteMedia` + `hostnameAllowlist`) | **MẤT** — vá thủ công, chưa có skill riêng; bản 2026.12.12 gốc chỉ có `*.zdn.vn, *.dlfl.vn, *.flchat.vn, *.dlmd.me` | `scripts/zalo_media_allowlist_patch.py --check`; log `gateway.log`: `Blocked hostname (not in allowlist): video-stal-*.mdchat.me` / `photo-stal-*.zadn.vn`, `Failed to download Zalo video/image` | `scripts/zalo_media_allowlist_patch.py --apply` (kèm skill này) |
| 4 | Cấu hình `openclaw.json`: provider `token-codex`/khác, danh sách model, model mặc định (`agents.defaults.model`, `agents.entries.<id>.model`), fallback, `thinking`, `channels.zalouser.mediaMaxMb`, ownerAllowFrom, approvals, tools.deny, STT local | `<HOME>/.openclaw/openclaw.json` | **Thường còn** (nằm trong dữ liệu). Nhưng bản mới có thể **migrate** config, và người dùng có thể đổi model trước/sau nâng cấp → phải so sánh | `openclaw config validate`; so snapshot trước/sau | Khôi phục từ backup **chỉ các khóa bị đổi ngoài ý muốn**; không chép đè cả file nếu chủ đã đổi model sau đó. **Giá trị kỳ vọng riêng cho anhlaptrinhthu (từ 2026-12-17):** `agents.defaults.model.primary` và agent `main` primary = `token-codex/codex`; fallback defaults `[token-codex/gpt-6.2-astra, token-codex/GPT-5.6-sol]`, fallback main `[token-codex/gpt-6.2-astra, token-codex/GPT-6-sol]` (đã bỏ `token-codex/codex` khỏi fallback vì trùng primary); `messenger-anvi` = `token-codex/GPT-5.6-sol`. Gateway 2026.12.12 **tự hot-reload** thay đổi model trong config, không cần restart |
| 5 | Khối hướng dẫn trong `AGENTS.md` của workspace: `reliable-media-delivery`, `uncertain-text-delivery`, `zalo-file-delivery-order`, `zalo-buffer-file-send`, `zalo-group-session-finder-fallback`, `telegram-zalo-owner-login`, `zalo-phone-lookup-wait-continue`, `openclaw-context-handoff`, `openclaw-anti-stall`, `zalo-dm-group-member` (DM thành viên group chưa kết bạn) | `<HOME>/.openclaw/workspace/AGENTS.md` | **Còn** (dữ liệu workspace) | tìm các marker `<!-- ... -->` | cài lại skill tương ứng, ví dụ `openclaw-zalouser-dm-group-member`, `openclaw-session-token-rotation` |
| 6 | Skills của workspace / `<HOME>/.agents/skills` / `<HOME>/.openclaw/skills` | thư mục skills | **Còn** | đếm và so danh sách | chép lại từ kho skill VPS1 `/root/.agents/skills` |
| 7 | Plugin tùy biến nạp qua `plugins.load.paths` (vd `telegram-zalo-owner-login`, `duckduckgo`) | `<HOME>/.openclaw/tools/...`, `<HOME>/.openclaw/extensions/...` | **Còn file**, nhưng bản mới có thể không nạp được nếu API plugin đổi | `openclaw plugins list` / `plugins doctor`; log gateway khi khởi động | sửa plugin cho tương thích; không xóa |
| 8 | Xoay session 70k (session-token-rotation) | **Host**: cron `/etc/cron.d` hoặc crontab root → `/root/Automation/watchdog/shared_self_healing/...` | **Còn** (ngoài container), nhưng script có thể không hiểu định dạng session/receipt của bản mới | log `logs/member_<member>_sessions.log`: dòng `openclaw_version=... reset_boundary=...`, exit code 0 | skill `openclaw-session-token-rotation` |
| 9 | supervisord chạy gateway (`openclaw-gateway`, heap, env `token-codex.env`) | `/etc/supervisor/conf.d/openclaw.conf` (có thể là symlink tới `<HOME>/.openclaw/supervisor-gateway-heap.conf`) | **Còn**; lưu ý bản ≥2026.12.1 chạy `openclaw gateway run`; bản mới có thể chạy từ `<HOME>/.openclaw/git-install/releases/<id>/openclaw` thay vì `/usr/lib/node_modules/openclaw` | `supervisorctl status`; `ps -eo pid,args | grep gateway` | khôi phục file conf từ backup |
| 10 | Hạ tầng host: socat forward SSH (`ssh-forward-<member>.service`), `<HOME>/.member_pass`, disk/resource guard, dashboard/ứng dụng riêng | Host systemd, bind-mount data | **Còn** (không liên quan gói OpenClaw), chỉ mất nếu **tạo lại container từ image** | `systemctl is-active ...`, `docker inspect` mounts | theo tài liệu từng mục |
| 11 | Gói vá cũ lưu trong `<HOME>/.openclaw/patches/` (oc1110-port, zalo-typing-20261127, ...) | dữ liệu | Còn, nhưng là **bản vá cho bản cũ** — không chạy lại nguyên văn trên bản mới | — | chỉ dùng skill hiện hành ở mục 1–3 |
| 12 | **Retry upload media Zalo** (video/ảnh/file gửi đi) khi lỗi mạng tạm thời | Code plugin `zalouser` đang chạy: file có `fetchWithZaloSendContext` (thường `dist/.setup/zalo-js-*.mjs`) | **MẤT** — plugin được cài lại thành generation mới | marker `zalo-media-upload-retry v1`; `scripts/zalo_media_upload_retry_patch.py --check`; log `fetch failed` + `UND_ERR_CONNECT_TIMEOUT` hoặc `UND_ERR_SOCKET` / `other side closed` khi gửi media, rồi `Stable delivery intent is already queued` | `scripts/zalo_media_upload_retry_patch.py --apply` (kèm skill này) |
| 13 | **Lệnh `python` → Python 3** (symlink `/usr/local/bin/python` → `/usr/bin/python3`) | Hệ thống trong member/host, không thuộc gói OpenClaw | **Còn** khi chỉ nâng cấp OpenClaw; **MẤT** nếu tạo lại container/member từ image (image chỉ có `python3`) | dòng `python_command` trong `scripts/audit_customizations.py`; `scripts/ensure_python_symlink.py --check`; lỗi `python: command not found` khi bot chạy `python scripts/...` | `scripts/ensure_python_symlink.py --apply` (kèm skill này) |
| 14 | **Vá công cụ `message`: bỏ qua tham số `output` thừa** khi `action` không phải `read`/`channel-list` | Code core OpenClaw đang chạy: file trong `dist/` có chuỗi `output must be "file" and is supported only for read and channel-list.` (2026.12.12/2026.12.13 thường là `openclaw-tools-*.mjs`, tên hash đổi theo bản) | **MẤT** — core được thay bằng bản mới; cũng mất nếu tạo lại container từ image | `scripts/message_output_param_patch.py --check` (`UNPATCHED`/`ALREADY_PATCHED`/`NOT_APPLICABLE`); dòng `message_output_param` trong kiểm kê; log `<HOME>/.openclaw/logs/openclaw-<ngày UTC>.log`: `[tools] message failed: Error: output must be "file" and is supported only for read and channel-list.` (bot báo gửi file lỗi schema, tin cron/nhắc lịch không tới) | `scripts/message_output_param_patch.py --apply` (kèm skill này), rồi restart gateway khi chủ đồng ý |
| 15 | **`toolsBySender["*"]` không chặn lượt hoàn tất tác vụ nền** | `<HOME>/.openclaw/openclaw.json`: `agents.entries.<id>.tools.toolsBySender["*"]` (có thể cả `agents.defaults`) | **Thường còn** (dữ liệu cấu hình), nhưng có thể bị đổi khi migrate config hoặc khi ai đó siết quyền người lạ | dòng `tools_by_sender_wildcard` trong kiểm kê: `blocking` nếu `"*"` có `deny` chứa `group:runtime`, `group:fs`, `group:messaging`, `exec`, `read`, `message`...; log/phiên: lượt nội bộ sau khi tác vụ nền xong báo `exec/read is outside the tools this run allows`, bot im lặng không trả kết quả | Chỉ báo chủ; nếu chủ đồng ý, đổi `"*"` sang cấu hình an toàn như `{"alsoAllow": ["exec", "process", "message"]}` (giữ nguyên các khóa sender của chủ). Gateway thường tự hot-reload config |

**Bài học 2026-12-16 (anhlaptrinhthu):** sau khi nâng lên 2026.12.12, typing fix bị mất (log `typing start failed` 12:34–12:39 ICT) và guard bị mất hook; cả hai được áp lại lúc ~12:45–12:48 ICT và hiện còn. **Allowlist media (`*.zadn.vn`, `*.mdchat.me`) bị mất và chưa được áp lại.** Bản nâng cấp mới chuyển core sang `<HOME>/.openclaw/git-install/` (launcher ở `/usr/lib/node_modules/openclaw/.openclaw-launcher`), còn `npm ls -g` vẫn báo bản cũ → luôn xác định core theo **tiến trình gateway đang chạy**.

## 1b. Model mặc định kỳ vọng theo từng member
- Model mặc định là lựa chọn của chủ và **có thể đổi giữa các lần nâng cấp**; nguồn đúng luôn là snapshot kiểm kê ngay trước khi nâng cấp, cộng với chỉ đạo mới nhất của chủ.
- **anhlaptrinhthu (VPS3), từ 2026-12-17 00:19 ICT:** chủ yêu cầu đổi từ `token-codex/gemini-4-neon` sang **`token-codex/codex`** cho cả `agents.defaults.model.primary` và `agents.entries.main.model.primary`. Đã bỏ `token-codex/codex` khỏi fallback của `main`. `messenger-anvi` giữ `token-codex/GPT-5.6-sol`. Backup trước đổi: `<HOME>/.openclaw/openclaw.json.bak-20261216-1719-codex` (tên theo giờ UTC).
- Provider `token-codex` phải còn entry model `codex`. Lưu ý khi kiểm tra: ngày 2026-12-17 gọi thẳng `codex` qua endpoint của provider trả HTTP 200 nhưng trường `model` trong phản hồi là `grok-4.7` (định tuyến phía router) — báo lại chủ, không tự đổi.
- Kiểm tra: `scripts/audit_customizations.py --expect-default-model token-codex/codex --expect-main-model token-codex/codex` (chỉ dùng cho member có kỳ vọng này).
- Đổi `openclaw.json` qua `docker exec`; sau khi ghi, xem log có dòng `config hot reload applied (...)`. Nếu không có hoặc báo lỗi reload thì mới cần restart, và restart phải hỏi chủ.

## 2. Công cụ đi kèm
- `scripts/audit_customizations.py` — kiểm kê **chỉ đọc**, chạy **bên trong member**: in core đang chạy, plugin zalouser đang chạy, trạng thái mục 1–7, model (không có key), log typing và log chặn media. `--snapshot FILE` lưu JSON (đã che secret); `--compare FILE` so với snapshot trước nâng cấp, báo `LOST`, mã thoát 3 nếu mất mục nào. `--expect-default-model <id>` / `--expect-main-model <id>` so model primary hiện tại với giá trị kỳ vọng, in `MODEL-MISMATCH` và thoát 4 nếu lệch (không có kỳ vọng mặc định nào gắn cứng trong script).
- `scripts/zalo_media_allowlist_patch.py` — kiểm tra/áp/rollback allowlist media (mục 3), tìm file theo nội dung, backup `*.bak-mediaallow-<STAMP>`, `node --check`, tự khôi phục nếu lỗi. Không restart.
- `scripts/zalo_media_upload_retry_patch.py` — kiểm tra/áp/rollback retry upload media Zalo (mục 12), pure Python. Tìm file theo nội dung (`const fetchWithZaloSendContext = async` và `MESSAGE_REQUEST_PATH`), idempotent. `--check` in `STATUS: PATCHED`, `STATUS: NOT-PATCHED (WOULD-PATCH)` hoặc `STOP`. `--apply` backup rồi vá; `--rollback` khôi phục từ `--backup-dir` (mặc định `/root/_Backups/anhlaptrinhthu-zalo-media-timeout-20261226`). Chỉ thử lại POST upload `/api/(message|group)/(asyncfile|photo_original)/upload` tới `*.zalo.me` (tối đa 3 lần, connect timeout 30 s). Không thử lại request tạo tin nhắn (`asyncfile/msg`, `photo_original/send`, `sendmsg`). `node --check` trước khi thay file. Không restart.
- `scripts/ensure_python_symlink.py` — kiểm tra/tạo lệnh `python` (pure Python). Mặc định/`--check` chỉ đọc: in `[OK ]` nếu `python` chạy được và là Python 3, `[MISSING]`/`[BROKEN]` nếu thiếu hoặc symlink hỏng (thoát 1), `[WARN]` nếu `python` là Python 2 hoặc không chạy được (thoát 2). `--apply` tạo `/usr/local/bin/python` → `/usr/bin/python3` (hoặc `python3` tìm được) **chỉ khi** `python` thiếu hoặc `/usr/local/bin/python` là symlink hỏng; không bao giờ ghi đè binary thật hay symlink đang chạy được. Không restart, không gửi tin. Lý do: image member chỉ có `python3`; bot hay gõ `python scripts/muse_video_client.py ...` và lỗi `python: command not found` (anhlaptrinhthu, Demo_Rrr 2026-12-26 và Demo_Ngoc 2026-12-27).
- `scripts/message_output_param_patch.py` — kiểm tra/áp/rollback bản vá công cụ `message` (mục 14), pure Python. Tự tìm `dist/` của core **đang chạy** (tiến trình gateway, kể cả `git-install/releases/...`; nếu không thấy thì `<HOME>/.openclaw/git-install/openclaw/dist`, `/usr/lib/node_modules/openclaw/dist`, `/usr/local/lib/node_modules/openclaw/dist`), rồi tìm file `.mjs`/`.js` theo **nội dung** (chuỗi `output must be "file" and is supported only for read and channel-list.`), không theo tên file hash. Regex chấp nhận tên biến minify bất kỳ và dấu nháy/backtick, giữ nguyên chúng khi vá: `const B=L.output===\`file\`;if(L.output!==void 0&&(!B||Y!==\`read\`&&Y!==\`channel-list\`))throw ...` → `const B=L.output===\`file\`&&(Y===\`read\`||Y===\`channel-list\`);if(L.output!==void 0&&L.output!==\`file\`&&(Y===\`read\`||Y===\`channel-list\`))throw ...`. Kết quả: `output` thừa bị bỏ qua với `send` và các action khác; `read`/`channel-list` giữ nguyên kiểm tra cũ. `--check` (mặc định) và `--dry-run` chỉ đọc; `--apply` backup vào `--backup-dir` (mặc định `/root/_Backups/openclaw-message-output-param-patch/`), ghi nguyên tử, giữ quyền file, `node --check` và tự khôi phục backup nếu lỗi; `--rollback` khôi phục từ backup. In `STATUS: UNPATCHED (WOULD-PATCH)`, `STATUS: PATCHED`, `STATUS: ALREADY_PATCHED`, `STATUS: NOT_APPLICABLE` (bản cũ không có kiểm tra này) hoặc `STATUS: STOP` (cấu trúc code khác, thoát 2). `--file FILE` / `--dist DIR` để thử trên bản sao. Idempotent. Không restart.
- Kiểm kê `scripts/audit_customizations.py` có thêm hai dòng: `message_output_param` (`patched` / `unpatched` / `not_applicable`, kèm số lần lỗi trong log gần nhất) và `tools_by_sender_wildcard` (`safe`, `blocking`, `deny_other`, `no_wildcard`, `not_configured`; chỉ in tên công cụ, không in sender id hay secret). Cả hai tham gia `--snapshot`/`--compare`: bot đã vá mà sau nâng cấp thành `unpatched` sẽ báo `LOST`; `"*"` đang an toàn mà sau đó có deny chặn cũng báo `LOST`.

Đưa script vào member mà không ghi file (chạy qua stdin):
```bash
docker exec -i <C> python3 - --home <HOME> < scripts/audit_customizations.py
```

## 3. Trước khi nâng cấp (chỉ đọc + backup)
1. Xác minh đúng máy: `hostname` (VPS3 = `srv2075697`, VPS1 = `srv1771242`).
2. Ghi nhận phiên bản và vị trí code đang chạy:
   ```bash
   docker exec <C> openclaw --version
   docker exec <C> ps -eo pid,args | grep -E "gateway" | grep -v grep
   docker exec -e HOME=<HOME> <C> openclaw plugins inspect zalouser | grep -E "Version|Install path"
   ```
3. **Kiểm kê + snapshot trước nâng cấp** (lưu snapshot trên host, ví dụ `/root/_Backups/openclaw-upgrade-<member>-<UTC>/audit-pre.json`):
   ```bash
   docker exec -i <C> python3 - --home <HOME> --json < scripts/audit_customizations.py > audit-pre.json
   docker exec -i <C> python3 - --home <HOME> < scripts/audit_customizations.py     # bản tóm tắt để đọc
   ```
   Ghi lại danh sách mục đang `OK` — đó là danh sách phải còn sau nâng cấp. Hỏi/ghi lại các tùy biến riêng của member mà script chưa biết (vá tay khác) bằng cách xem `<HOME>/.openclaw/patches/`, file `*.bak*` trong plugin, và hỏi chủ.
4. Chụp trạng thái riêng cho allowlist media, retry upload media và typing:
   ```bash
   docker exec -i <C> python3 - --home <HOME> --check < scripts/zalo_media_allowlist_patch.py
   docker exec -i <C> python3 - --home <HOME> --check < scripts/zalo_media_upload_retry_patch.py
   ```
   Chụp trạng thái bản vá `message` output (mục 14) và xem dòng `tools_by_sender_wildcard` (mục 15) trong bản tóm tắt kiểm kê:
   ```bash
   docker exec -i <C> python3 - --home <HOME> --check < scripts/message_output_param_patch.py
   ```
   Kiểm tra lệnh `python` (mục 13) trong member; nếu `MISSING`/`BROKEN` thì chạy lại với `--apply`:
   ```bash
   docker exec -i <C> python3 - --check < scripts/ensure_python_symlink.py; echo exit=$?
   docker exec <C> /usr/bin/bash -c "python --version && python3 --version"
   ```
5. **Backup** (trên host, thư mục mới, quyền hạn chế):
   - `<HOME>/.openclaw/openclaw.json` (và `.last-good`), `AGENTS.md` các workspace, thư mục skills.
   - Thư mục plugin `zalouser` đang chạy + `<HOME>/.openclaw/tools/` + `extensions/`.
   - Gói core đang chạy (thư mục tìm được ở bước 2).
   - SQLite state (`<HOME>/.openclaw/state/*.sqlite`, `agents/*/agent/*.sqlite`) — dùng bản sao nhất quán (`.backup`), không copy file đang ghi nếu có thể.
   - `/etc/supervisor/conf.d/` trong member, crontab host liên quan member.
   - `tar` toàn bộ `<HOME>/.openclaw` nếu đủ đĩa.
6. Kiểm tra Node tương thích `engines` của bản đích; chính sách: chỉ bản stable `>= 2026.10.6`. Có thể tham khảo skill `nang-openclaw-member-6-10`.

## 4. Nâng cấp
- Chỉ nâng khi chủ yêu cầu; làm theo quy trình nâng cấp member hiện hành. Không nâng member khác nếu không được yêu cầu.
- Sau nâng cấp, xác định **core đang chạy thật** (tiến trình gateway) và **plugin zalouser đang chạy** (`plugins inspect`), vì bản mới có thể dùng launcher/git-install và tạo generation plugin mới.

## 5. Sau nâng cấp: kiểm kê lại và áp lại
1. So sánh:
   ```bash
   docker cp audit-pre.json <C>:/tmp/audit-pre.json
   docker exec -i <C> python3 - --home <HOME> --compare /tmp/audit-pre.json < scripts/audit_customizations.py; echo exit=$?
   docker exec <C> rm -f /tmp/audit-pre.json
   ```
   (Nếu không muốn ghi file tạm vào member: chép kết quả `--json` sau nâng cấp ra host rồi so bằng cùng script trên host với `--home` trỏ tới bản sao.)
2. Với từng mục `LOST`, áp lại theo thứ tự (mỗi skill đều dry-run/check trước):
   1. **Delivery guard** — `openclaw-zalo-text-delivery-guard` `--dry-run` → `--apply`.
   2. **Typing fix** — `openclaw-zalouser-typing-fix` `--check-only` → áp. Làm **sau** guard để backup của typing chứa bản đã có guard.
   3. **Allowlist media** — `docker exec -i <C> python3 - --home <HOME> --check < scripts/zalo_media_allowlist_patch.py`; nếu `WOULD-PATCH` thì chạy lại với `--apply`. Nếu `STOP`: cấu trúc code đã đổi, không sửa tay cho khớp; báo chủ kèm chẩn đoán.
   4. **Retry upload media Zalo** — `docker exec -i <C> python3 - --home <HOME> --check < scripts/zalo_media_upload_retry_patch.py`; nếu `WOULD-PATCH` thì chạy lại với `--apply` (đổi `--backup-dir` nếu không dùng thư mục mặc định). Nếu `STOP`: cấu trúc code đã đổi, không sửa tay cho khớp; báo chủ kèm chẩn đoán. Áp sau typing/guard để không ghi đè marker của chúng; script chỉ chèn thêm, không xóa marker khác.
   5. **Lệnh `python`** — `docker exec -i <C> python3 - --check < scripts/ensure_python_symlink.py`; nếu thoát 1 (`MISSING`/`BROKEN`) thì chạy lại với `--apply`, rồi xác nhận `docker exec <C> /usr/bin/bash -c "python --version"` trùng `python3 --version`. Không cần restart.
   6. **Vá `message` output thừa (mục 14)** — `docker exec -i <C> python3 - --home <HOME> --check < scripts/message_output_param_patch.py`; nếu `UNPATCHED (WOULD-PATCH)` thì chạy lại với `--apply` (đổi `--backup-dir` nếu cần). `NOT_APPLICABLE`: bản mới không còn kiểm tra này, không làm gì. Nếu `STOP`: cấu trúc code đã đổi, không sửa tay cho khớp; báo chủ kèm chẩn đoán. Bản vá chỉ có hiệu lực sau restart gateway (chỉ khi chủ đồng ý).
   7. **`toolsBySender["*"]` (mục 15)** — nếu dòng `tools_by_sender_wildcard` là `blocking` hoặc `--compare` báo `LOST`: báo chủ danh sách deny chặn; chỉ sửa `openclaw.json` khi chủ đồng ý (cấu hình chuẩn an toàn: `"*": {"alsoAllow": ["exec", "process", "message"]}`, giữ các khóa sender của chủ), backup trước khi sửa.
   8. **AGENTS.md / skills / plugin tùy biến** — chỉ áp lại nếu marker/thư mục bị mất.
   9. **openclaw.json** — nếu khóa model/provider/mediaMaxMb đổi ngoài ý muốn: phục hồi đúng khóa đó từ backup, giữ các thay đổi chủ đã chủ động làm.
3. Nếu skill báo `STOP`/không nhận diện được layout: **dừng**, không ép.
4. Restart gateway **chỉ khi chủ đồng ý**: `docker exec <C> supervisorctl restart openclaw-gateway`. Các bản vá plugin chỉ có hiệu lực sau restart.
5. Sau restart, kiểm tra `zalouser` đã chạy lại. Nếu `openclaw channels status` báo Zalo Personal `stopped` / `not linked` trong khi phiên vẫn còn (probe sau đó `ok`, credential chưa bị thu hồi), listener có thể đã bị bỏ qua lúc khởi động vì bước `channels.zalouser.is-linked` coi tài khoản là chưa liên kết. Không đăng nhập QR và không gửi tin Zalo. Khi chủ đồng ý, khởi động lại riêng tài khoản: `openclaw gateway call channels.start --admin --params '{"channel":"zalouser","accountId":"default"}'` (cần token gateway trong môi trường lệnh, không in token). Xác nhận `Zalo Personal default: ... linked, running, connected`.

## 6. Kiểm tra sau khi áp lại
- Chạy lại kiểm kê: mọi mục trước đây `OK` phải `OK`; `--compare` thoát 0.
- `openclaw config validate` hợp lệ; `supervisorctl status` gateway RUNNING; `openclaw channels status --probe`: Zalo Personal `connected`, Telegram `connected`.
- Typing: log `<HOME>/.openclaw/logs/openclaw-<ngày UTC>.log` không còn `typing start failed` / `No saved Zalo session` **sau** thời điểm restart; xác nhận thật bằng cách chủ/người dùng nhắn bot trên Zalo và thấy "đang gõ...".
- Media: không còn `Blocked hostname (not in allowlist)` cho `*.mdchat.me`/`*.zadn.vn` trong `<HOME>/.openclaw/gateway.log` sau restart; thử bằng video/ảnh Zalo thật chỉ khi chủ yêu cầu.
- Retry upload media: `scripts/zalo_media_upload_retry_patch.py --check` báo `STATUS: PATCHED`; sau restart, Zalo Personal `linked, running, connected`. Không gửi video thử nếu chủ không yêu cầu. Khi có lần upload lỗi mạng, log có thể có `[zalouser-media-upload-retry]`.
- Guard: `node --experimental-vm-modules --test <HOME>/.openclaw/tools/zalo-text-delivery-guard/test_guard.mjs`.
- Xoay session: log host `member_<member>_sessions.log` chạy exit 0 và nhận đúng `openclaw_version` mới.
- Model: gửi thử nội bộ không qua kênh nếu có công cụ; không gửi tin ra Zalo.
- Vá `message` output: `scripts/message_output_param_patch.py --check` báo `STATUS: ALREADY_PATCHED` (hoặc `NOT_APPLICABLE`); dòng `message_output_param` trong kiểm kê là `[OK ]`; sau restart, log không còn `[tools] message failed: Error: output must be "file"` mới. Không gửi tin thử qua bot khách nếu chủ không yêu cầu.
- `toolsBySender["*"]`: dòng `tools_by_sender_wildcard` không phải `blocking`; nếu là `blocking` thì đã báo chủ.
- Lệnh `python`: dòng `python_command` trong kiểm kê là `[OK ]` và `docker exec <C> /usr/bin/bash -c "python --version"` in cùng phiên bản với `python3 --version`.

## 7. Rollback
- Bản vá lẻ: dùng rollback của từng skill (`openclaw-zalouser-typing-fix --rollback <STAMP>`, `zalo_media_allowlist_patch.py --rollback <STAMP>`, `zalo_media_upload_retry_patch.py --rollback`, `message_output_param_patch.py --rollback` (cùng `--backup-dir` lúc áp), guard theo README của skill đó).
- Toàn bộ nâng cấp: dùng cơ chế rollback của trình cập nhật (bản `git-install` giữ `releases/.trial`/`.restore` và bản SQLite `*.pre-<build>`) hoặc khôi phục backup ở mục 3.5; rollback có dừng/khởi động gateway → cần chủ đồng ý. Không xóa backup.

## 8. Lưu ý
- Mỗi lần cập nhật plugin `zalouser` (kể cả không nâng core) đều tạo generation mới → chạy lại kiểm kê.
- Không vá các generation cũ/backup trong `.openclaw-install-backups`.
- `workspace-facebook-anvi/AGENTS.md` không có các khối Zalo là bình thường (agent Messenger).
