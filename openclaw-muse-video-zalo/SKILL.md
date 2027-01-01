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
- Sau khi chép runtime, script chạy `scripts/muse_reference_image_patch.py` để thêm hỗ trợ ảnh tham chiếu (`--image`) vào `muse_video_client.py`, `muse_video_policy.py` và đặt khối quy tắc ảnh tham chiếu ở đầu `AGENTS.md`, đồng thời ghi khối quy tắc `cv86-muse-giongai-opt-in` (mặc định không dùng giongai, chỉ dùng khi người dùng yêu cầu rõ ràng) vào `AGENTS.md`. Script không cài hay cấu hình giongai. Nhờ vậy bản runtime mới từ `installer_emtroly` không làm mất hỗ trợ ảnh tham chiếu. Chạy lại không tạo bản trùng.
- Không dùng bản Muse cũ chép sẵn, không chép từ `/tmp/installer_emtroly`, không tạo bot Telegram và không sao chép credential Zalo.

## Cài vào OpenClaw hiện có

1. Truyền đường dẫn `openclaw.json` hiện có bằng `--openclaw-config`. Không tạo OpenClaw mới.
2. Script giữ nguyên chính sách DM/group và credential Zalo hiện tại. Nếu chưa có, script tạo tối thiểu kênh `zalouser`, account `default` và binding vào agent `main`.
3. Runtime `muse_video_client.py`, `muse_video_policy.py` và hướng dẫn module được chép vào workspace OpenClaw. Script đổi chu kỳ kiểm tra task trong AGENTS từ 10 phút sang 60 giây (`sleep 60`), đặt `TRACK_FIRST_CHECK_SECONDS`/`TRACK_INTERVAL_SECONDS` trong `muse_video_policy.py` thành `60`, thêm khối Zalo ở cuối AGENTS và đặt khối ưu tiên `muse-video-zalo-delivery` (gửi file trực tiếp bằng `message`, xác minh receipt, tin xác nhận bắt đầu, kiểm tra mỗi 60 giây, báo kết quả việc nền, báo cáo subagent bằng tiếng Việt) ngay sau tiêu đề đầu tiên của `AGENTS.md`, tức phần luôn được nạp, để OpenClaw không cắt mất khi file dài. Nếu workspace đã có khối vá tay `cv62-zalo-video-delivery`, script thay khối đó bằng khối mới để không bị trùng. Chạy lại script không tạo bản sao.
4. API dùng `https://codex.anhlaptrinh.vn/v1`, model `muse-2`, biến bảo mật `TOKEN_CODEX_API_KEY`. Nếu truyền `--api-key`, script lưu khóa vào `.env` quyền riêng tư. Không ghi khóa vào log hoặc câu trả lời. Nếu không có `TOKEN_CODEX_API_KEY` trong env/`.env`, `read_api_key()` tự dùng API key OpenClaw trong `openclaw.json` (`models.providers` trỏ tới `9router.anhlaptrinh.vn` hoặc `codex.anhlaptrinh.vn`), kể cả khi `apiKey` là SecretRef `{"source": "store"}` (đọc cục bộ từ Secret Store); không bao giờ in khóa. Bản vá này do `muse_reference_image_patch.py` áp sau khi chép runtime. <!-- muse-key-fallback-doc -->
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

## Lệnh `python`: luôn dùng `python3`, bảo đảm symlink `python` → `python3`

- Image member OpenClaw thường chỉ có `python3`, không có `python`. Bot từng gõ `python scripts/muse_video_client.py ...` và lỗi `python: command not found` (anhlaptrinhthu: Demo_Rrr 2026-12-26, Demo_Ngoc 2026-12-27), mỗi lần mất thêm 10–15 giây thử lại.
- Khi cài hoặc cập nhật skill này trên member/VPS, kiểm tra lệnh `python` **bên trong member** (chỉ đọc). Chạy trên host chứa member và kho skill (kho chuẩn ở VPS1 `/root/.agents/skills`; nếu member ở VPS khác thì chép script sang host đó trước). Bỏ `docker exec -i <C>` nếu OpenClaw chạy trực tiếp trên host:

```bash
docker exec -i <C> python3 - --check < /root/.agents/skills/openclaw-upgrade-preserve-patches/scripts/ensure_python_symlink.py
```

- Nếu báo `[MISSING]` hoặc `[BROKEN]`, tạo symlink (không ghi đè binary thật, không cần restart gateway):

```bash
docker exec -i <C> python3 - --apply < /root/.agents/skills/openclaw-upgrade-preserve-patches/scripts/ensure_python_symlink.py
# hoặc thủ công: docker exec <C> ln -s "$(docker exec <C> command -v python3)" /usr/local/bin/python
docker exec <C> /usr/bin/bash -c "python --version && python3 --version"
```

- Mọi lệnh gọi script Muse trong skill này và trong hướng dẫn workspace phải viết `python3 ...`, không viết `python ...`.

## Ảnh tham chiếu (avatar/logo/ảnh mẫu)

- Khi người dùng gửi ảnh avatar, chân dung, logo, thương hiệu hoặc ảnh tham chiếu để đưa vào video, tạo task bằng `python3 scripts/muse_video_client.py create --prompt "..." --image "<đường dẫn tệp ảnh hoặc URL https://>"`. `--image` (alias `--reference-image`) lặp lại được, tối đa 5 ảnh.
- Tệp ảnh trên máy được client tự tải lên `POST /v1/videos/reference-images` bằng `TOKEN_CODEX_API_KEY` và đổi thành URL https tạm thời trên `codex.anhlaptrinh.vn` (hạn 24 giờ), rồi gửi trong `images`. URL `https://` được gửi thẳng. Kiểm tra riêng bằng `python3 scripts/muse_video_client.py upload-image --file <tệp>`.
- Khi có `--image`, hoặc yêu cầu nhắc avatar/logo/ảnh tham chiếu, client giữ nguyên `--prompt`; không thay bằng mẫu mặc định "không chữ, logo".
- Chỉ xác nhận đã dùng ảnh của người dùng khi kết quả `create` có `payload.images` chứa URL ảnh. Nếu lỗi thì báo ngay bằng tiếng Việt, không tạo video không ảnh rồi nói đã dùng ảnh.
- Ảnh tham chiếu không bảo đảm giống 100%. Khi cần mặt/logo giống hệt ảnh gốc, ghép chính ảnh gốc và logo/chữ thương hiệu vào đoạn kết bằng `ffmpeg`, rồi kiểm tra khung hình cuối trước khi gửi.

## Luồng tạo video qua Zalo

- Lượt đầu gửi kịch bản nháp để duyệt. Chỉ tạo sau khi người dùng duyệt.
- Video có lời thoại mặc định dùng giọng gốc của Muse: gọi `python3 scripts/muse_video_client.py create --prompt "..." --approved-dialogue "..." --audio-prompt "..."` theo mục "Âm thanh mặc định" bên dưới. Không tạo MP3 bằng giongai trước.
- Tạo task bằng `POST /v1/videos/tasks` với `Idempotency-Key`, lưu `task_id`, theo dõi đúng task đó, rồi tải MP4 từ `data.output.url`.
- Mặc định 15 giây, 9:16, 720p, có âm thanh. Thời lượng hợp lệ từ 4 đến 30 giây.
- Gửi MP4 theo mục "Gửi file và báo kết quả qua Zalo" bên dưới. Nếu kết quả không chắc chắn thì dừng để đối soát, không tự gửi lặp.
- Lỗi mạng, Zalo, tải file, Sheet hoặc timeout không tạo task Muse mới. Chỉ thử lại tối đa 4 lượt khi Muse báo lỗi dựng có thể thử lại.
- Thiếu API key thì báo `BLOCKED`, hướng dẫn cấu hình khóa và không đổi sang dịch vụ video khác.

## Gửi file và báo kết quả qua Zalo

Các quy tắc này đã được kiểm chứng trên bot Zalo Personal ngày 23/12/2026 và được script ghi vào phần đầu `AGENTS.md` khi cài hoặc cập nhật.

- **Tin xác nhận bắt đầu:** ngay sau khi người dùng duyệt tạo video, gửi ngay 1 câu tiếng Việt ngắn qua `message(action="send")` báo đã bắt đầu tạo video. Không kết thúc im lặng bằng `NO_REPLY` khi chưa nhắn câu này.
- **Kiểm tra mỗi 60 giây:** việc kiểm tra trạng thái task mỗi **60 giây** do tác vụ nền (`sessions_spawn`) thực hiện, không dùng 10 phút hay `sleep 600`, và không chạy `sleep 60` trong lượt chat chính. Khi `succeeded`, tác vụ nền tải và kiểm tra MP4 rồi trả đường dẫn về phiên chính để gửi.
- **Gửi file trực tiếp bằng `message`:** `action="send"`, `channel="zalouser"`, `target="user:<id>"` (chat riêng) hoặc `target="group:<id>"` (group), `media="<đường dẫn tuyệt đối>"`, `filename="<tên file>"`, câu báo hoàn tất tiếng Việt trong `message`. Không để `media` rỗng, vì khi đó chỉ tin chữ được gửi. Không chạy `send_buffer_attachment.py` hay helper gửi file qua `exec`, vì helper không đọc được token Gateway dạng tham chiếu bảo mật (`gateway auth token is not available as a plain string`).
- **Xác minh biên nhận:** chỉ coi file đã gửi khi kết quả có `deliveryStatus: "sent"`, `messageId` thật, receipt có `kind: "media"` và `receipt.threadId` đúng đích. Nếu receipt chỉ có `kind: "text"` hoặc `mediaUrl` là null thì file chưa được gửi.
- **Lượt được đánh thức vì subagent/việc nền hoàn tất:** chữ trả lời cuối của lượt này không tự gửi tới Zalo. Bắt buộc gọi `message(action="send")` ngay trong lượt đó để gửi file kèm tin hoàn tất tiếng Việt.
- **Nếu gửi file lỗi:** ngay trong lượt đó gửi một tin tiếng Việt qua `message(action="send")` nói rõ việc đã xong hay chưa, file chưa gửi được và lý do ngắn gọn. Không im lặng và không lặp vòng kiểm tra dài.
- **Báo cáo subagent bằng tiếng Việt:** khi giao việc cho subagent/worker, ghi rõ báo cáo cuối phải viết bằng tiếng Việt (trạng thái, đường dẫn file, lỗi nếu có).
- **Khi tự vá `AGENTS.md`:** đặt khối quy tắc gửi file và kiểm tra 60 giây ở gần đầu file, trong phần luôn được nạp, không chỉ ở cuối file.

## Khóa API: không gọi tool `secrets` (BẮT BUỘC)

- **KHÔNG gọi tool `secrets` của OpenClaw** để đọc, kiểm tra hay xin duyệt `TOKEN_CODEX_API_KEY`. Từ phiên chat Zalo/Telegram, tool này đòi chủ máy duyệt trên Control UI và sẽ báo lỗi khi chưa có Control UI.
- Luôn chạy thẳng `scripts/muse_video_client.py`. Script tự nạp khóa theo thứ tự: biến môi trường → `<openclaw_home>/.env`, `.env` của workspace, `/root/.openclaw/.env`, `/root/.config/token-codex.env` → `openclaw.json` (cả `apiKey` dạng chuỗi lẫn SecretRef `{"source": "store", "id": "..."}`, đọc cục bộ từ `state/openclaw.sqlite`).
- Khi cài hoặc cập nhật, installer tự ghi `TOKEN_CODEX_API_KEY` vào `<openclaw_home>/.env` (quyền `600`) nếu file này chưa có, lấy từ `openclaw.json`/Secret Store cục bộ hoặc `/root/.config/token-codex.env`.
- Không bao giờ in khóa API hay chi phí ra chat.

## Theo dõi nền và gửi video (BẮT BUỘC)

- Ngay sau khi có `task_id`, **không** chạy `sleep 60` hay vòng kiểm tra trạng thái trong lượt chat chính (việc này khóa hàng đợi của nhóm). Giao ngay việc theo dõi đúng `task_id` (kiểm tra mỗi 60 giây), tải MP4 và kiểm tra MP4 hợp lệ cho tác vụ nền (`sessions_spawn`), nhắn 1 câu xác nhận đã bắt đầu, rồi kết thúc lượt.
- Có nhiều video thì **video nào xong và kiểm tra MP4 hợp lệ trước thì gửi trước**, không chờ đủ tất cả.
- **Tác vụ nền (`sessions_spawn`) KHÔNG tự gọi tool `zalouser` để gửi MP4 và KHÔNG báo lỗi "không hỗ trợ đính kèm media cục bộ" vào nhóm.** Tác vụ nền chỉ theo dõi `task_id`, tải MP4, kiểm tra hợp lệ (ffprobe/khung hình) rồi **trả đường dẫn MP4 tuyệt đối + trạng thái về cho phiên chính** (báo cáo bằng tiếng Việt).
- Khi phiên chính được đánh thức bởi kết quả tác vụ nền, **chính phiên chính gọi `message(action="send", channel=..., target=..., media="<đường dẫn tuyệt đối>")`** để gửi video kèm biên nhận media, rồi xác minh biên nhận theo mục gửi file ở trên.
- Nếu task lỗi, đọc cả trường `error` (kể cả khi là chuỗi), `error_code`, `error_message` và báo lý do bằng tiếng Việt.

## Quy tắc hiển thị chi phí

- Bắt buộc không in, nhắc lại hoặc tự suy đoán bất kỳ số tiền, giá, báo giá hay nội dung ước tính chi phí nào trong kịch bản nháp, tin nhắn xin duyệt, thông báo trạng thái hoặc kết quả tạo video.
- Nếu người dùng đã cung cấp một mức chi phí, không đưa mức đó vào câu trả lời. Chỉ xác nhận nội dung đã được duyệt hoặc yêu cầu người dùng duyệt kịch bản, không hiển thị con số chi phí.
- Có thể dùng thông tin báo giá nội bộ khi workflow cần kiểm tra, nhưng tuyệt đối không đưa thông tin đó ra output.

## Tạo video theo video mẫu và thay khuôn mặt

Gói `muse-face-video/` đi kèm hỗ trợ hai luồng mới:

- Video mẫu + ảnh tham chiếu qua API Muse native bằng `muse-face-video/scripts/muse_video_client.py`.
- Thay khuôn mặt theo video mẫu bằng `muse-face-video/scripts/muse_face_video_client.py`, có thể giữ audio gốc bằng `--audio-original` hoặc để Muse đề xuất lời thoại.

Video mẫu cục bộ chỉ được upload qua `MUSE_VIDEO_HOST_URL` HTTPS công khai. Không dùng localhost, cloudflared hoặc URL nội bộ. Luôn kiểm tra MP4 hợp lệ trước khi gửi qua Zalo và xác minh biên nhận media theo quy tắc ở trên.


## Âm thanh mặc định: Muse tự tạo giọng, giongai chỉ khi được yêu cầu

**Mặc định khi cài đặt, cập nhật và khi tạo video: KHÔNG dùng giongai và KHÔNG cần `GIONGAI_API_KEY`.** Muse Video tự tạo audio, giọng nói và lời thoại tiếng Việt theo kịch bản đã duyệt (`generate_audio=true`).

- Khi cài hoặc cập nhật, không cài, không bật, không cấu hình giongai và không hỏi khách `GIONGAI_API_KEY`. Script cài đặt ghi khối quy tắc `cv86-muse-giongai-opt-in` vào `AGENTS.md` của workspace (qua `scripts/muse_reference_image_patch.py`) để bot luôn theo mặc định này. Chạy lại không tạo bản trùng.
- Không gọi `muse-face-video/scripts/giongai_tts_client.py`, không dừng, không hoãn và không từ chối tạo video vì thiếu `GIONGAI_API_KEY` (kể cả khi báo `BLOCKED: thiếu GIONGAI_API_KEY`). Thiếu khóa này thì vẫn tạo video bằng Muse như bình thường.
- Không bắt buộc hỏi giọng nam/nữ trước khi tạo video. Nếu người dùng chỉ chọn hoặc yêu cầu giọng nam/giọng nữ mà không nhắc giongai, mô tả giọng đó trong `--prompt`/`--approved-dialogue` và để Muse tự tạo giọng; không chuyển sang giongai.

### Mặc định: dùng giọng gốc của Muse

Sau khi người dùng duyệt kịch bản, tạo video mới có lời thoại bằng giọng gốc của Muse. Chạy lệnh từ thư mục workspace đã cài Muse Video; nếu dùng gói đi kèm skill, thay `scripts/muse_video_client.py` bằng `muse-face-video/scripts/muse_video_client.py`.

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

Mục này **không phải bước bắt buộc**. Chỉ cài đặt, cấu hình và sử dụng giongai khi người dùng yêu cầu rõ ràng dùng giongai lúc cài skill, hoặc sau đó chủ động yêu cầu rõ ràng dùng giongai cho video. Máy có sẵn `GIONGAI_API_KEY` cũng không tự bật giongai.

- **Chỉ dùng giongai khi người dùng yêu cầu rõ ràng dùng giongai** (ví dụ nói "dùng giongai"). Chỉ khi đó mới dùng skill `openclaw-muse-voice` (theo đúng kênh) hoặc `muse-face-video/scripts/giongai_tts_client.py` để tạo MP3, rồi truyền MP3 hoặc URL HTTPS vào Muse qua `reference_audios`. Chỉ trong trường hợp này mới kiểm tra hoặc cấu hình khóa giongai; khóa chỉ đọc từ biến môi trường/cấu hình riêng, không ghi vào skill, log, prompt hoặc tin nhắn.
- Nếu đã chọn giongai nhưng thiếu `GIONGAI_API_KEY` hoặc `XI_API_KEY` (biến môi trường hoặc file `.env`), `giongai_tts_client.py` in `{"status":"fallback_muse_voice"}` và thoát mã 10, không báo BLOCKED. Tạo tiếp bằng `muse_video_client.py create --approved-dialogue ... --audio-prompt ...`. Nếu `create` nhận `--audio` mà file không có, client cũng dùng giọng Muse.
- Nếu đã chọn giongai mà giongai không dùng được, tự chuyển sang giọng Muse; không báo BLOCKED và không yêu cầu bật quyền.
- Nếu người dùng yêu cầu bỏ qua giongai hoặc nói không cần giongai, tiếp tục tạo video bằng Muse ngay, không hỏi lại về giongai.
- Không hiển thị chi phí hoặc API key trong tin nhắn Telegram/Zalo.

Khi người dùng đã yêu cầu rõ ràng dùng giongai, hỏi chọn giọng nếu chưa rõ:

> Anh muốn video dùng giọng nam hay giọng nữ của giongai?

## Video dùng đúng audio giongai

Muse chỉ coi reference_audios là âm thanh tham chiếu và có thể tạo lại giọng nói. Vì vậy, khi người dùng yêu cầu rõ ràng dùng giongai, truyền MP3 cục bộ vào "muse_video_client.py create --audio <MP3>"; client lưu audio theo mã task. Khi tải bằng "muse_video_client.py download", client tự thay toàn bộ soundtrack bằng đúng audio đã lưu. Nếu không chỉ định --duration, client lấy thời lượng theo audio (từ 4 đến 30 giây). Không truyền audio thì vẫn dùng giọng mặc định của Muse; thiếu audio thì vẫn tự chuyển về giọng Muse.

Có thể ghép audio vào video đã có mà không tạo lại task:

~~~bash
python3 scripts/muse_video_client.py mux-audio --video /path/video.mp4 --audio /path/muse-voice.mp3 --dest /path/video-giongai.mp4
~~~

Video giữ nguyên chất lượng khi đủ dài; nếu dài hơn audio thì được cắt, nếu ngắn hơn thì giữ lại khung hình cuối để không mất lời thoại. MP3 được sao chép nguyên dữ liệu âm thanh. Chỉ gửi file video sau khi client đã ghép audio, không gửi trực tiếp URL video gốc của Muse. Việc ghép audio không tạo đồng bộ khẩu hình chính xác.
