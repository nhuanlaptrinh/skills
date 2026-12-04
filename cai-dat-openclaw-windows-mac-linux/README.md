# cai-dat-openclaw-windows-mac-linux

Cài đặt OpenClaw trên Windows, macOS và Linux với gateway local, Token Codex mặc định tại `https://codex.anhlaptrinh.vn/v1`, model `gpt-6.2-sol` khi người dùng cung cấp API key, chỉ dùng ba model `gpt-6.2-sol`, `GPT-6.1-terra`, `gpt-6.2-astra`; không tự bật DeepSeek.

Phiên bản cài đặt yêu cầu từ `openclaw@2026.10.6` trở lên (mặc định installer dùng `2026.11.2`, có thể truyền `OPENCLAW_VERSION` / `-OpenClawVersion` bất kỳ bản stable `>= 2026.10.6`), không tự dùng dist-tag `latest` trôi nổi. Nếu OpenClaw đã có bản `>= 2026.10.6` và người dùng không chỉ định bản khác, installer giữ nguyên không hạ bản; nếu chưa có hoặc `< 2026.10.6`, installer cài mới/cập nhật. Node.js phải đạt engines của bản đích (`>=24.22.1 <25 || >=26.12.1` cho `2026.10.x`, `>=24.16.0 <25 || >=26.1.0` cho `2026.11.x+`); installer từ chối Node không tương thích và kiểm tra `openclaw --version >= 2026.10.6` trước khi cấu hình Gateway.
