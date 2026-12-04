---
name: video-factory-render-checklist
description: "Checklist bắt buộc khi tạo, render, rerender hoặc sửa template video HyperFrames/Video Factory: kiểm tra hình minh họa 3 giây đầu, đồng bộ audio/caption, giữ nguyên tên MP4 khi ghi đè, và áp dụng logo ngang Anh Lập Trình bo bốn góc không méo."
---

# Video Factory Render Checklist

Dùng checklist này trước mọi task tạo/rerender video trong `/root/Apps/video_factory/10.Nha_May_San_Xuat_Video`.

## Quy tắc bắt buộc

- Đọc `/root/Apps/video_factory/10.Nha_May_San_Xuat_Video/AGENTS.md` trước khi sửa project.
- Nếu rerender video đã có audio HeyGen, không tạo lại audio; dùng lại `input/<slug>_heygen_1_12x.mp3`, `input/<slug>_captions_exact.json`, và transcript cũ.
- Khi ghi đè video cũ, giữ nguyên slug/tên MP4 và copy đè cả `output/<slug>/<slug>.mp4` lẫn `output/00_output_trend_ai_tintuc/<slug>.mp4`.
- Backup MP4 cũ, `index.html`, `styles.css` vào `/root/_Backups/video_rerender_<slug-or-row>_<timestamp>` trước khi ghi đè.
- Chạy `npm run check` trước `npm run render`; chỉ chấp nhận 0 error.
- Sau render, kiểm tra MP4 bằng `ffprobe` để xác nhận đúng kích thước/tỉ lệ yêu cầu, có audio, đúng thời lượng hợp lý.
- Mặc định audio lời đọc phải dùng tốc độ `1.15x` cho video mới, trừ khi người dùng yêu cầu tốc độ khác. Sau khi đổi tốc độ audio phải align lại caption từ audio mới và validate lại.
- Hình minh họa, headline, scene text, caption và lời đọc phải khớp cùng một ý ở từng đoạn video.
- Không hiển thị hashtag trong hình ảnh/video/scene text/caption visual. Hashtag chỉ dùng cho caption bài đăng hoặc cột Sheet; nếu title đầu vào có hashtag, phải lọc bỏ hashtag trước khi đưa vào headline, scene text, card, badge, overlay trong video.
- Nếu audio nghe không rõ hoặc không chắc nội dung, đối chiếu lại transcript gốc trong `input/<slug>_transcript.txt` hoặc dữ liệu nguồn Google Sheet trước khi thiết kế scene/caption.
- Không dùng hình/card/icon minh họa chung chung lặp lại nếu transcript đang nói về một ý cụ thể; ưu tiên minh họa đúng vấn đề, công cụ, lợi ích hoặc bước hướng dẫn đang được đọc.
- Gửi Telegram bằng `scripts/notify_video_telegram.py` sau khi MP4 cuối đã được copy đè.
- Cập nhật `/root/_Second_AI_Brain/06_Nhat_Ky_Thay_Doi.md` sau thay đổi quan trọng.

## Checklist khớp nội dung hình - tiếng - chữ

- Chia transcript thành 3-5 ý chính theo thứ tự lời đọc.
- Mỗi scene chỉ trình bày ý đang được đọc trong khoảng thời gian đó.
- Headline lớn của scene phải là bản rút gọn của câu/ý trong transcript, không tự thêm ý mới.
- Caption phải lấy từ transcript hoặc bản rút gọn rất sát nghĩa; không dùng caption chung chung lệch lời đọc.
- Icon, card, flow, minh họa phải bám vào keyword của đoạn đó, ví dụ: server/demo web, khách hàng, Slack, thumbnail, bảo mật, tập trung.
- Trước khi render, tự kiểm tra nhanh: “nếu tắt tiếng, người xem có hiểu đúng ý đoạn đang đọc không?” và “nếu chỉ nghe tiếng, caption/hình có làm người xem bị lệch ý không?”.
- Sau render demo, trích ít nhất một frame ở đầu và một frame giữa video để kiểm tra hình/caption có khớp lời đọc theo transcript.

## Checklist chống méo logo

- Biết rằng `logo1.png` là logo ngang, không phải ảnh vuông.
- Không đặt `.brand img` kiểu `width:52px;height:52px` hoặc bất kỳ cặp width/height vuông nào.
- CSS logo phải giữ tỷ lệ bằng mẫu:
  `width:auto; height:<fixed>; max-width:<limit>; object-fit:contain;`
- Không dùng `border-radius` lớn làm logo ngang nhìn như icon vuông; ưu tiên `border-radius:0` hoặc rất nhỏ.
- Trước render, chạy script kiểm tra nếu có:
  `python3 scripts/check_logo_ratio_css.py`
- Sau render, trích frame đầu và nhìn logo:
  `ffmpeg -y -ss 2 -i output/00_output_trend_ai_tintuc/<slug>.mp4 -frames:v 1 /tmp/<slug>_logo_check.jpg`

## Prompt OpenClaw nên có

Khi giao task cho OpenClaw, luôn chèn câu này:

```text
Bắt buộc kiểm tra logo Anh Lập Trình trước render: logo1.png là ảnh ngang, CSS .brand img phải dùng width:auto + height cố định + object-fit:contain, không ép width/height bằng nhau. Sau render hãy trích frame kiểm tra logo không méo.
```


---

# Video Mở Đầu 3s Có Hình Minh Họa

Dùng cùng với skill `video-factory-render-checklist` khi tạo/rerender video trong `/root/Apps/video_factory/10.Nha_May_San_Xuat_Video`.

## Mục tiêu

Không để video render ra bị lỗi mấy giây đầu chỉ có nền trừu tượng + caption dưới, trong khi headline/hình minh họa trung tâm bị ẩn.

## Bài học gốc

Video `103_tim_lai_thong_tin_slack_nhanh_720x1280` từng bị lỗi: HTML có visual Slack/kính lúp/card kết quả, nhưng MP4 render ra 11 giây đầu chỉ thấy nền + caption dưới. Nguyên nhân là scene/visual bị ẩn bởi CSS/GSAP visibility state (`visibility:hidden`, `opacity:0`, `autoAlpha`) trong HyperFrames. `npm run check` không bắt được lỗi này; chỉ phát hiện khi trích frame từ MP4 cuối.

## Quy tắc 3 giây đầu

- 0-0.3s phải có headline/hook chính hiện ngay, không chờ animation lâu.
- 0-3s phải có hình minh họa trung tâm gây chú ý và đúng chủ đề.
- Caption dưới chỉ là phụ trợ; không được coi caption là hình minh họa chính.
- Với video công cụ/app, 3 giây đầu nên có UI giả lập, card kết quả, icon/cụm icon, sơ đồ thao tác, hoặc mockup theo keyword chính.

## Cảnh báo HyperFrames scene bị ẩn

- Không để `.scene{opacity:0; visibility:hidden}` làm trạng thái mặc định nếu visibility phụ thuộc hoàn toàn vào GSAP và chưa kiểm chứng bằng frame MP4 cuối.
- Cẩn thận với `tl.set(...,{autoAlpha:0})`, `tl.set(...,{autoAlpha:1})`, và `tl.set(...,{autoAlpha:0}, t+d-.03)` trên scene cha; chúng có thể khiến scene bị ẩn trong render dù caption vẫn chạy.
- Visual/headline chính nên có z-index rõ ràng cao hơn nền và thấp hơn caption nếu cần:
  - `.visual{position:relative; z-index:22}`
  - `.scene h1, .scene p, .kicker{position:relative; z-index:24}`
- Nếu dùng timed scene `.clip`, xác nhận `data-start`, `data-duration`, `data-track-index` đúng và không xung đột với GSAP visibility.

## Kiểm tra bắt buộc sau render

Sau khi render và copy đè MP4 cuối, trích frame từ chính file cuối:

```bash
ffmpeg -y -ss 0.5 -i output/<slug>/<slug>.mp4 -frames:v 1 /tmp/<slug>_t0_5.jpg
ffmpeg -y -ss 3   -i output/<slug>/<slug>.mp4 -frames:v 1 /tmp/<slug>_t3.jpg
ffmpeg -y -ss 8   -i output/<slug>/<slug>.mp4 -frames:v 1 /tmp/<slug>_t8.jpg
ffmpeg -y -ss 11  -i output/<slug>/<slug>.mp4 -frames:v 1 /tmp/<slug>_t11.jpg
```

Kiểm tra bằng mắt hoặc image tool:

- Có headline/text chính ngoài caption dưới.
- Có visual minh họa trung tâm.
- Visual đúng chủ đề transcript.
- Không bị tình trạng chỉ thấy nền + caption dưới.

Nếu frame 0.5s, 3s, 8s hoặc 11s chỉ có nền/caption mà không có scene visual/headline, phải sửa CSS/GSAP và rerender trước khi gửi.

## Backup/copy lưu ý

Khi backup hai file MP4 trùng tên từ `output/<slug>/` và `output/00_output_trend_ai_tintuc/`, đặt tên khác nhau trong thư mục backup, ví dụ:

- `output_folder.mp4`
- `trend_folder.mp4`

Tránh lỗi `cp: will not overwrite just-created`.

## Gửi Telegram

Nếu `MEDIA:` hoặc gửi Telegram báo `Media failed`, tạo bản attach-friendly trong workspace:

```bash
ffmpeg -y -i output/<slug>/<slug>.mp4 \
  -c:v libx264 -preset veryfast -crf 28 -pix_fmt yuv420p \
  -c:a aac -b:a 96k -movflags +faststart \
  /root/AI_Runtime/openclaw/.openclaw/workspace/<slug>_telegram.mp4
```

Gửi lại bản nhẹ này cho người dùng.


---

# Logo bo góc video

## Quy trình

1. Trong workspace HyperFrames, dùng đúng asset logo thương hiệu `logo1.png`; không lấy logo từ MP4 đã render.
2. Đặt logo ở lớp trên cùng, góc phải phía trên bằng phần tử `<img>` riêng có id ổn định; dùng `position:absolute` và `z-index` cao hơn footage.
3. Giữ logo dạng hình chữ nhật ngang: `height:58px`, `width:auto`, `max-width:250px`, `object-fit:contain`.
4. Bo tròn bốn góc bằng `border-radius:14px`; tuyệt đối không dùng `border-radius:50%`.
5. Dùng nền trắng hơi trong, padding nhỏ, viền xanh nhẹ và bóng mềm để logo rõ nhưng không lấn át thumbnail:
   `background:rgba(255,255,255,.96); padding:8px 14px; box-shadow:0 8px 24px rgba(0,0,0,.28),0 0 0 2px rgba(106,255,189,.72),0 0 20px rgba(106,255,189,.25)`.
6. Chạy HyperFrames lint trước khi render; sửa mọi lỗi media thiếu id và clip chồng cùng track.
7. Render lại từ composition nguồn sạch, không patch logo lên MP4 cũ.
8. QC bằng `ffprobe` và giải mã toàn bộ video; kiểm tra frame đầu và một frame sau thumbnail để xác nhận logo vẫn là hình ngang bo bốn góc, chữ không méo hoặc bị cắt.

## Không được làm

- Không biến logo thành hình tròn.
- Không dùng FFmpeg `drawbox`, `drawtext` hoặc dán logo lên MP4 cũ.
- Nếu chỉ sửa logo, giữ nguyên voiceover, subtitle, cảnh và timing.
