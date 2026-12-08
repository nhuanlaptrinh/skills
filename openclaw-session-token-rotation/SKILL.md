---
name: openclaw-session-token-rotation
description: "Tự động kiểm tra và xoay session OpenClaw (70.000 token mặc định) cho Zalo Personal (zalouser), Telegram hoặc đồng thời cả 2 kênh trên Docker Member VPS (OpenClaw >= 2026.9.9, full handoff >= 2026.10.6) và OpenClaw Host VPS. Tự động nhận diện kênh từ openclaw.json, ghi handoff note 40 tin cuối trước khi xoay, có trần cắt khẩn cấp 180.000 token, giữ nguyên lịch sử transcript và bỏ qua phiên đang hoạt động."
---

# OpenClaw Session Token Rotation (70k — Zalo & Telegram)

Skill hợp nhất dùng để cài đặt, kiểm tra hoặc nâng cấp cơ chế **tự động xoay (reset) context ở ngưỡng `70.000` tokens** cho **Zalo Personal (`zalouser`)**, **Telegram** hoặc **cả 2 kênh** trong cùng một job duy nhất, đồng thời hỗ trợ xoay session trên **OpenClaw Host VPS**.

- Reset bằng RPC chính thức `sessions.reset` để mở context mới nhẹ, **không xóa lịch sử hội thoại cũ** (transcript cũ vẫn được OpenClaw lưu trữ).
- Không tốn token AI (job hạ tầng thuần Python/RPC), không gửi tin nhắn thử hay thông báo làm phiền khách hàng.

---

## 1. Docker Member VPS (Chuẩn 70.000 Tokens — Tự Nhận Diện Zalo / Telegram / Cả 2)

### Phạm vi & điều kiện

- Host Linux chạy Docker, Python 3.10+, `crontab` của `root` và Shared Watchdog Center (`/root/Automation/watchdog/shared_self_healing`).
- Hỗ trợ **OpenClaw `2026.9.9` trở lên** (`openclaw --version` trong container được dò tự động kèm kiểm tra `expectedSessionId`):
  - **Nhánh `full` (`OpenClaw >= 2026.10.6`)**: dùng runner `rotate_sessions_70k_handoff.py`, `--reset-receipt-mode auto` (xác nhận `reset-boundary` giữ nguyên `sessionId`, đổi `lifecycleRevision`, token tươi về `0`), tự lưu ghi chú bàn giao (`handoff note` 40 tin gần nhất, đã khử secret, `<= 4.5 KB`) vào `<workspace>/memory/handoff-<channel>-<kind>-<chat-id>.md` và chèn idempotent 2 rule (`openclaw-context-handoff`, `openclaw-anti-stall`, tự nâng cấp marker `zalo-*` cũ nếu có) vào `<workspace>/AGENTS.md`.
  - **Nhánh `compat` (`2026.9.9` – `2026.10.5` hoặc `--no-auto-features`)**: dùng runner `rotate_sessions_70k.py`, `--reset-receipt-mode auto` (nhận diện `sessionId` mới).
- **Tự động phát hiện kênh (`--channels auto`, mặc định)**:
  - Đọc `<member-data-dir>/.openclaw/openclaw.json`:
    - Chỉ bật **Zalo (`zalouser`)** $\rightarrow$ gắn `--key-prefix agent:<agent>:zalouser:`
    - Chỉ bật **Telegram (`telegram`)** $\rightarrow$ gắn `--key-prefix agent:<agent>:telegram:`
    - Bật **cả Zalo lẫn Telegram** $\rightarrow$ gắn đồng thời cả 2 `--key-prefix` trong **1 job duy nhất** (`member_<label>_sessions`)
  - Có thể chỉ định tường minh: `--channels both | zalo | telegram`.
- **Ngưỡng bảo vệ kép**:
  - **Ngưỡng thường (`--threshold 70000`)**: chỉ xoay khi `totalTokens >= 70000`, `totalTokensFresh=true`, không có run đang chạy và phiên đã nghỉ đủ `--idle-seconds 180` (3 phút).
  - **Trần cắt khẩn cấp (`--force-threshold 180000`, đặt `0` để tắt)**: khi `totalTokens >= 180000` (trước bậc giá x2 `272K` của Codex), ưu tiên buộc `sessions.reset` ngay (`mode=force`, không chờ hết `180s`) để cắt vòng lặp ping-pong nhóm nhưng vẫn fail-closed với phiên archived/incognito/stale.
- **Lưu ý đường dẫn `--member-data-dir`**: phải là thư mục trên host chứa trực tiếp `.openclaw/openclaw.json` và `.openclaw/state/openclaw.sqlite` (ví dụ `/root/Apps/member_vps/docker-users/data/<member>/root` nếu `HOME=/root`, hoặc `/root/Apps/member_vps/docker-users/data/<member>` nếu `HOME=/home/<member>`). Luôn đối chiếu `docker inspect` trước khi chạy.

### Dry-run (Bắt buộc chạy trước)

```bash
BASE=/root/.agents/skills/openclaw-session-token-rotation
D=/root/Apps/member_vps/docker-users/data/<member>/root   # hoặc .../data/<member> tùy mount HOME

python3 "$BASE/scripts/install.py" \
  --container user-<member> \
  --member-label <member> \
  --member-home /root \
  --member-data-dir "$D" \
  --channels auto \
  --threshold 70000 \
  --dry-run
```

### Cài mới hoặc Nâng cấp member đang chạy (`--apply`)

- **Cài mới** cho một member (mặc định lịch `* * * * *`, hoặc truyền `--cron-schedule '5-59/15 * * * *'` để giãn tải host):

```bash
python3 "$BASE/scripts/install.py" \
  --container user-<member> \
  --member-label <member> \
  --member-home /root \
  --member-data-dir "$D" \
  --channels auto \
  --threshold 70000 \
  --apply
```

- **Nâng cấp member đã có job đơn kênh cũ** (ví dụ từ chỉ Zalo hoặc chỉ Telegram lên runner gộp Zalo + Telegram + handoff, giữ nguyên lịch cron giãn tải hiện có): thêm `--upgrade` (và `--upgrade-runtime` khi cập nhật file runner dùng chung đã rà soát):

```bash
python3 "$BASE/scripts/install.py" \
  --container user-<member> \
  --member-label <member> \
  --member-home <member-home> \
  --member-data-dir "$D" \
  --channels auto \
  --upgrade \
  --dry-run
# Kiểm tra kết quả dry-run rồi đổi --dry-run thành --apply
```

### Chạy quét lẻ bằng runner (Read-only Dry-run)

```bash
python3 /root/.agents/skills/openclaw-session-token-rotation/scripts/rotate_sessions.py \
  --container user-<member> \
  --member-home <member-home> \
  --channels both \
  --threshold 70000 \
  --dry-run
```

### Input, Output và Nơi lưu file (Docker Member)

- **Input**: metadata từ `openclaw gateway call sessions.list` (và 40 tin gần nhất từ `sessions.get` khi ghi handoff note).
- **Nơi lưu cấu hình & thực thi**:
  - Runner cài tại: `/root/Automation/watchdog/shared_self_healing/scripts/rotate_sessions_70k_handoff.py` (hoặc `rotate_sessions_70k.py`).
  - Registry: `/root/Automation/watchdog/shared_self_healing/project_config.json` (key `member_<label>_sessions`).
  - Launcher: `/root/Automation/watchdog/shared_self_healing/run_project.sh`.
  - Log & Lock: `/root/Automation/watchdog/shared_self_healing/logs/member_<label>_sessions.log` và `state/member_<label>_sessions.lock`.
  - Handoff note: `<member-data-dir>/.openclaw/workspace/memory/handoff-<channel>-<kind>-<chat-id>.md` (`0600`).
  - Backup tự động trước khi ghi: `/root/_Backups/member_<label>_sessions-70k/<UTC_TIMESTAMP>/` (`openclaw.json`, snapshot nhất quán `openclaw.sqlite`, `crontab.before`, `project_config.json.before`, `AGENTS.md.before`).
- **Sheet / API ngoài**: Không ghi Google Sheet, không gọi API AI hay webhook ngoài.

### Kiểm tra Unit Test, Rerun và Rollback

```bash
BASE=/root/.agents/skills/openclaw-session-token-rotation
python3 "$BASE/scripts/test_rotation.py"
python3 "$BASE/scripts/test_installer.py"
python3 "$BASE/scripts/test_compat.py"

# Xem cron và log sau khi cài:
crontab -l | grep -A2 -B1 'member_<member>_sessions_70k'
tail -n 40 /root/Automation/watchdog/shared_self_healing/logs/member_<member>_sessions.log
```

- **Rerun thủ công** (chỉ khi chủ hệ thống yêu cầu xoay ngay): `/root/Automation/watchdog/shared_self_healing/run_project.sh member_<member>_sessions`.
- **Tạm dừng / Rollback**: Xem chi tiết tại [references/rollback.md](references/rollback.md).

---

## 2. OpenClaw Standalone Host VPS (`/root/.openclaw`)

Dùng cho các agent chạy trực tiếp trên systemd của VPS chính (không nằm trong Docker container member):

- **Project & Script**:
  - Wrapper có `flock`: `/root/Automation/openclaw/session_maintenance/run_rotate_sessions.sh`
  - Script Python: `/root/Automation/openclaw/session_maintenance/rotate_sessions_by_tokens.py`
  - Log: `/root/Automation/openclaw/session_maintenance/logs/rotate_sessions_<agent>.log`
- **Dry-run**:

```bash
/root/Automation/openclaw/session_maintenance/run_rotate_sessions.sh \
  --agent <agent-id> \
  --key-prefix 'agent:<agent-id>:telegram:' \
  --threshold 70000 \
  --dry-run
```

- **Chạy thật / Cron mẫu (mỗi 5 phút)**:

```cron
2-57/5 * * * * /root/Automation/openclaw/session_maintenance/run_rotate_sessions.sh --agent <agent-id> --key-prefix 'agent:<agent-id>:telegram:' --threshold 60000 >> /root/Automation/openclaw/session_maintenance/logs/rotate_sessions_<agent-id>.log 2>&1
```

---

## 3. Quy tắc an toàn bắt buộc

- Không in, sao chép hoặc ghi bot token, API key, cookie, mật khẩu, private key, nội dung `.env`, full `sessionId` hay nội dung chat thật vào log/báo cáo.
- Không hạ ngưỡng nghỉ `--idle-seconds` xuống dưới `180` giây cho mốc xoay thường `70.000` tokens.
- Không xóa file JSONL transcript hoặc sửa trực tiếp dòng dữ liệu trong `openclaw.sqlite`; chỉ dùng RPC `sessions.reset` chính thức.
- Không gửi tin nhắn Zalo/Telegram thử thật trong quá trình kiểm tra.
- Luôn backup trước khi sửa cron/registry và cập nhật nhật ký vận hành sau khi triển khai production.
