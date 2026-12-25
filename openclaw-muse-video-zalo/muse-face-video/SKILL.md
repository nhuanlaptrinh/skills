---
name: muse-face-video
description: Nhận video mẫu và ảnh khuôn mặt qua Telegram/Zalo, giao MuseAI tạo video người dẫn rồi gửi MP4 về lại cuộc trò chuyện.
---

# MuseAI tham chiếu video/ảnh (native API)

Khi người dùng muốn tạo video mới dựa trên ảnh và video tham chiếu, dùng API Muse native qua `scripts/muse_video_client.py`, **không dùng pipeline thay mặt cũ**:

```bash
python scripts/muse_video_client.py create \
  --prompt "..." --image <FILE_OR_HTTPS_IMAGE> \
  --reference-video <PUBLIC_HTTPS_MP4_OR_MOV_URL> \
  --duration 10 --idempotency-key JOB_ID
```

- Có thể lặp `--reference-video` (tối đa 5); client gửi trường chính thức `reference_videos` và thêm chỉ dẫn `@Video1`, `@Video2` theo thứ tự.
- API hiện chưa có endpoint upload video. Video tham chiếu phải là URL HTTPS công khai ổn định, Muse phải tự tải được.
- **Không dùng `cloudflared`, Quick Tunnel, localhost, URL nội bộ, hoặc đường dẫn tệp cục bộ cho video.** Các trường hợp này phải trả `BLOCKED` trước khi gọi tạo task; không tạo prompt mới rồi tuyên bố đã thay mặt.
- Ảnh cục bộ vẫn được upload qua `/videos/reference-images` như client hỗ trợ.
- Video cục bộ có thể truyền bằng `--video` khi đã cấu hình `MUSE_VIDEO_HOST_URL=https://media-host`; client sẽ upload tạm lên `/upload`, kiểm tra URL MP4 công khai rồi mới tạo task. Không dùng cloudflared.
- Chế độ giữ tiếng gốc: dùng `--audio-original` (hoặc `--audio-url` nếu đã có URL audio HTTPS). Client tách audio MP3, upload tạm lên media host, rồi gửi `reference_audios` cùng `reference_videos`; prompt yêu cầu giữ nguyên audio, giọng nói và lời thoại.
- Nếu người dùng không yêu cầu audio gốc và không cung cấp lời thoại, client tự trích khung hình, gọi model đề xuất kịch bản tiếng Việt bám video mẫu, rồi dùng lời thoại đó khi tạo task. Có thể ép hành vi này bằng `--suggest-script`.
- Nếu không có URL video công khai ổn định hoặc media host upload lỗi, báo người dùng bị chặn; không tự dựng/ghép mặt bằng FaceFusion.

Theo dõi task bằng `status`, tải MP4 khi `succeeded`, rồi gửi đúng tệp về chat. Muse vẫn hoạt động bình thường cho text-to-video hoặc prompt + ảnh không có video tham chiếu.

Hai chế độ nội dung:

1. **Giữ nguyên audio:** video mẫu + ảnh mặt + `reference_audios`; không viết lời thoại mới.
2. **AI đề xuất lời thoại:** video mẫu + ảnh mặt, không có `reference_audios`; AI phân tích các khung hình và đề xuất kịch bản trước khi tạo video.

## TTS giongai.cloud

Tạo audio lời thoại trước khi gọi Muse:

```bash
python3 scripts/giongai_tts_client.py --text "..." --gender female --output /tmp/muse-voice.mp3
```

Client dùng `GIONGAI_API_KEY`, gọi `POST /v1/text-to-speech/{voice_id}`, poll `GET /v1/history/{task_id}` và chỉ trả thành công khi có MP3 hoàn tất. Khi tạo task Muse, truyền audio này qua `reference_audios` để giữ giọng đã chọn.
