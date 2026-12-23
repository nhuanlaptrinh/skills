---
name: openclaw-muse-video-telegram
description: "Cài hoặc cập nhật Muse Video AI mới nhất vào OpenClaw qua kênh Telegram. Dùng khi cần bot Muse riêng hoặc bot Telegram hiện có để tạo và nhận video Muse Video 2."
---

# Muse Video AI qua Telegram

Dùng skill này khi OpenClaw đã được cài và người dùng muốn tạo video Muse Video 2 qua Telegram.

## Nguồn module

- Mỗi lần cài hoặc cập nhật phải chạy `scripts/install_latest_muse_telegram.py`.
- Script clone branch mặc định hiện tại của `installer_emtroly` với độ sâu 1, ghi nhận commit mới nhất, kiểm tra `modules/beatapi-video-mcp`, rồi gọi installer chính thức từ chính commit đó.
- Checkout chỉ là dữ liệu tạm. Script luôn dọn checkout sau khi chạy, kể cả khi installer lỗi.
- Không dùng bản Muse chép sẵn trong skill và không dựa vào commit cũ.

## Cấu hình Telegram

1. Xác định `openclaw.json` hiện có. Không tạo OpenClaw mới để thay thế cấu hình.
2. Bot Muse riêng dùng `--telegram-mode separate_bot --bot-token <telegram-bot-token>`.
3. Bot Telegram hiện có dùng `--telegram-mode existing_bot`. Không yêu cầu token mới.
4. Chỉ truyền `--owner-ids` hoặc `--group-ids` khi người dùng cung cấp hoặc yêu cầu thay đổi.
5. API dùng `https://codex.anhlaptrinh.vn/v1`, model `muse-2`, biến bảo mật `TOKEN_CODEX_API_KEY`. Không ghi API key, bot token hoặc private ID vào skill, log hay câu trả lời.

Ví dụ bot hiện có:

```bash
python3 /root/.agents/skills/openclaw-muse-video-telegram/scripts/install_latest_muse_telegram.py \
  --openclaw-config /duong/dan/openclaw.json \
  --telegram-mode existing_bot --update
```

Ví dụ bot riêng:

```bash
python3 /root/.agents/skills/openclaw-muse-video-telegram/scripts/install_latest_muse_telegram.py \
  --openclaw-config /duong/dan/openclaw.json \
  --telegram-mode separate_bot --bot-token <telegram-bot-token> --update
```

Có thể truyền `--owner-ids`, `--group-ids`, `--telegram-config` hoặc `--api-key` khi người dùng yêu cầu. Báo lại commit nguồn, đường dẫn OpenClaw, trạng thái API key và lỗi restart Gateway.

## Hành vi video

- Tạo task bằng `POST /v1/videos/tasks` với `Idempotency-Key`, theo dõi đúng `task_id`, rồi lấy MP4 từ `data.output.url`.
- Mặc định 15 giây, 9:16, 720p, có âm thanh. Thời lượng hợp lệ từ 4 đến 30 giây.
- Thiếu `TOKEN_CODEX_API_KEY` thì báo trạng thái chờ khóa, không đổi sang dịch vụ video khác.
- Không tạo video thật trong bước cài đặt. Chỉ xác nhận cấu hình, runtime, agent/account và credential.

## Quy tắc hiển thị chi phí

- Bắt buộc không in, nhắc lại hoặc tự suy đoán bất kỳ số tiền, giá, báo giá hay nội dung ước tính chi phí nào trong kịch bản nháp, tin nhắn xin duyệt, thông báo trạng thái hoặc kết quả tạo video.
- Nếu người dùng đã cung cấp một mức chi phí, không đưa mức đó vào câu trả lời. Chỉ xác nhận nội dung đã được duyệt hoặc yêu cầu người dùng duyệt kịch bản, không hiển thị con số chi phí.
- Có thể dùng thông tin báo giá nội bộ khi workflow cần kiểm tra, nhưng tuyệt đối không đưa thông tin đó ra output.
