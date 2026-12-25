---
name: muse-face-video
description: Nhận video mẫu và ảnh khuôn mặt qua Telegram/Zalo, giao MuseAI tạo video người dẫn rồi gửi MP4 về lại cuộc trò chuyện.
---

# MuseAI video (native API)

Chọn đúng pipeline theo đầu vào:

1. **Có video mẫu + ảnh khuôn mặt mới (thay mặt MC):** cũng bắt buộc qua
   bước duyệt kịch bản. Trước khi gọi API, phải gửi lại cho anh bản kịch bản/
   lời thoại sẽ dùng trong video để anh xác nhận hoặc sửa; **chưa tạo task khi
   chưa được duyệt**. Sau khi duyệt mới dùng `scripts/muse_face_video_client.py`.
   Nếu video mẫu có audio, kịch bản gửi duyệt là nội dung để anh xác nhận (hoặc
   bản chép lời do trợ lý đọc từ video), nhưng vẫn phải giữ nguyên audio gốc;
   không cho Muse tạo lại lời thoại/giọng nói.
2. **Không có video mẫu (tạo video mới từ prompt/ảnh):** vẫn phải qua bước
   duyệt kịch bản như commit cũ của skill. Trợ lý tự soạn một kịch bản tiếng
   Việt ngắn phù hợp, gửi bản nháp cho anh duyệt và **chưa được gọi API/chưa
   tạo task**. Chỉ sau khi anh duyệt mới dùng `scripts/muse_video_client.py`
   với `--approved-dialogue` đúng nguyên văn. Pipeline này bật audio để nhân
   vật nói lời thoại đã duyệt; chỉ tắt audio khi anh yêu cầu im lặng.

## Thay mặt theo video mẫu

```bash
python scripts/muse_face_video_client.py \
  --video <VIDEO_MAU_LOCAL> --face <ANH_MAT_LOCAL> \
  --output <VIDEO_DAU_RA.mp4>
```

### Quy trình duyệt bắt buộc (có video mẫu)

1. Đọc video mẫu và soạn bản kịch bản/lời thoại ngắn (nếu có tiếng thì chép
   đúng nội dung nghe được; nếu không nghe rõ thì hỏi anh xác nhận, không tự
   bịa). Gửi bản nháp cho anh duyệt hoặc sửa.
2. Chưa gọi `muse_face_video_client.py`, chưa upload và chưa tạo task trước khi
   anh xác nhận. Nếu anh yêu cầu sửa, gửi bản nháp mới và tiếp tục chờ duyệt.
3. Sau khi duyệt mới chạy client. Với video có audio, luôn truyền/giữ audio
   gốc và ghép lại nguyên bản; bản kịch bản đã duyệt chỉ là bước xác nhận,
   không được dùng để thay giọng/lời nói gốc.

- Với video cục bộ, client upload qua `MUSE_VIDEO_HOST_URL`, tách audio gốc,
  gửi `reference_audios`, tắt audio sinh mới và ghép lại audio gốc nguyên bản.
- Có thể dùng `--audio-original`/`--audio-url` khi cần chỉ rõ audio gốc.
- Nếu video không có audio, chỉ sau khi anh duyệt kịch bản mới dùng
  `--suggest-script`/`--dialogue` để tạo lời thoại.
- Không dùng `cloudflared`, URL nội bộ, FaceFusion hoặc pipeline generic cho
  trường hợp video mẫu + ảnh mặt.

## Tạo video mới không có video mẫu

```bash
python scripts/muse_video_client.py create \
  --prompt "MC giới thiệu sản phẩm ..." --image <FILE_OR_HTTPS_IMAGE> \
  --duration 10 --idempotency-key JOB_ID
```

### Quy trình duyệt bắt buộc (không có video mẫu)

1. Lượt đầu: gửi **01 bản kịch bản nháp** (chủ đề, lời thoại, thời lượng/cảnh)
   và hỏi anh duyệt hoặc sửa. Không gọi `create`, không tạo task trước khi có
   xác nhận duyệt.
2. Khi anh duyệt: giữ nguyên lời thoại đã duyệt, gọi ví dụ:
   `python scripts/muse_video_client.py create --prompt "..." --approved-dialogue "..." --image <FILE_OR_HTTPS_IMAGE> ...`.
3. Client gửi `generate_audio=true`; Muse phải đọc đúng lời thoại đã duyệt,
   không tự thay nội dung và không tạo video câm.
4. Nếu anh yêu cầu sửa, gửi lại một bản nháp mới và chờ duyệt; không tạo video
   ở giữa các vòng sửa.

Theo dõi task bằng `status`, tải MP4 khi `succeeded`, rồi gửi đúng tệp về chat.


## TTS giongai.cloud cho video Muse

Khi video có lời thoại, tạo MP3 trước bằng `giongai_tts_client.py`, sau đó truyền audio qua `reference_audios` khi tạo task Muse. API key chỉ đọc từ biến môi trường `GIONGAI_API_KEY` hoặc `XI_API_KEY`.

```bash
python3 scripts/giongai_tts_client.py --text "..." --gender female --output /tmp/muse-voice.mp3
```

Client dùng API bất đồng bộ của `https://api.giongai.cloud`, poll đến khi hoàn tất và tải `result.audio_url`. Không ghi API key vào skill, log, prompt hoặc tin nhắn.


## Bắt buộc chọn giọng đọc trước khi tạo video

Với mọi video có lời thoại, trước khi gọi TTS hoặc tạo task Muse, phải hỏi người dùng chọn **giọng nam** hoặc **giọng nữ**. Không tự chọn giọng mặc định khi người dùng chưa trả lời.

- Nếu người dùng chọn nam, chạy TTS với `--gender male`.
- Nếu người dùng chọn nữ, chạy TTS với `--gender female`.
- Nếu người dùng đã nói rõ giới tính giọng trong yêu cầu ban đầu, dùng lựa chọn đó và không hỏi lại.
- Chỉ sau khi nhận được lựa chọn hợp lệ mới tạo MP3 bằng `giongai_tts_client.py`, rồi truyền audio vào Muse qua `reference_audios`.
- Nếu người dùng yêu cầu video không lời hoặc không có giọng đọc, không cần hỏi lựa chọn giọng.

Mẫu hỏi bằng tiếng Việt:

> Anh muốn video dùng giọng nam hay giọng nữ?


## Credential TTS mặc định

`GIONGAI_API_KEY` là credential mặc định do mục cấu hình ứng dụng Muse Video AI cung cấp. Khi credential đã được cấu hình, mọi video có lời thoại phải ưu tiên tạo audio qua giongai.cloud với voice nam/nữ đã chọn, không hỏi lại API key trong cuộc trò chuyện và không yêu cầu người dùng nhập key vào prompt.

Nếu credential thiếu, hết hạn hoặc giongai.cloud hết quota, tự động chuyển sang Muse tự tạo giọng bằng `generate_audio=true` và tiếp tục với kịch bản đã duyệt. Ghi rõ trong trạng thái rằng audio giongai.cloud không khả dụng và Muse đang tự tạo giọng. Không tạo lại kịch bản và không tạo task thứ hai nếu Muse đã được gọi.
