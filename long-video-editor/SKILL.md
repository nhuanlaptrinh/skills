---
name: long-video-editor
description: "Nhận nhiều video từ cùng cuộc trò chuyện, lập timeline, tạo các đoạn Muse khi cần, ghép bằng FFmpeg, gửi bản xem trước và xuất bản cuối qua Telegram hoặc Zalo. Dùng cho yêu cầu ghép video hoặc dựng video dài theo nhiều cảnh."
---

# Long Video Editor

Skill này điều phối một dự án video nhiều cảnh. Dùng `scripts/long_video_editor.py` cho các thao tác phân tích và render cục bộ. Không tạo hoặc gửi video Muse thật trước khi người dùng duyệt timeline/kịch bản. Nếu người dùng chỉ yêu cầu ghép nguyên trạng các tệp đã gửi, có thể render FFmpeg ngay sau khi xác nhận thứ tự và không cần hiểu nội dung.

## Quy trình bắt buộc

1. Thu thập tất cả video trong cùng cuộc trò chuyện. Lưu đường dẫn tuyệt đối và tạo `project.json` riêng cho cuộc hội thoại. Không đoán thứ tự nếu người dùng chưa nêu rõ, hãy hiển thị danh sách theo thứ tự nhận và hỏi xác nhận.
2. Chạy `analyze` để đọc thời lượng, kích thước, FPS, codec và audio của từng tệp. Với yêu cầu cần hiểu nội dung, chạy `inspect --output inspect/ --samples 3 ...`, xem các khung hình ở đầu/giữa/cuối và dùng pipeline STT hiện có nếu cần chép lời. Nếu chưa có transcript, vẫn được ghép nguyên trạng theo thứ tự đã xác nhận. Không tự bịa lời thoại hoặc chủ đề.
3. Lập timeline có số cảnh, nguồn, thời lượng, lời thoại, chuyển cảnh và các đoạn cần tạo bằng Muse. Nếu cần tạo đoạn Muse, soạn kịch bản cho từng cảnh và chờ người dùng duyệt toàn bộ timeline trước khi gọi API. Tuân thủ quy tắc chọn giọng và ảnh tham chiếu của các skill Muse hiện có.
4. Sau khi duyệt, tạo hoặc thu thập từng đoạn. Ghi kết quả từng cảnh vào timeline, giữ `prompt`, `task_id` và tệp đầu ra để có thể sửa riêng một cảnh.
5. Dùng `render --preview` để tạo bản xem trước. Trước khi gửi, chép/stage MP4 vào thư mục media được Gateway cho phép (ưu tiên `/root/.openclaw/media/outbound/` hoặc dùng `reliable-media-delivery prepare`), rồi kiểm tra lại file tại đường dẫn stage. Preview phải được gửi về đúng cuộc trò chuyện bằng `message` với `media` là đường dẫn tuyệt đối đã stage. Chỉ coi là gửi thành công khi có biên nhận media theo quy tắc Telegram/Zalo hiện hành.
6. Khi người dùng yêu cầu sửa, xác định đúng số cảnh hoặc `scene_id`, cập nhật riêng cảnh đó, rồi render lại. Không tạo lại các cảnh không đổi nếu có thể tái sử dụng.
7. Chỉ sau khi người dùng duyệt preview mới chạy render bản cuối và gửi đúng kênh hiện tại. Stage bản cuối vào thư mục media được Gateway cho phép trước khi gửi; không gửi trực tiếp từ đường dẫn render nếu Gateway báo `LocalMediaAccessError`. Giữ lại timeline, log và các tệp cảnh để truy vết.

## Render FFmpeg

`long_video_editor.py` chuẩn hóa các đầu vào về cùng kích thước, FPS, pixel format và audio trước khi ghép. Cách này dùng thêm CPU và dung lượng tạm nhưng ghép được video dọc/ngang và codec khác nhau. Không dùng stream copy khi đầu vào không đồng nhất. Kiểm tra dung lượng trống trước render và không chạy đồng thời nhiều render nặng trên cùng member.

```bash
python3 scripts/long_video_editor.py analyze --output project.json video1.mp4 video2.mov
python3 scripts/long_video_editor.py inspect --output inspect --samples 3 video1.mp4 video2.mov
python3 scripts/long_video_editor.py render --timeline project.json --output preview.mp4 --preview
python3 scripts/long_video_editor.py render --timeline project.json --output final.mp4
```

Timeline là JSON có dạng `{"scenes": [{"id": "scene-1", "source": "/abs/path/a.mp4"}]}`. Có thể thêm `start`, `end`, `volume`, `transition` và `label` cho từng cảnh. Mặc định render 1280x720, 30 FPS, H.264/AAC. Dùng `--width`, `--height`, `--fps` khi người dùng yêu cầu định dạng khác.

## Gửi tệp

Gửi preview và bản cuối bằng công cụ `message` của Gateway, đúng channel/account/target/thread hiện tại. Telegram dùng `channel="telegram"`, Zalo dùng `channel="zalouser"`. Luôn stage file vào `/root/.openclaw/media/outbound/` (hoặc thư mục được Gateway cho phép), điền `media` và `filename`, rồi xác minh `messageId` cùng receipt media. Nếu gặp `LocalMediaAccessError`, không lặp gửi mù; stage lại bằng `reliable-media-delivery` rồi thử một lần và báo rõ nếu vẫn lỗi.

## Giới hạn an toàn

- Không ghi API key, bot token hoặc thông tin riêng tư vào timeline, log hay câu trả lời.
- Không tự đăng lên mạng xã hội. Xuất bản ở đây nghĩa là gửi tệp cuối về cuộc trò chuyện đã yêu cầu.
- Không tự chèn nhạc, lời thoại, logo hoặc phụ đề khi chưa có trong timeline được duyệt.
- Khi Muse lỗi, chỉ thử lại cảnh lỗi theo quy tắc Muse hiện hành. Khi FFmpeg lỗi, giữ log và tệp trung gian để chẩn đoán.
