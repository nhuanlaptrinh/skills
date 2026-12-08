---
name: openclaw-session-token-rotation
description: "Tự động kiểm tra và xoay session Telegram OpenClaw theo ngưỡng token an toàn (VPS chính hoặc ngưỡng 70.000 token cho Docker member VPS trên OpenClaw >= 2026.10.6), giữ lịch sử transcript và bỏ qua phiên đang hoạt động."
---

# OpenClaw Session Token Rotation

## Khi dùng

Dùng khi một bot OpenClaw có session Telegram dài, nhiều toolResult hoặc compaction chậm, và cần xoay session trước khi chạm giới hạn context. Skill này chỉ áp dụng trên VPS chính nếu người vận hành yêu cầu; không tự động đụng member VPS.

## Project và script

- Project: `/root/Automation/openclaw/session_maintenance`
- Script: `/root/Automation/openclaw/session_maintenance/rotate_sessions_by_tokens.py`
- Wrapper có `flock`: `/root/Automation/openclaw/session_maintenance/run_rotate_sessions.sh`
- Log cron: `/root/Automation/openclaw/session_maintenance/logs/rotate_sessions.log`
- Config OpenClaw: `/root/.openclaw/openclaw.json`
- Session store của bot tài chính: `/root/.openclaw/agents/quanlychitieugd/sessions`

## Dry-run

```bash
/root/Automation/openclaw/session_maintenance/run_rotate_sessions.sh --dry-run
```

Kiểm tra bot khác hoặc prefix khác:

```bash
/root/Automation/openclaw/session_maintenance/run_rotate_sessions.sh \
  --agent <agent-id> \
  --key-prefix 'agent:<agent-id>:telegram:' \
  --threshold 50000 \
  --dry-run
```

## Chạy thật

```bash
/root/Automation/openclaw/session_maintenance/run_rotate_sessions.sh
```

Mặc định script kiểm tra mọi session Telegram của `quanlychitieugd` và xoay ở `50.000` token. Session được cập nhật trong `3` phút gần nhất được bỏ qua để tránh can thiệp lượt đang chạy.

Reset dùng Gateway RPC `sessions.reset` không kèm reason tùy biến để tương thích schema Gateway hiện hành, không gửi tin Telegram. OpenClaw giữ transcript cũ dưới dạng `*.jsonl.reset.<timestamp>` theo cơ chế archive của runtime.

## Lịch

Cron production chạy mỗi 5 phút:

```cron
*/5 * * * * /root/Automation/openclaw/session_maintenance/run_rotate_sessions.sh --threshold 50000 >> /root/Automation/openclaw/session_maintenance/logs/rotate_sessions.log 2>&1
```

## Input và output

- Input: session metadata do `openclaw sessions --agent ... --json` trả về.
- Điều kiện: key khớp prefix Telegram của agent, `totalTokens` đạt ngưỡng và session không nằm trong cửa sổ hoạt động.
- Output: log tổng số session, số candidate, số reset hoặc skip; không ghi nội dung hội thoại.
- Transcript archive: do OpenClaw tự giữ trong session directory.

## Kiểm tra và rerun

```bash
openclaw config validate
/root/Automation/openclaw/session_maintenance/run_rotate_sessions.sh --dry-run
openclaw sessions --agent quanlychitieugd --json --limit all
```

Rerun an toàn vì session vừa reset sẽ có token thấp và không đạt ngưỡng. Nếu reset lỗi, kiểm tra `openclaw-gateway.service` và chạy lại dry-run trước khi chạy thật.

## Quy tắc an toàn

- Không in, sao chép hoặc ghi bot token, API key, cookie, mật khẩu, private key hay nội dung `.env`.
- Không reset session đang hoạt động trong cửa sổ bảo vệ.
- Không ghép session theo chat ID nếu thiếu agent/account; dùng full agent/channel session-key prefix.
- Backup `openclaw.json`, session store và crontab trước khi bật lịch production.
- Không gửi tin Telegram thử thật trong quá trình kiểm tra.


---

## Xoay tự động ngưỡng 70.000 token cho Docker Member VPS (OpenClaw >= 2026.10.6)

- Runner trên host: `/root/Automation/watchdog/shared_self_healing/scripts/rotate_member_sessions_70k.py`, `rotate_zalo_sessions_70k.py` và `rotate_sessions_70k_handoff_zalo_telegram.py` (đăng ký trong `project_config.json` dưới dạng `member_<label>_sessions`).
- Trên **OpenClaw `2026.10.6+`**, `sessions.reset` giữ nguyên `sessionId` và đặt ranh giới reset (`lifecycleRevision` mới, token tươi về `0`): dùng `--reset-receipt-mode reset-boundary` (hoặc `auto`).
- Trần cắt khẩn cấp chống vòng lặp ping-pong: `--force-threshold` (mặc định `180000` tokens, đặt `0` nếu muốn tắt). Ở ngưỡng thường `70000` tokens, runner vẫn đợi phiên nghỉ đủ `--active-window-seconds` (`180` giây); nhưng khi `totalTokens` tươi vượt `180000` tokens (trước bậc giá x2 `272K` của Codex), runner ưu tiên buộc `sessions.reset` ngay lập tức (kể cả khi phiên đang trong cửa sổ hoạt động) và vẫn bảo toàn điều kiện fail-closed đối với phiên archived/incognito/stale.
- Xem đầy đủ lệnh dry-run, đăng ký watchdog và kiểm tra tại `references/member-telegram-70k-rotation.md`.
