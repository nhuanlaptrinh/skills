---
name: doc-video-transcript-windows
description: Đọc, chuyển lời thoại và tóm tắt video trên Windows từ link YouTube hoặc file cục bộ được cấp quyền truy cập.
---

# Đọc nội dung video trên Windows

## Mục tiêu

Khi người dùng gửi link YouTube hoặc video trên máy Windows, lấy đúng lời thoại để chép lại, tóm tắt hoặc phân tích. Không suy diễn nội dung nếu chưa lấy được transcript hay chưa đọc được file.

## Phạm vi và quyền truy cập

- Link YouTube công khai: có thể lấy phụ đề có sẵn hoặc phụ đề tự động.
- Video trên laptop: chỉ xử lý được khi agent có quyền truy cập vào file qua workspace, node/remote connection hoặc người dùng tải file lên cuộc trò chuyện.
- Không tuyên bố đã đọc video cục bộ nếu chưa kiểm tra được đường dẫn và file tồn tại.
- Không đọc, in hoặc tiết lộ thông tin proxy, cookie, token hay khóa API.

## Quy trình đọc YouTube

1. Nhận diện URL `youtube.com`, `youtu.be` hoặc YouTube Shorts.
2. Ưu tiên chạy script transcript có sẵn trong workspace:

```powershell
python scripts/youtube_transcript.py "YOUTUBE_URL"
```

Nếu workspace dùng đường dẫn tuyệt đối hoặc Python riêng, dùng Python interpreter đã cấu hình, ví dụ:

```powershell
& "C:\Path\To\Python\python.exe" "C:\Path\To\workspace\scripts\youtube_transcript.py" "YOUTUBE_URL"
```

3. Với video dài, chờ lệnh hoàn tất. Nếu cần lưu transcript:

```powershell
python scripts/youtube_transcript.py "YOUTUBE_URL" --output "output\youtube\transcript.txt"
```

4. Kiểm tra kết quả có tiêu đề, kênh, thời lượng và phần lời thoại. Nêu rõ transcript là phụ đề gốc hay phụ đề tự động nếu công cụ trả về thông tin đó.
5. Dùng transcript để trả lời, tóm tắt hoặc trích ý. Không khẳng định đã xem từng khung hình nếu thực tế chỉ đọc transcript.

## Quy trình đọc video cục bộ trên Windows

1. Kiểm tra file có tồn tại, đọc được và đúng định dạng (`.mp4`, `.mov`, `.mkv`, `.webm`...).
2. Nếu agent không truy cập được đường dẫn `C:\...`, yêu cầu người dùng tải file lên, chia sẻ qua node/remote connection hoặc gửi link có quyền truy cập.
3. Nếu đã có công cụ speech-to-text trong workspace, dùng công cụ đó để tạo transcript. Nếu cần trích audio bằng FFmpeg:

```powershell
ffmpeg -i "C:\path\video.mp4" -vn -acodec pcm_s16le -ar 16000 -ac 1 "output\video-audio.wav"
```

4. Chuyển file WAV thành văn bản bằng engine STT đã được cài đặt và được phép sử dụng (ví dụ Whisper hoặc faster-whisper). Không tự cài thêm dịch vụ trả phí hay gửi file ra ngoài nếu chưa được người dùng cho phép.
5. Kiểm tra transcript có nội dung trước khi tóm tắt. Nếu không có tiếng nói, báo rõ video không có lời thoại hoặc STT không nhận diện được.

## Xử lý lỗi

- Không có phụ đề YouTube: báo rõ không lấy được transcript và đề nghị người dùng gửi file video hoặc phụ đề.
- Script lỗi: báo nguyên văn lỗi kỹ thuật ngắn gọn, không suy đoán nội dung theo tiêu đề/mô tả.
- File cục bộ không tồn tại hoặc không có quyền: nêu đúng đường dẫn/trạng thái và yêu cầu cấp quyền hoặc tải file.
- Âm thanh kém, nhiều người nói hoặc ngôn ngữ không xác định: nêu giới hạn độ chính xác trong kết quả.

## Kết quả thành công

Một lượt xử lý được coi là thành công khi có transcript thực tế hoặc đầu ra STT đọc được, xác định được nguồn (YouTube hay file cục bộ), và phần tóm tắt/trả lời bám theo nội dung đã lấy.
