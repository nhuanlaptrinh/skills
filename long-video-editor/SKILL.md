---
name: long-video-editor
description: "Ghép và dựng timeline từ các video đã có bằng FFmpeg. Dùng khi người dùng yêu cầu nối, cắt, sắp xếp hoặc xuất bản nhiều video. Không dùng để tạo video AI mới theo chủ đề."
---

# Long Video Editor

Skill này chỉ xử lý hậu kỳ cục bộ từ các tệp video đã có. Nó không gọi Muse để tự tạo nội dung mới.

## Quy trình

1. Thu thập video, xác nhận thứ tự và các điểm cắt.
2. Dùng `scripts/long_video_editor.py analyze` để kiểm tra thời lượng, kích thước, FPS, codec và audio.
3. Nếu chỉ nối nguyên trạng, dùng đường nhanh concat `-c copy` khi các stream tương thích.
4. Nếu thông số khác nhau hoặc có cắt đoạn, dùng nhánh chuẩn hóa FFmpeg.
5. Kiểm tra MP4 cuối bằng `ffprobe`, gồm thời lượng, video stream và audio stream.
6. Stage file vào thư mục media được Gateway cho phép rồi mới gửi.

## Chạy trên nhiều máy

Script dùng `ffmpeg` và `ffprobe` từ `PATH`. Có thể chỉ rõ binary bằng biến môi trường `FFMPEG_BIN`, `FFPROBE_BIN` hoặc bằng tùy chọn `--ffmpeg`, `--ffprobe` đặt trước lệnh con.

Ví dụ khi máy cài FFmpeg ở thư mục riêng

```bash
FFMPEG_BIN=/opt/ffmpeg/bin/ffmpeg \
FFPROBE_BIN=/opt/ffmpeg/bin/ffprobe \
python3 scripts/long_video_editor.py analyze --output timeline.json input.mp4
```

## Phân biệt với tạo video AI dài

Nếu người dùng muốn tạo mới video 60 giây hoặc dài hơn theo chủ đề, chuyển sang `muse-long-video-creator`. Skill đó chia nội dung thành các cảnh Muse tối đa 30 giây rồi ghép các cảnh đã tạo.
