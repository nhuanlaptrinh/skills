---
name: openclaw-zalouser-dm-group-member
description: "Cho bot OpenClaw + Zalo Personal (zalouser) nhắn riêng (DM) cho thành viên trong group Zalo dù người đó chưa kết bạn, bằng cách lấy userId của thành viên từ danh sách thành viên group và gửi với threadId rõ ràng. Cài idempotent một khối hướng dẫn có marker vào workspace AGENTS.md qua docker exec (hỗ trợ HOME bind-mount lẫn dữ liệu nằm trong container), có dry-run, check, backup và rollback; không cần restart gateway."
---

# OpenClaw Zalo User — DM thành viên group chưa kết bạn

Skill này cài một khối hướng dẫn (`<!-- zalo-dm-group-member:start -->` … `<!-- zalo-dm-group-member:end -->`) vào `<workspace>/AGENTS.md` của một member Docker chạy OpenClaw + `zalouser`. Khối này dạy bot: khi được yêu cầu "nhắn riêng cho @X" trong group, đừng chỉ tra danh sách bạn bè; hãy lấy **userId Zalo** của X từ danh sách thành viên group rồi gửi DM với **`threadId` rõ ràng**.

- Chỉ sửa `AGENTS.md` của workspace (hướng dẫn cho model). Không sửa plugin, config, credentials, cron.
- **Không cần restart gateway**: `AGENTS.md` được nạp vào system prompt ở lượt kế tiếp.
- Nội dung chuẩn của khối: [`assets/agents-md-dm-group-member.md`](assets/agents-md-dm-group-member.md) (đúng nội dung đã áp dụng trên `anhlaptrinhthu` ngày 08/12/2026, dùng placeholder `<GROUP_ID>`/`<USER_ID>`, không chứa ID riêng của member nào).

## Khi nào dùng

- Bot không nhắn riêng được cho một thành viên group vì người đó **không có trong danh sách bạn bè** của tài khoản Zalo bot.
- Bot gọi công cụ `zalouser` action `friends` với tên người đó và nhận `[]`.
- Lỗi gửi `No saved Zalo session for profile "<tên người>"`.
- Guard tin nhắn ghi `send_started` rồi `send_failed … classification:"unknown"` chỉ sau ~2 ms, và tool trả `Zalo chưa xác nhận gửi phần 1/1 (unknown_after_send)`.
- Trong group thấy bot "đang soạn tin..." vài phút rồi mới trả lời kiểu "em chưa tìm thấy hồ sơ bạn bè khớp… anh gửi giúp em số điện thoại".

## Nguyên nhân gốc

1. **Đặt tên người vào `profile`.** Với công cụ `zalouser`, `profile` là tên hồ sơ đăng nhập Zalo của bot (mặc định `default`), không phải người nhận. Điền tên người vào đó làm lệnh gửi lỗi ngay trong máy (`No saved Zalo session for profile …`) trước khi tới Zalo — vì vậy lỗi xuất hiện sau ~2 ms và không có DM nào được gửi.
2. **Thiếu `threadId`.** Người nhận phải truyền qua `threadId` (công cụ `zalouser`) hoặc `target="user:<USER_ID>"` (công cụ `message`). Nếu thiếu, công cụ `zalouser` lấy đích là cuộc trò chuyện hiện tại (group).
3. **Chỉ tra bạn bè.** `zalouser` action `friends` chỉ tìm trong danh sách bạn bè; người chưa kết bạn luôn trả `[]`.
4. **Công cụ agent `zalouser` không có action liệt kê thành viên group.** Nó chỉ có `send, image, link, friends, groups, me, status`. Plugin có sẵn `directory.listGroupMembers` (zca-js `getGroupInfo` + `getGroupMembersInfo`) nhưng chỉ gọi được qua CLI `openclaw directory groups members`. Context tin nhắn đến cũng không kèm userId của người được @mention.

## Cách khắc phục

Khối hướng dẫn yêu cầu bot:

1. Không coi `friends` = `[]` là "không tìm thấy người".
2. Lấy GROUP_ID từ session key hiện tại `agent:main:zalouser:group:<GROUP_ID>` (hoặc `chat_id` trong Conversation info), rồi chạy bằng exec:
   `openclaw directory groups members --channel zalouser --group-id <GROUP_ID> --json`
   và so khớp tên hiển thị với người được @.
3. Gửi DM bằng userId số: `zalouser {"action":"send","threadId":"<USER_ID>","isGroup":false,"message":"…"}` hoặc `message action="send" channel="zalouser" target="user:<USER_ID>"`.
4. Không bao giờ điền tên người vào `profile`; luôn truyền `threadId` rõ ràng.
5. Chỉ báo đã gửi khi có `messageId`/biên nhận; sau đó báo lại kết quả trong group.

## Cài đặt

Chạy trên host của VPS có Docker (Python 3.10+). Mọi thao tác đọc/ghi `AGENTS.md` đều đi qua `docker exec` bên trong container, **không ghi qua đường dẫn bind-mount trên host hay overlay `/proc/<pid>/root`** (bài học từ member `dinh`: ghi qua overlay có thể bị container thấy trễ). Vì vậy cùng một lệnh dùng được cho cả HOME bind-mount và dữ liệu nằm trong container; installer chỉ báo `data_location=bind-mount|in-container` để tham khảo.

```bash
SKILL=/root/.agents/skills/openclaw-zalouser-dm-group-member

# 1. Kiểm tra (chỉ đọc)
python3 "$SKILL/scripts/install.py" --container user-<member> --member-home /root --check

# 2. Xem trước thay đổi (mặc định là dry-run)
python3 "$SKILL/scripts/install.py" --container user-<member> --member-home /root --dry-run

# 3. Áp dụng
python3 "$SKILL/scripts/install.py" --container user-<member> --member-home /root --apply
```

Tùy chọn:

| Tùy chọn | Ý nghĩa |
|---|---|
| `--container user-<member>` | Bắt buộc. Container member. |
| `--member <label>` | Nhãn member ghi vào manifest (mặc định bỏ tiền tố `user-`). |
| `--member-home /root` | HOME của OpenClaw bên trong container (mặc định `/root`). |
| `--workspace <path>` | Workspace bên trong container nếu khác `<member-home>/.openclaw/workspace`. |
| `--backup-root /root/_Backups` | Thư mục backup **bên trong container**. |
| `--check` | Báo `installed` (exit 0), `not-installed` hoặc `outdated` (exit 1). Không ghi gì. |
| `--dry-run` | Mặc định. In kế hoạch `installed`/`updated`/`unchanged`. |
| `--apply` | Ghi khối hướng dẫn (thêm vào cuối, hoặc thay tại chỗ nếu đã có marker). |
| `--rollback` | Xem trước việc khôi phục từ backup (mặc định backup mới nhất có `manifest.json`). |
| `--rollback-apply` | Cùng `--rollback`: thực sự khôi phục. |
| `--backup <dir>` | Backup cụ thể để rollback. |
| `--force` | Cho phép apply khi thiếu lệnh directory, hoặc rollback khi `AGENTS.md` đã bị sửa sau khi cài. |
| `--skip-directory-check` | Bỏ qua bước dò `openclaw directory groups members`. |

Hành vi idempotent:

- Chưa có marker → thêm khối vào cuối file, cách nội dung trước một dòng trống.
- Đã có đúng một cặp marker và nội dung trùng bản chuẩn → `unchanged`, không tạo backup.
- Đã có marker nhưng nội dung khác (bản cũ) → thay tại chỗ giữa marker, giữ nguyên phần còn lại của file.
- Marker lệch/trùng lặp → dừng, báo lỗi, không ghi.

Khi `--apply` có thay đổi, backup nằm trong container tại `/root/_Backups/zalo-dm-nonfriend-<UTC ts>/`: `AGENTS.md.before` và `manifest.json` (đường dẫn, sha256 trước/sau, thời điểm). Giữ nguyên quyền của `AGENTS.md`; chủ sở hữu giữ nguyên khi tiến trình trong container có quyền đổi.

Installer cũng chạy `openclaw directory groups members --help` trong container (chỉ đọc) để xác nhận lệnh tra thành viên group có trên phiên bản OpenClaw đó; nếu không có sẽ cảnh báo và chặn `--apply` trừ khi có `--force`. Đã kiểm tra có trên OpenClaw `2026.12.1`.

## Kiểm tra

```bash
python3 "$SKILL/scripts/install.py" --container user-<member> --check
docker exec user-<member> grep -c "zalo-dm-group-member" /root/.openclaw/workspace/AGENTS.md   # kỳ vọng 2
docker exec user-<member> timeout 90 openclaw directory groups members --channel zalouser --group-id <GROUP_ID> --json
```

Kiểm thử thực tế (chỉ khi owner yêu cầu): nhờ owner yêu cầu bot trong một group "nhắn riêng cho @X" với X chưa kết bạn; xem transcript session group xem bot có gọi directory members và gửi với `threadId=<USER_ID>` hay không, và kiểm tra biên nhận `messageId`.

Chạy test offline của installer:

```bash
python3 -B "$SKILL/scripts/test_install.py"
```

## Rollback

```bash
python3 "$SKILL/scripts/install.py" --container user-<member> --rollback                 # xem trước
python3 "$SKILL/scripts/install.py" --container user-<member> --rollback --rollback-apply # khôi phục
```

Rollback khôi phục `AGENTS.md.before` từ backup. Nếu `AGENTS.md` đã thay đổi sau lần cài (sha256 khác `sha256_after`), rollback dừng lại; xem lại rồi thêm `--force` nếu vẫn muốn khôi phục. Trước khi khôi phục, bản hiện tại được lưu vào `/root/_Backups/zalo-dm-nonfriend-rollback-<UTC ts>/`. Không cần restart.

## Lưu ý

- **Quyền riêng tư của người lạ vẫn có thể chặn DM.** Zalo cho gửi tin cho người chưa kết bạn trừ khi người nhận chặn tin nhắn từ người lạ. Nếu Zalo từ chối hoặc không có biên nhận, bot phải báo đúng là chưa xác nhận được, không tự gửi lại.
- Lệnh `openclaw directory groups members` mất khoảng **30–40 giây** (khởi động CLI + gọi Zalo); đó là bình thường.
- `unknown_after_send` chỉ nghĩa là không có biên nhận chắc chắn; với lỗi này nó xảy ra trong máy do sai `profile`, không phải do Zalo xử lý tin người lạ khác đi.
- Không in cookie, imei, token hay nội dung credentials khi kiểm tra.
