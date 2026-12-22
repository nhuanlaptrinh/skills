---
name: openclaw-muse-video-latest
description: "Cài hoặc cập nhật Muse Video AI vào OpenClaw đã có bằng đúng module mới nhất từ repository installer_emtroly. Dùng khi cần cấu hình Muse Video 2, bot Telegram Muse, hoặc cập nhật runtime Muse theo phiên bản mới nhất trên GitHub."
---

# Muse Video AI mới nhất cho OpenClaw

Dùng skill này khi OpenClaw đã được cài và người dùng muốn thêm hoặc cập nhật Muse Video AI từ:

https://github.com/workanhlaptrinh123/installer_emtroly

## Quy tắc cập nhật nguồn

- Mỗi lần thực hiện phải chạy `scripts/install_latest_muse.py`. Script clone branch mặc định hiện tại của repo với độ sâu 1, đọc commit mới nhất, kiểm tra module `modules/beatapi-video-mcp`, rồi gọi installer chính thức trong chính commit đó.
- Không dùng bản Muse đã chép sẵn trong skill, không chép từ `/tmp/installer_emtroly`, và không dựa vào commit cũ.
- Checkout chỉ là dữ liệu tạm. Script luôn xóa checkout sau khi installer kết thúc, kể cả khi có lỗi.
- Runtime được cài từ commit vừa lấy. Khi repo có thay đổi, chạy lại skill để lấy bản mới nhất.

## Cách thực hiện

1. Xác định `openclaw.json` của OpenClaw hiện có. Có thể để script tự dò hoặc truyền `--openclaw-config`. Không tạo một OpenClaw mới để thay thế cấu hình hiện tại.
2. Chọn cách dùng Telegram.
   - Nếu người dùng muốn bot Muse riêng, truyền `--telegram-mode separate_bot` và `--bot-token`. Bot riêng mặc định chỉ cho owner đã cấu hình trong OpenClaw.
   - Nếu người dùng muốn dùng bot Telegram hiện có, truyền `--telegram-mode existing_bot`. Không yêu cầu token mới. Cấu hình hiện có được giữ và Muse dùng agent/account Muse theo installer của repo.
   - Owner ID và Group ID chỉ truyền khi người dùng cung cấp hoặc yêu cầu thay đổi. Nếu bỏ trống, installer dùng owner/group mặc định đã có trong OpenClaw.
3. API Muse dùng `https://codex.anhlaptrinh.vn/v1`, model `muse-2`, và biến bảo mật `TOKEN_CODEX_API_KEY`. Ưu tiên khóa đã có trong môi trường hoặc state OpenClaw. Nếu cần truyền khóa mới, dùng `--api-key` trong lần chạy và không ghi khóa vào skill, `openclaw.json`, log, hay tin nhắn.

4. Chạy lệnh sau, thay đường dẫn OpenClaw thật:

```bash
python3 /root/.codex/skills/openclaw-muse-video-latest/scripts/install_latest_muse.py --openclaw-config /duong/dan/openclaw.json --telegram-mode existing_bot --update
```

Với bot riêng, thay phần Telegram bằng `--telegram-mode separate_bot --bot-token <telegram-bot-token>`.

`--update` được dùng khi cập nhật module đã cài. Có thể truyền `--owner-ids`, `--group-ids`, `--telegram-config`, hoặc `--api-key` khi người dùng yêu cầu.

5. Báo lại commit đã lấy, đường dẫn OpenClaw đã cấu hình, trạng thái khóa API, và mọi lỗi restart Gateway. Installer chính thức tự tạo backup `openclaw.json` trước khi sửa và tự cài các script Muse vào state/workspace của OpenClaw.

## Hành vi Muse sau khi cài

- API tạo task dùng `POST /v1/videos/tasks` với `Idempotency-Key`, theo dõi bằng `GET /v1/videos/tasks/{task_id}`, rồi lấy MP4 từ `data.output.url`.
- Mặc định là 15 giây, tỷ lệ 9:16, 720p, có âm thanh. Thời lượng hợp lệ là 4 đến 30 giây.
- Thiếu `TOKEN_CODEX_API_KEY` thì vẫn có thể hoàn tất phần cấu hình và phải báo trạng thái chờ khóa, không đổi sang dịch vụ video khác.
- Không tạo video thật trong bước cài đặt. Chỉ xác nhận cấu hình, script runtime, agent/account và khả năng đọc credential.
