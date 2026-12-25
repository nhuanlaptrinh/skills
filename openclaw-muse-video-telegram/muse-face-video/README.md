# Muse Video Skill Pack

Gói này gồm 2 nhóm chức năng:

## 1. Tạo video Muse thường
Dùng `scripts/muse_video_client.py` để tạo video text-to-video / prompt + ảnh tham chiếu theo quy trình Muse Video 2 thông thường.

## 2. Thay khuôn mặt theo video mẫu
Dùng `scripts/muse_face_video_client.py` với:
- `--video`: video mẫu cục bộ, client tự chuẩn hóa và upload lên `MUSE_VIDEO_HOST_URL`
- `--face`: ảnh khuôn mặt cần thay
- `--audio-original`: tùy chọn tương thích, còn audio gốc của video cục bộ được giữ tự động
- với video không có audio hoặc chỉ dùng `--video-url`, cần `--audio-url` hoặc Muse sẽ tạo giọng đọc theo lời thoại
- `--duration`, `--output`, `--poll`

Ví dụ giữ audio gốc:
```bash
export MUSE_VIDEO_HOST_URL=https://media.anhlaptrinh.vn
python3 scripts/muse_face_video_client.py \
  --video /path/video-mau.mp4 \
  --face /path/anh-mat.jpg \
  --audio-original \
  --duration 21 --poll 60 \
  --output /path/video-moi.mp4
```

Lưu ý:
- Cần `TOKEN_CODEX_API_KEY` trong môi trường hoặc file `.env` cạnh script.
- Video tham chiếu phải được upload lên HTTPS công khai qua `MUSE_VIDEO_HOST_URL`; không dùng cloudflared.
- Client đã sửa kiểm tra MIME riêng cho video (`video/*`) và audio (`audio/*`), tránh lỗi MP3 bị coi là video.
- Không in tiền/chi phí trong câu trả lời hoặc tài liệu vận hành.
- Khi tạo xong MP4, kiểm tra file hợp lệ và gửi đúng file qua Telegram/Zalo bằng công cụ `message`, xác minh `messageId`/receipt media.
