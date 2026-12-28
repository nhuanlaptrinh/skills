---
name: video-muse-tham-chieu-nhan-vat
description: Tạo video Muse dọc có nhân vật tham chiếu cố định, nhịp nhanh, chuyên nghiệp và nhạc nền hồi hộp; mặc định dùng avatar của trợ lý Nhi, hoặc avatar Anh Lập Trình khi video liên quan trực tiếp đến anh.
---

# Video Muse — ảnh tham chiếu mặc định của trợ lý Nhi và Anh Lập Trình

## Phạm vi áp dụng mặc định

Luôn áp dụng skill này trước mọi yêu cầu tạo video, kể cả khi người dùng không nhắc lại ảnh tham chiếu hay phong cách. Với mọi video không chỉ định nhân vật, mặc định dùng avatar của trợ lý Nhi bên dưới. Với video có nội dung hoặc nhân vật liên quan trực tiếp đến Anh Lập Trình, dùng avatar Anh Lập Trình. Chỉ bỏ qua hoặc thay thế skill khi người dùng yêu cầu rõ ràng một kiểu video, công cụ, quy trình, nhân vật hoặc phong cách khác.

Nếu yêu cầu mới chỉ thay đổi nội dung, lời thoại, sản phẩm, bối cảnh hoặc mục tiêu video nhưng không yêu cầu phong cách khác, vẫn giữ các mặc định của skill: ảnh tham chiếu, nhịp nhanh, dựng chuyên nghiệp, nhạc hồi hộp và quy trình kiểm tra/bàn giao.

## Ảnh tham chiếu mặc định

### Avatar trợ lý Nhi

Dùng ảnh này làm `--image` mặc định cho video không chỉ định nhân vật hoặc video có nhân vật là trợ lý Nhi:

`/root/.openclaw/workspace/media/inbound/openclaw-staged-ab688161-ac66-457f-8127-1a341ab3c6d2/input-e850d4e3-eec2-4aac-8e51-693e2d613ac8.jpg`

### Avatar Anh Lập Trình

Chỉ dùng ảnh này khi video liên quan trực tiếp đến Anh Lập Trình hoặc anh chỉ định dùng avatar của anh:

`/root/.openclaw/workspace/media/inbound/avatar-anh-lap-trinh.jpg`

Không dùng lại link Zalo/Telegram làm ảnh tham chiếu. Khi tạo task, bắt buộc truyền đúng ảnh đã chọn bằng `--image`.

Trong prompt phải ghi rõ giữ nguyên khuôn mặt, nhận diện và diện mạo của nhân vật trong ảnh xuyên suốt video. Ảnh tham chiếu giúp bám nhân vật nhưng không bảo đảm giống tuyệt đối; nếu cần giống hệt ở khung cuối, dùng ảnh gốc để ghép theo quy trình được phép và kiểm tra frame cuối.

## Phong cách mặc định đã chốt

- Muse Video AI `muse-2`, video dọc 9:16, thời lượng dưới 30 giây; mặc định 29 giây.
- Phong cách realistic, cinematic, premium, chuyên nghiệp.
- Nhịp dựng nhanh: cắt cảnh khoảng 1–2 giây, camera chuyển động có chủ đích, push-in, whip-pan, match cut, close-up rõ và montage năng lượng.
- Với video liên quan đến Anh Lập Trình, ưu tiên bối cảnh công nghệ ban đêm giống mẫu tham khảo: workspace hiện đại, màn hình AI charts, góc quay sau laptop, cận mặt góc nghiêng, montage gõ phím và dữ liệu, sau đó là khoảnh khắc uống cà phê tự tin và wide shot kết thúc.
- Ánh sáng neon xanh–tím–cam, giữ nhất quán bối cảnh, góc máy và tiến trình cảnh theo mẫu tham khảo nếu anh không yêu cầu khác.
- Không thêm logo, watermark hoặc chữ trên màn hình nếu chưa được yêu cầu.
- Audio/MC do Muse tự tạo trực tiếp trong prompt; không dùng MagicVoice hoặc TTS ngoài nếu người dùng không yêu cầu đích danh.
- Nếu có lời thoại tiếng Việt: giọng phù hợp nhân vật; với video Nhi dùng giọng nữ trẻ, sáng, tự tin, năng lượng, tốc độ nhanh nhưng rõ chữ; với video Anh Lập Trình dùng giọng nam tự tin, rõ ràng, truyền cảm hứng.
- Nhạc nền mặc định: electronic cinematic hồi hộp, nhịp pulse tăng dần, bass thấp vừa phải, cảm giác trailer chuyên nghiệp, cao trào rõ, không thư giãn/vui nhộn, không lấn giọng đọc.

## Quy trình thực hiện

1. Gửi bản kịch bản/tóm tắt cảnh để người dùng duyệt; không tạo trước khi được duyệt.
2. Nhắc video Muse hỗ trợ thời lượng dưới 30 giây; nếu dài hơn thì chia thành nhiều đoạn.
3. Sau khi duyệt, dùng `scripts/muse_video_client.py create` với `--image` ảnh mặc định và prompt giữ đúng nhân vật.
4. Lưu `task_id` và không tạo task trùng; dùng idempotency key ổn định nếu thử lại cùng request.
5. Ngay sau khi có `task_id`, giao tác vụ nền theo dõi mỗi 60 giây, tải MP4, kiểm tra bằng `ffprobe`, không chờ trong lượt chat chính.
6. Khi MP4 hợp lệ, phiên chính gửi qua `message` với `channel=zalouser`, `media=<đường dẫn tuyệt đối>`, đúng `user:<id>` hoặc group đích.
7. Chỉ báo đã gửi sau khi receipt có `messageId`, `kind: "media"` và `threadId` đúng đích.
8. Nếu gửi không rõ/lỗi, không báo thành công; đối soát và chỉ thử lại an toàn một lần.

## Prompt khung

```text
Create a polished, realistic vertical 9:16 cinematic video, 29 seconds, preserving the same identity of the selected character from the supplied reference image throughout. Keep the character's face, identity and appearance consistent in every shot. Use the same night-time technology workspace style: focused at monitors with AI charts, rear laptop shot, profile close-up, fast montage of typing and data, then a confident coffee moment and final wide shot. Keep blue-purple-orange neon lighting, camera angles, scene progression and visual style consistent. Use fast, sharp, professional pacing with purposeful cuts every 1 to 2 seconds, dynamic camera movement, clean match cuts, quick push-ins, whip-pan transitions, crisp close-ups and energetic montage editing. Muse must generate synchronized Vietnamese voice and suspenseful cinematic electronic background music directly. For Anh Lap Trinh, use a confident, clear, motivating Vietnamese male voice; for Nhi, use a youthful, bright, energetic Vietnamese female voice with crisp articulation and lively intonation. No extra logos, no watermark, no on-screen text unless requested.
```

## Ghi chú an toàn

- Chỉ dùng video/hình ảnh nguồn khi người dùng có quyền sử dụng hoặc đang tạo nội dung mới hợp pháp.
- Không khẳng định video giống 100% ảnh gốc.
- Không để lộ token, giá hoặc thông tin bí mật.
