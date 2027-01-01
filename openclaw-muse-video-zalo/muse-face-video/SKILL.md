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
   với `--approved-dialogue` đúng nguyên văn và
   `--audio-prompt` mô tả giọng nói (xem mục "Âm thanh mặc định"). Pipeline này bật audio để nhân
   vật nói lời thoại đã duyệt; chỉ tắt audio khi anh yêu cầu im lặng.

## Thay mặt theo video mẫu

```bash
python3 scripts/muse_face_video_client.py \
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
python3 scripts/muse_video_client.py create \
  --prompt "MC giới thiệu sản phẩm ..." --image <FILE_OR_HTTPS_IMAGE> \
  --duration 10 --idempotency-key JOB_ID
```

### Quy trình duyệt bắt buộc (không có video mẫu)

1. Lượt đầu: gửi **01 bản kịch bản nháp** (chủ đề, lời thoại, thời lượng/cảnh)
   và hỏi anh duyệt hoặc sửa. Không gọi `create`, không tạo task trước khi có
   xác nhận duyệt.
2. Khi anh duyệt: giữ nguyên lời thoại đã duyệt, gọi ví dụ:
   `python3 scripts/muse_video_client.py create --prompt "..." --approved-dialogue "..." --audio-prompt "Giọng tiếng Việt tự nhiên, rõ ràng." --image <FILE_OR_HTTPS_IMAGE> ...`.
3. Client gửi `generate_audio=true`; Muse phải đọc đúng lời thoại đã duyệt,
   không tự thay nội dung và không tạo video câm.
4. Nếu anh yêu cầu sửa, gửi lại một bản nháp mới và chờ duyệt; không tạo video
   ở giữa các vòng sửa.

Theo dõi task bằng `status`, tải MP4 khi `succeeded`, rồi gửi đúng tệp về chat.


## Âm thanh mặc định: Muse tự tạo giọng, giongai chỉ khi được yêu cầu

**Mặc định: KHÔNG dùng giongai và KHÔNG cần `GIONGAI_API_KEY`.** Khi tạo video mới, Muse tự tạo audio, giọng nói và lời thoại theo kịch bản đã duyệt (`generate_audio=true`). Khi thay mặt theo video mẫu có audio, giữ nguyên audio gốc như quy trình ở trên.

- Không gọi `giongai_tts_client.py`, không dừng, không hoãn và không từ chối tạo video vì thiếu `GIONGAI_API_KEY` (kể cả khi báo `BLOCKED: thiếu GIONGAI_API_KEY`). Thiếu khóa này thì vẫn tạo video bằng Muse như bình thường.
- Không bắt buộc hỏi giọng nam/nữ trước khi tạo video. Nếu người dùng chỉ chọn giọng nam/giọng nữ mà không nhắc giongai, mô tả giọng đó trong prompt/lời thoại và để Muse tự tạo giọng.

### Mặc định: dùng giọng gốc của Muse

Sau khi người dùng duyệt kịch bản, tạo video mới có lời thoại bằng giọng gốc của Muse. Chạy lệnh từ thư mục `muse-face-video/` của skill, hoặc từ thư mục workspace đã cài Muse Video.

```bash
python3 scripts/muse_video_client.py create \
  --prompt "MC đứng trong phòng khách giới thiệu sản phẩm" \
  --approved-dialogue "Xin chào anh chị, hôm nay em giới thiệu sản phẩm mới." \
  --audio-prompt "Giọng tiếng Việt tự nhiên, rõ ràng; đọc đúng lời thoại đã duyệt, nhạc nền nhẹ." \
  --duration 10 --aspect-ratio 9:16 --idempotency-key JOB_ID
```

- `--prompt` là bắt buộc và mô tả cảnh quay. `--approved-dialogue` nhận nguyên văn lời thoại đã duyệt. `--audio-prompt` mô tả giọng nói và âm thanh mong muốn để Muse tự tạo, không cần tạo MP3 trước.
- `--duration` từ 4 đến 30 giây (mặc định 15), `--aspect-ratio` mặc định `9:16`, `--idempotency-key` là mã duy nhất của từng video. Thêm `--image <FILE_OR_HTTPS_IMAGE>` nếu có ảnh tham chiếu.
- Client tự gửi `generate_audio=true`. Giữ nguyên quy tắc duyệt kịch bản và video không lời; khi thay mặt theo video mẫu có audio, vẫn giữ audio gốc.
- Quy tắc này thay thế các hướng dẫn cũ bắt buộc tạo MP3 bằng `giongai_tts_client.py` trước khi tạo video. Khi cập nhật bản cài cũ, thay cả skill chính và sub-skill `muse-face-video/` bằng bản hiện tại.

### Tùy chọn: cài và dùng giongai.cloud

- Nếu đã chọn giongai nhưng thiếu `GIONGAI_API_KEY` hoặc `XI_API_KEY` (biến môi trường hoặc file `.env`), `giongai_tts_client.py` in `{"status":"fallback_muse_voice"}` và thoát mã 10, không báo BLOCKED. Tạo tiếp bằng `muse_video_client.py create --approved-dialogue ... --audio-prompt ...`. Nếu `create` nhận `--audio` mà file không có, client cũng dùng giọng Muse.

Mục này **không phải bước bắt buộc**. Chỉ cài đặt, cấu hình và sử dụng giongai khi người dùng yêu cầu rõ ràng dùng giongai lúc cài skill, hoặc sau đó chủ động yêu cầu rõ ràng dùng giongai cho video. Máy có sẵn `GIONGAI_API_KEY` cũng không tự bật giongai.

- **Chỉ dùng giongai khi người dùng yêu cầu rõ ràng dùng giongai.** Chỉ khi đó mới tạo MP3 và truyền audio qua `reference_audios` khi tạo task Muse, và chỉ khi đó mới kiểm tra hoặc cấu hình khóa giongai (ưu tiên skill `openclaw-muse-voice` theo đúng kênh):

```bash
python3 scripts/giongai_tts_client.py --text "..." --gender female --output /tmp/muse-voice.mp3
```

- Khi người dùng đã yêu cầu rõ ràng dùng giongai, hỏi chọn giọng nếu chưa rõ: "Anh muốn video dùng giọng nam hay giọng nữ của giongai?"
- Nếu người dùng yêu cầu bỏ qua giongai hoặc nói không cần giongai, tiếp tục tạo video bằng Muse ngay.
- Không ghi API key vào skill, log, prompt hoặc tin nhắn.

## Video dùng đúng audio giongai

Muse chỉ coi reference_audios là âm thanh tham chiếu và có thể tạo lại giọng nói. Vì vậy, khi người dùng yêu cầu rõ ràng dùng giongai, truyền MP3 cục bộ vào "muse_video_client.py create --audio <MP3>"; client lưu audio theo mã task. Khi tải bằng "muse_video_client.py download", client tự thay toàn bộ soundtrack bằng đúng audio đã lưu. Nếu không chỉ định --duration, client lấy thời lượng theo audio (từ 4 đến 30 giây). Không truyền audio thì vẫn dùng giọng mặc định của Muse; thiếu audio thì vẫn tự chuyển về giọng Muse.

Có thể ghép audio vào video đã có mà không tạo lại task:

~~~bash
python3 scripts/muse_video_client.py mux-audio --video /path/video.mp4 --audio /path/muse-voice.mp3 --dest /path/video-giongai.mp4
~~~

Video giữ nguyên chất lượng khi đủ dài; nếu dài hơn audio thì được cắt, nếu ngắn hơn thì giữ lại khung hình cuối để không mất lời thoại. MP3 được sao chép nguyên dữ liệu âm thanh. Chỉ gửi file video sau khi client đã ghép audio, không gửi trực tiếp URL video gốc của Muse. Việc ghép audio không tạo đồng bộ khẩu hình chính xác.
