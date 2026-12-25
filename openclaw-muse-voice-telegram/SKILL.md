---
name: openclaw-muse-voice-telegram
description: Skill riêng để cập nhật và tạo giọng giongai.cloud cho Muse trên Telegram khi khách yêu cầu rõ ràng; không tự áp dụng cho mọi video.
---

# Muse Voice Telegram

Chỉ kích hoạt skill này khi khách yêu cầu cập nhật API key/giọng đọc hoặc yêu cầu tạo audio bằng cấu hình riêng trên Telegram. Hai skill video Muse cũ không tự gọi skill này và không tự dùng giọng mặc định.

## Nhận API key qua chat

- Khách có thể gửi API key trực tiếp trong đoạn chat.
- Không nhắc lại, không hiển thị, không ghi key vào prompt/log/GitHub.
- Truyền key qua stdin cho script cấu hình, không đặt key vào tham số dòng lệnh:

```bash
printf '%s\n' "<KEY_TỪ_TIN_NHẮN>" | python3 scripts/configure_voice.py --api-key-stdin
```

- Script ghi vào `openclaw-muse-voice-telegram/.env`, tạo mới hoặc cập nhật, quyền `600`. File này bị Git ignore và chỉ thuộc skill Telegram này.
- Chỉ trả lời khách: “Đã lưu key riêng cho Telegram.” Không tiết lộ giá trị hoặc đường dẫn nội bộ.
- Nếu khách yêu cầu đổi giọng, có thể cập nhật voice ID:

```bash
python3 scripts/configure_voice.py --gender male|female --voice-id <VOICE_ID>
```

Không cần gửi lại key nếu key đã có trong `.env`.

## Tạo audio khi khách yêu cầu

Sau khi key đã được lưu và khách chọn giới tính, chạy:

```bash
python3 scripts/giongai_tts_client.py --text "<lời thoại đã duyệt>" --gender male|female --output /tmp/muse-voice.mp3
```

Client đọc key và voice ID từ `.env` cục bộ của skill, gọi API bất đồng bộ giongai.cloud, chờ hoàn tất và chỉ tải audio URL HTTPS. Truyền MP3 vào Muse qua `reference_audios` theo pipeline video hiện hữu.

Không tự cập nhật key/giọng khi khách không yêu cầu. Không gửi key sang skill Telegram/Zalo khác. Nếu khách yêu cầu video nhưng chưa yêu cầu cập nhật giọng, dùng đúng quy trình của skill video cũ.
