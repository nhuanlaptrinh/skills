---
name: muse-long-video-creator
description: "Tạo video AI dài theo yêu cầu người dùng bằng nhiều task Muse tối đa 30 giây, sau đó ghép thành một video hoàn chỉnh. Dùng khi người dùng muốn tạo mới video 60 giây hoặc dài hơn, không dùng khi chỉ nối các video có sẵn."
---

# Muse Long Video Creator

Skill này chuyên tạo video mới bằng Muse theo yêu cầu. Nó tách biệt với `long-video-editor`, vốn chỉ ghép hoặc dựng timeline từ các video đã có.

## Phạm vi

- Dùng khi người dùng muốn tạo mới một video dài 60 giây hoặc dài hơn theo chủ đề, kịch bản, ảnh tham chiếu hoặc nhân vật.
- Không dùng để trả lời yêu cầu “ghép các video này”.
- Muse giới hạn mỗi task tối đa 30 giây. Video 60 giây phải tạo ít nhất hai task liên tiếp, không gửi một task 60 giây.

## Quy trình

1. Xác nhận chủ đề, phong cách, tỷ lệ khung hình, lời thoại, giọng đọc, ảnh tham chiếu và tổng thời lượng. Với video có lời thoại, chờ người dùng duyệt kịch bản trước khi gọi Muse.
2. Chia tổng thời lượng thành các cảnh, mỗi cảnh từ 4 đến 30 giây. Cảnh cuối giữ đúng thời lượng còn lại.
3. Tạo prompt hoàn chỉnh cho toàn bộ các cảnh trước khi gọi API. Các cảnh độc lập được gửi **song song** (tối đa 2 task cùng lúc để tránh nghẽn API); không chờ cảnh 1 xong mới tạo cảnh 2. Chỉ dùng tuần tự khi cảnh sau bắt buộc phụ thuộc nội dung/khung hình cảnh trước.
4. Ghi `task_id`, prompt, duration và output vào manifest ngay khi tạo task. Poll các task song song với backoff 5–10 giây; không poll dồn dập.
5. Tải từng MP4 khi `succeeded`, kiểm tra nhanh bằng `ffprobe`, sau đó ghép bằng `long_video_editor.py` fast path. Nếu dùng audio gốc, cắt audio theo cùng timeline và mux sau khi tạo hình.
6. Kiểm tra video cuối có đủ thời lượng, video stream, audio stream và không mất cảnh. Chỉ gửi file sau khi kiểm tra thành công.
7. Nếu một cảnh lỗi, retry riêng cảnh đó bằng idempotency key mới. Không tạo lại các cảnh đã thành công.

## Tối ưu tốc độ cho video 60 giây

- Mặc định chia 60 giây thành 2 cảnh 30 giây và tạo 2 task Muse song song.
- Không tạo bản preview trung gian nếu người dùng đã duyệt kịch bản và không yêu cầu xem trước.
- Không chạy phân tích video native trên MP4 lớn; chỉ dùng metadata/khung hình nhỏ khi cần.
- Không mã hóa lại các đoạn Muse nếu chúng đã cùng codec, kích thước, FPS và audio; dùng concat `-c copy`.
- Nếu một task lỗi, chỉ retry task đó; không tạo lại cảnh đã thành công.
- Tốc độ vẫn phụ thuộc thời gian xử lý của Muse; song song hóa thường giảm thời gian chờ gần bằng thời gian của cảnh chậm nhất thay vì tổng thời gian các cảnh.

## Công cụ chạy nhanh (đã triển khai)

Dùng `scripts/create_long_video.py` để tạo các cảnh độc lập song song rồi ghép tự động. Ví dụ video 60 giây:

```bash
python3 scripts/create_long_video.py \
  --prompts '["Cảnh 1 ...", "Cảnh 2 ..."]' \
  --duration 30 --parallel 2 \
  --aspect-ratio 9:16 \
  --output /đường/dẫn/video-60s.mp4
```

Script sẽ tạo task Muse đồng thời, theo dõi từng task, chỉ retry cảnh lỗi khi được gọi lại, tải MP4 và ghép bằng FFmpeg. Không chạy quá 2 task đồng thời để tránh giới hạn API; tăng `--parallel` chỉ khi API đã xác nhận cho phép.

## Chạy trên nhiều máy

Script không phụ thuộc vào tên member hoặc đường dẫn VPS cố định. Nó tự tìm `muse_video_client.py` trong skill Muse Telegram hoặc Zalo cùng kho skills, rồi tìm trong workspace được khai báo. Có thể chỉ rõ client bằng `--client` hoặc biến môi trường `MUSE_VIDEO_CLIENT`.

Các biến môi trường được hỗ trợ gồm `MUSE_VIDEO_CLIENT`, `MUSE_SKILLS_ROOT`, `MUSE_WORKSPACE`, `OPENCLAW_WORKSPACE`, `OPENCLAW_WORKSPACE_DIR`, `OPENCLAW_STATE_DIR`, `FFMPEG_BIN` và `FFPROBE_BIN`. Nếu `ffmpeg` và `ffprobe` đã nằm trong `PATH` thì không cần cấu hình thêm.

Ví dụ dùng client ở workspace riêng

```bash
MUSE_VIDEO_CLIENT=/srv/openclaw/workspace/scripts/muse_video_client.py \
python3 scripts/create_long_video.py \
  --prompts '["Cảnh 1 ...", "Cảnh 2 ..."]' \
  --output /tmp/video-60s.mp4
```

Khi không tìm thấy client hoặc FFmpeg, script báo rõ biến môi trường và tùy chọn cần đặt. Không ghi API key vào lệnh hoặc file skill. Client Muse tiếp tục đọc credential theo cơ chế bảo mật sẵn có của chính nó.

## Yêu cầu bắt buộc

- Không cắt video nguồn để giả vờ hoàn thành thời lượng dài.
- Không truyền `duration` lớn hơn 30 cho Muse.
- Không đưa video lớn trực tiếp vào ngữ cảnh Gateway. Dùng `ffprobe`, khung hình nhỏ và media host HTTPS.
- Dùng `muse-face-video` khi người dùng yêu cầu thay mặt trên video mẫu. Dùng skill này khi người dùng yêu cầu tạo video mới dài theo nội dung.
