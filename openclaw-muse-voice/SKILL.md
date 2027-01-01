---
name: openclaw-muse-voice
description: Skill chung để cập nhật và tạo giọng giongai.cloud cho Muse trên Telegram hoặc Zalo khi khách yêu cầu rõ ràng; không tự áp dụng cho mọi video.
---

# Muse Voice (Telegram/Zalo)

Dùng một skill chung và luôn chỉ rõ `--channel telegram` hoặc `--channel zalo`. Skill chỉ kích hoạt khi khách yêu cầu cập nhật API key/giọng đọc hoặc yêu cầu tạo audio bằng cấu hình riêng. Hai skill video Muse không tự gọi skill này và không tự dùng giọng mặc định.

## Nhận API key qua chat

- Khách có thể gửi API key trực tiếp trong đoạn chat.
- Không nhắc lại, không hiển thị, không ghi key vào prompt/log/GitHub.
- Truyền key qua stdin, không đặt key vào tham số dòng lệnh:

```bash
printf '%s\n' "<KEY_TỪ_TIN_NHẮN>" | python3 scripts/configure_voice.py --channel telegram --api-key-stdin
# hoặc thay telegram bằng zalo
```

- Key được lưu riêng theo kênh: `.env.telegram` hoặc `.env.zalo`, quyền `600`. Cả hai file bị Git ignore.
- Chỉ trả lời khách: “Đã lưu key riêng cho Telegram/Zalo.” Không tiết lộ giá trị hoặc đường dẫn nội bộ.
- Đổi voice ID theo kênh:

```bash
python3 scripts/configure_voice.py --channel telegram --gender male|female --voice-id <VOICE_ID>
```

Không cần gửi lại key nếu key của kênh đó đã có trong file riêng.

## Tạo audio khi khách yêu cầu

Giọng giongai mặc định tích hợp khi dùng các giá trị mặc định của skill:

- Giọng nam (`--gender male`): `q4pr8jxuSwaoNFLRwZqm`
- Giọng nữ (`--gender female`): `a5T2ut45uqUwQa1LFwmm`

Voice ID đã lưu trong cấu hình riêng của từng kênh được ưu tiên; có thể cập nhật bằng `configure_voice.py`.

```bash
python3 scripts/giongai_tts_client.py --channel telegram --text "<lời thoại đã duyệt>" --gender male|female --output /tmp/muse-voice.mp3
```

Client đọc đúng `.env.<channel>` cục bộ, gọi API bất đồng bộ giongai.cloud, chờ hoàn tất và chỉ tải audio URL HTTPS. Truyền MP3 vào Muse qua `reference_audios` theo pipeline video hiện hữu. Không gửi credential giữa Telegram và Zalo.
