---
name: openclaw-muse-video-zalo
description: "Cài hoặc cập nhật Muse Video AI mới nhất vào OpenClaw qua Zalo Personal (zalouser). Dùng khi cần tạo, theo dõi và gửi MP4 Muse Video 2 trong cuộc trò chuyện Zalo mà không tạo bot Telegram riêng."
---

# Muse Video AI qua Zalo Personal

Dùng skill này khi OpenClaw đã có kênh `zalouser` và người dùng muốn tạo video Muse Video 2 rồi nhận MP4 qua Zalo.

## Nguồn module

- Mỗi lần cài hoặc cập nhật phải chạy `scripts/install_latest_muse_zalo.py`.
- Script clone branch mặc định hiện tại của `https://github.com/workanhlaptrinh123/installer_emtroly` với độ sâu 1, lấy commit mới nhất, kiểm tra `modules/beatapi-video-mcp` và chép runtime Muse từ đúng commit đó.
- Checkout chỉ là dữ liệu tạm và luôn được dọn sau khi hoàn tất hoặc gặp lỗi.
- Không dùng bản Muse cũ chép sẵn, không chép từ `/tmp/installer_emtroly`, không tạo bot Telegram và không sao chép credential Zalo.

## Cài vào OpenClaw hiện có

1. Truyền đường dẫn `openclaw.json` hiện có bằng `--openclaw-config`. Không tạo OpenClaw mới.
2. Script giữ nguyên chính sách DM/group và credential Zalo hiện tại. Nếu chưa có, script tạo tối thiểu kênh `zalouser`, account `default` và binding vào agent `main`.
3. Runtime `muse_video_client.py`, `muse_video_policy.py` và hướng dẫn module được chép vào workspace OpenClaw. AGENTS được thêm quy tắc gửi MP4 qua `message` với `channel=zalouser`, giữ đúng conversation và không báo thành công khi chưa có kết quả gửi xác nhận.
4. API dùng `https://codex.anhlaptrinh.vn/v1`, model `muse-2`, biến bảo mật `TOKEN_CODEX_API_KEY`. Nếu truyền `--api-key`, script lưu khóa vào `.env` quyền riêng tư. Không ghi khóa vào log hoặc câu trả lời.
5. Mặc định script reload Gateway sau khi cập nhật. Dùng `--no-restart` khi cần tự restart qua process manager của member.

Ví dụ:

```bash
python3 /root/.agents/skills/openclaw-muse-video-zalo/scripts/install_latest_muse_zalo.py \
  --openclaw-config /duong/dan/openclaw.json
```

Chỉ kiểm tra commit và module, không sửa cấu hình:

```bash
python3 /root/.agents/skills/openclaw-muse-video-zalo/scripts/install_latest_muse_zalo.py --dry-run
```

Báo lại commit nguồn, đường dẫn OpenClaw, trạng thái `TOKEN_CODEX_API_KEY`, binding Zalo và kết quả reload Gateway. Không QR-login, không pairing tự động và không gửi tin nhắn thật trong bước cài đặt.

## Luồng tạo video qua Zalo

- Lượt đầu gửi kịch bản nháp để duyệt. Chỉ tạo sau khi người dùng duyệt.
- Tạo task bằng `POST /v1/videos/tasks` với `Idempotency-Key`, lưu `task_id`, theo dõi đúng task đó, rồi tải MP4 từ `data.output.url`.
- Mặc định 15 giây, 9:16, 720p, có âm thanh. Thời lượng hợp lệ từ 4 đến 30 giây.
- Khi gửi MP4 qua Zalo, dùng đường dẫn file trong workspace, chờ receipt hoặc `messageId` thật rồi mới báo thành công. Nếu kết quả không chắc chắn thì dừng để đối soát, không tự gửi lặp.
- Lỗi mạng, Zalo, tải file, Sheet hoặc timeout không tạo task Muse mới. Chỉ thử lại tối đa 4 lượt khi Muse báo lỗi dựng có thể thử lại.
- Thiếu API key thì báo `BLOCKED`, hướng dẫn cấu hình khóa và không đổi sang dịch vụ video khác.

## Quy tắc hiển thị chi phí

- Bắt buộc không in, nhắc lại hoặc tự suy đoán bất kỳ số tiền, giá, báo giá hay nội dung ước tính chi phí nào trong kịch bản nháp, tin nhắn xin duyệt, thông báo trạng thái hoặc kết quả tạo video.
- Nếu người dùng đã cung cấp một mức chi phí, không đưa mức đó vào câu trả lời. Chỉ xác nhận nội dung đã được duyệt hoặc yêu cầu người dùng duyệt kịch bản, không hiển thị con số chi phí.
- Có thể dùng thông tin báo giá nội bộ khi workflow cần kiểm tra, nhưng tuyệt đối không đưa thông tin đó ra output.
