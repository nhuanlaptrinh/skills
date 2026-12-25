---
name: openclaw-session-token-rotation
description: "Tự động kiểm tra và xoay session OpenClaw (70.000 token mặc định) cho Zalo Personal (zalouser), Telegram hoặc đồng thời cả 2 kênh trên Docker Member VPS (OpenClaw >= 2026.9.9, full handoff >= 2026.10.6) và OpenClaw Host VPS. Tự động nhận diện kênh từ openclaw.json, ghi handoff note 40 tin cuối trước khi xoay, có trần cắt khẩn cấp 180.000 token, giữ nguyên lịch sử transcript, không bao giờ reset phiên đang bận (kể cả force) và tự gỡ lane Zalo bị kẹt do pending input user-stop."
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
  - **Trần cắt khẩn cấp (`--force-threshold 180000`, đặt `0` để tắt)**: khi `totalTokens >= 180000` (trước bậc giá x2 `272K` của Codex), ưu tiên `sessions.reset` (`mode=force`, không chờ hết `180s`) để cắt vòng lặp ping-pong nhóm nhưng vẫn fail-closed với phiên archived/incognito/stale. **Từ bản 2026-12-09, `mode=force` cũng KHÔNG reset phiên đang bận** (xem mục "Chống kẹt hàng đợi" bên dưới): phiên được hoãn (`defer`) và thử lại ở lượt cron kế tiếp (mỗi phút).
- **Chống kẹt hàng đợi (incident 2026-12-09, VPS3 `anhlaptrinhthu`, OpenClaw `2026.12.1`)**:
  - *Sự cố*: một DM Zalo gửi liên tiếp nhiều ảnh chụp màn hình (mỗi ảnh ~1,2 MB trong transcript) làm phiên phình lên `705.005` token. Runner cũ force-reset đúng lúc bot đang chạy turn, OpenClaw hủy pending input của turn đó với `end_cause=user-stop` nhưng ingress event mang tin đó vẫn `pending`. Pending input `user-stop` không được retry, nên mỗi lần giao lại đều lỗi `Pending input idempotency key conflicts with the accepted input` (log `turn-abandoned`, 29 lần, ~70 phút) và chặn mọi tin phía sau trong cùng lane. Bot im lặng với khách đó cho tới khi gỡ tay.
  - *Tín hiệu "bận"* (kiểm tra cho cả `mode=idle` lẫn `mode=force`, ngay trước khi ghi handoff và lần nữa ngay trước `sessions.reset`):
    - API `sessions.list`: `hasActiveRun`, `activeRunIds`, `status` đang chạy.
    - SQLite trong container (chỉ đọc, `mode=ro`): `agents/<agent>/agent/openclaw-agent.sqlite` bảng `session_pending_inputs` có dòng `state` chưa kết thúc (khác `cancelled/consumed/completed/failed/interrupted`) cho `session_key`; `state/openclaw.sqlite` bảng `channel_ingress_events` có dòng `status IN ('pending','claimed')` với `channel_id`/`lane_key` của phiên (ví dụ `zalouser` + `direct:<peer>`).
  - Phiên bận được ghi `defer session=… mode=force|idle reason=active_run|pending_inputs=N|ingress_unsettled=N deferred_for=Ns`, không tính vào `--max-resets-per-run`, không chặn phiên khác. Thời điểm hoãn đầu tiên lưu ở `<state-dir>/session_rotation_deferrals_<scope>.json`. Quá `--max-force-deferral-seconds` (mặc định `1800`) thì log thêm `force_deferral_exceeded … action=still_deferred` để người vận hành xem — runner vẫn không reset phiên bận.
  - Nếu probe SQLite không chạy được (container thiếu `python3`, DB thiếu): log `busy_probe=unavailable fallback=gateway_api_signals` và chỉ dùng tín hiệu API. Tắt hẳn bằng `--no-busy-probe`.
  - *Tự gỡ lane kẹt* (mỗi lượt chạy, trước khi quét): tìm pending input `state=cancelled`, `end_cause=user-stop`, `consumed_event_id IS NULL` thuộc prefix đang quản lý, nối với ingress event qua `__openclaw.transport.messageId` (`<event_id>:<ts>`); chỉ khi event đó `pending`, không bị claim, đúng lane, `last_error='turn-abandoned'` và `attempts >= --stuck-min-attempts` (mặc định `2`) thì chuyển event sang trạng thái kết thúc **giống hệt cách drain của OpenClaw dead-letter khi hết lượt retry** (`status='failed'`, `failed_reason='retry-limit-exceeded'`, xóa cột claim, giữ payload). Log `queue_repair_ok session=… event=#<hash> attempts=N`. Các tin chờ phía sau được drain tự xử lý (~3 phút/lượt), không cần restart gateway. Tin bị dead-letter (thường là 1 ảnh) không được bot trả lời. `--no-queue-repair` hoặc `--dry-run` chỉ báo cáo (`would_queue_repair`).
  - *Gỡ tay khi chưa có runner mới*: backup `state/openclaw.sqlite` bằng `sqlite3 .backup` (hoặc Python `Connection.backup`), rồi `UPDATE channel_ingress_events SET status='failed', failed_reason='retry-limit-exceeded', failed_at=<ms>, updated_at=<ms>, claim_token=NULL, claim_owner=NULL, claimed_at=NULL WHERE event_id='<id>' AND status='pending' AND claim_token IS NULL`. Không xóa pending input `cancelled` (đó đã là trạng thái kết thúc).
  - *Member lưu dữ liệu trong container/overlay* (ví dụ `dinh`): dùng `--handoff-container-dir /root/.openclaw/workspace/memory` thay cho `--handoff-dir <overlay path>` để note được ghi qua `docker exec` (bot thấy ngay, tránh trễ overlay).
- **Lưu ý đường dẫn `--member-data-dir`**: phải là thư mục trên host chứa trực tiếp `.openclaw/openclaw.json` và `.openclaw/state/openclaw.sqlite` (ví dụ `/root/Apps/member_vps/docker-users/data/<member>/root` nếu `HOME=/root`, hoặc `/root/Apps/member_vps/docker-users/data/<member>` nếu `HOME=/home/<member>`). Luôn đối chiếu `docker inspect` trước khi chạy.

- **Không reset ngang phiên đang chờ tác vụ nền (incident 2026-12-26 00:07 ICT, VPS3 `anhlaptrinhthu`, nhóm `Demo_AH`, OpenClaw `2026.12.13`)**:
  - *Sự cố*: phiên nhóm giao việc theo dõi video Muse cho subagent (`sessions_spawn`) rồi chờ. Subagent xong lúc 00:07:02 và đánh thức phiên chính để gửi MP4; lượt cron xoay phiên bắt đầu 00:06:02 reset phiên đó lúc ~00:07:19 (`abortCause: "reset"`) vì phiên chính trông "rảnh" (không có active run, đã quá 180s kể từ lần cập nhật cuối). Video đã dựng xong nhưng không được gửi vào nhóm.
  - *Guard mới* (kiểm tra cùng lúc với tín hiệu bận cũ, cả `mode=idle` lẫn `mode=force`, và kiểm tra lại ngay trước `sessions.reset`). Hoãn reset phiên cha khi:
    - `sessions.list` báo `hasActiveSubagentRun=true` hoặc `subagentRunState` đang chạy/chờ.
    - `state/openclaw.sqlite` bảng `subagent_runs` (khớp `requester_session_key` hoặc `controller_session_key` = phiên cha): subagent con đang chạy/chờ (execution chưa kết thúc), **hoặc vừa kết thúc / vừa giao kết quả về phiên cha trong `--subagent-grace-seconds` (mặc định 180s)**, hoặc kết quả còn chờ giao (`delivery.status` chưa kết thúc như `pending`) trong vòng `--subagent-pending-delivery-max-seconds` (mặc định 1800s sau khi con kết thúc; dòng `pending` cũ bị bỏ quên không chặn mãi). Subagent lồng nhau (cháu đang chạy) cũng giữ phiên gốc.
    - `task_runs` có task nền (`runtime='subagent'` hoặc có `child_session_key`) của phiên đó chưa kết thúc hoặc vừa kết thúc trong 180s.
    - `session_nodes` (agent DB) có phiên con (`parent_session_key`/`spawned_by`) đang `running` hoặc vừa hoạt động trong 180s.
    - Phiên vừa có hoạt động (`updatedAt`/`lastActivityAt`/`lastInteractionAt`) trong `--recent-activity-grace-seconds` (mặc định 120s), áp dụng cả `mode=force`.
  - Log hoãn: `defer session=… mode=idle|force tokens=… reason=SKIP:<lý do> deferred_for=Ns`, ví dụ `reason=SKIP:subagent_recent(17s)`, `reason=SKIP:subagent_running(running)`, `reason=SKIP:recent_activity(40s<120s)`.
  - *SQLite cũ trong container*: trên Ubuntu 22.04 (ví dụ `user-dinh`) Python 3.10 đi kèm SQLite 3.37 không mở được `openclaw-agent.sqlite` (`malformed database schema … near ">>"` do generated column JSON `->>`), nên probe cũ báo `busy_probe=unavailable` và bỏ qua kiểm tra pending inputs. Bản này vẫn đọc `state/openclaw.sqlite` bằng Python; nếu agent DB không mở được bằng Python thì đọc pending inputs và `session_nodes` **chỉ đọc** qua `node:sqlite` của Node trong container (log `busy_probe_notes=agent_db_via_node`). Nếu cả hai đều không đọc được: `pending_inputs_unknown`; nếu không đọc được `subagent_runs`: `subagent_probe_unavailable` — khi đó phiên được hoãn (fail-closed) thay vì reset mù.
  - Kiểm thử: `python3 scripts/test_subagent_guard.py`.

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
python3 "$BASE/scripts/test_busy_queue.py"   # hoãn phiên bận + gỡ lane kẹt (incident 2026-12-09)
python3 "$BASE/scripts/test_subagent_guard.py"   # hoãn phiên cha đang chờ tác vụ nền (incident 2026-12-26)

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
- Không xóa file JSONL transcript hoặc sửa trực tiếp dòng dữ liệu trong `openclaw.sqlite`; chỉ dùng RPC `sessions.reset` chính thức. Ngoại lệ duy nhất: bước *tự gỡ lane kẹt* ở trên (cập nhật có điều kiện 1 dòng `channel_ingress_events` theo đúng ngữ nghĩa dead-letter của OpenClaw, vì OpenClaw `2026.12.1` không có RPC tương ứng).
- Không bao giờ reset phiên đang bận (run đang chạy, pending input chưa kết thúc, ingress event `pending/claimed`), kể cả ở `mode=force`.
- Không gửi tin nhắn Zalo/Telegram thử thật trong quá trình kiểm tra.
- Luôn backup trước khi sửa cron/registry và cập nhật nhật ký vận hành sau khi triển khai production.
