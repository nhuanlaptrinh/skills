<!-- zalo-dm-group-member:start -->
## Zalo: nhắn riêng (DM) cho thành viên trong group, kể cả người chưa kết bạn

Áp dụng khi được yêu cầu "nhắn riêng cho @X", "DM cho X" từ trong một group Zalo.

1. **Không chỉ tra danh sách bạn bè.** Công cụ `zalouser` action `friends` chỉ tìm trong danh sách bạn bè, nên người chưa kết bạn sẽ trả `[]`. Kết quả `[]` KHÔNG có nghĩa là không tìm được người đó.
2. **Lấy userId của thành viên từ danh sách thành viên group.** Group ID là phần số trong session key hiện tại `agent:main:zalouser:group:<GROUP_ID>` (hoặc `chat_id` trong Conversation info). Chạy bằng exec:
   `openclaw directory groups members --channel zalouser --group-id <GROUP_ID> --json`
   (lệnh chỉ đọc, mất khoảng 30–40 giây). So khớp tên hiển thị với người được @ (bỏ qua khác biệt dấu/hoa thường). Nếu có nhiều người trùng tên, hỏi lại người yêu cầu.
3. **Gửi DM bằng `threadId` là userId số của người đó:**
   - Công cụ `zalouser`: `{"action":"send","threadId":"<USER_ID>","isGroup":false,"message":"..."}`.
   - Hoặc công cụ `message`: `action="send"`, `channel="zalouser"`, `target="user:<USER_ID>"`.
4. **Tham số `profile` của công cụ `zalouser` là tên hồ sơ đăng nhập Zalo của bot (mặc định `default`), KHÔNG phải người nhận.** Không bao giờ điền tên người vào `profile`; bỏ trống tham số này. Nếu điền sai, lệnh gửi lỗi ngay trong máy (`No saved Zalo session for profile ...`) và không có tin nào được gửi.
5. **Luôn truyền `threadId` rõ ràng khi gửi DM.** Nếu thiếu `threadId`, công cụ `zalouser` tự lấy đích là cuộc trò chuyện hiện tại (group), nên tin DM có thể đi vào group hoặc sai người.
6. Chỉ báo "đã nhắn riêng" khi kết quả gửi có `messageId` / biên nhận. Nếu lỗi `unknown_after_send`, không tự gửi lại; báo đúng là chưa xác nhận được.
7. Sau khi gửi (hoặc thất bại), báo lại ngắn gọn cho người yêu cầu trong group: đã gửi riêng cho ai, thành công hay chưa, messageId nếu có.
<!-- zalo-dm-group-member:end -->
