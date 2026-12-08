---
name: codex-context-guard
description: "Chẩn đoán, gỡ kẹt và cấu hình chống tràn cửa sổ ngữ cảnh (context window overflow, HTTP 400 input_too_large, context_length_exceeded, Failed to start sampling, The prompt is too long for this model's context window) cho TẤT CẢ môi trường sử dụng Codex: OpenAI Codex Extension (Antigravity IDE / VS Code — cả ~/.codex mặc định lẫn isolated CODEX_HOME profile), Codex Desktop, Codex CLI (terminal, SSH server, codex exec), agent/automation nền và Docker container trên Windows, macOS, Linux, Remote-SSH. Dùng khi bất kỳ công cụ Codex nào bị kẹt lỗi vượt 500000 hoặc 272000 tokens, auto-compact không kịp nén khi gửi ảnh hoặc chạy nhiều tool, hoặc khi cần đồng bộ model_context_window, model_auto_compact_token_limit, tool_output_token_limit trên client, isolated profile và VPS."
---

# Codex Context Guard — Toàn Diện Cho Mọi Môi Trường Codex (Extension, Desktop, CLI, Isolated Profile & Server)

Khắc phục triệt để lỗi tràn cửa sổ ngữ cảnh `[400]: ... [input_too_large] The prompt is too long for this model's context window` (`context_length_exceeded`, `Failed to start sampling`) và đồng bộ ngưỡng tự động nén (`auto-compact`) an toàn cho **mọi trường hợp sử dụng Codex**:

- **Codex Extension** trong Antigravity IDE / VS Code (cả cấu hình mặc định `~/.codex` lẫn cấu hình cô lập `CODEX_HOME` / `codex-profiles`, trên cửa sổ Local và cửa sổ Remote-SSH).
- **Codex Desktop** trên Windows và macOS.
- **Codex CLI** tương tác trực tiếp trên Terminal máy cá nhân hoặc qua SSH trên máy chủ Linux / macOS / Windows.
- **Headless / Automation / Agent nền** (`codex exec`, OpenClaw ủy quyền `codex:`, CI/CD, hoặc Codex chạy bên trong Docker Member VPS container).

## Cơ Chế Gây Lỗi Cần Nắm

1. **Bước nhảy token vượt trần trước khi kịp nén**: Catalog mặc định (`models_cache.json`) thường đặt `effective_context_window_percent = 95` (ví dụ `475.000 / 500.000` cho dòng `gpt-6.2-sol` / `GPT-6.1-terra`, hoặc `258.400 / 272.000` cho dòng `gpt-6.2-astra`) và chỉ kiểm tra tổng token từ lượt trả lời *trước đó*. Nếu chưa khóa `model_auto_compact_token_limit` đủ thấp và chưa giới hạn `tool_output_token_limit`, một lượt gửi kèm ảnh độ phân giải gốc (`supports_image_detail_original = true`) hoặc đọc nhiều file/log lớn sẽ vọt thẳng qua trần cứng `500.000` / `272.000` trước khi model bắt đầu sampling.
2. **Mỗi môi trường Codex đọc một `config.toml` riêng**:
   - **Codex Extension / Desktop / CLI trên máy cá nhân**: đọc `~/.codex/config.toml` (hoặc `$CODEX_HOME/config.toml` nếu khởi chạy qua isolated profile của `cau-hinh-alt-codex`) trên **máy khách**.
   - **Codex Extension qua Remote-SSH / Codex CLI trên VPS**: tiến trình `codex app-server` hoặc `codex` chạy trực tiếp trên máy chủ nên đọc `~/.codex/config.toml` (hoặc `$CODEX_HOME/config.toml`) trên **máy chủ** (độc lập hoàn toàn với máy khách).
   - **Codex trong Docker container**: đọc `/root/.codex/config.toml` hoặc `/home/*/.codex/config.toml` bên trong từng container.
3. **Kẹt lặp vô tận (Deadlock)**: Lỗi HTTP `400` bị chặn ở cổng API trước khi model đọc tin nhắn. Gõ tiếp *"sửa lỗi và làm tiếp"* ở cuối luồng chat (hoặc `codex resume` vào phiên đã tràn) chỉ nối thêm token vào lịch sử đã vượt trần làm lỗi lặp lại.

## Nguyên Tắc An Toàn Bắt Buộc

- Không đọc, không in và không chỉnh sửa `auth.json`, API key, bearer token, MCP secret hay `base_url` hiện có.
- Các khóa `model_context_window`, `model_auto_compact_token_limit`, `tool_output_token_limit`, `project_doc_max_bytes` bắt buộc nằm ở **đầu file `config.toml`** (trước mọi thẻ `[section]`). Luôn dùng `scripts/apply_codex_context_guard.py` để ghi nguyên tử và kiểm tra toàn vẹn TOML, tuyệt đối không dùng `echo >> config.toml` (sẽ làm khóa bị chèn nhầm vào section cuối file).
- Luôn chạy `--dry-run` để kiểm tra trước khi chạy `--apply`, trừ khi người dùng đã yêu cầu áp dụng trực tiếp.

---

## Quy Trình Thực Hiện

### Bước 1: Gỡ Kẹt Phiên Codex Đang Bị Lỗi `[400] input_too_large`

Tùy theo công cụ người dùng đang chạy:

1. **Trên Codex Extension (Antigravity IDE / VS Code) hoặc Codex Desktop**:
   - **Không** gõ thêm tin nhắn mới ở cuối luồng đang lỗi.
   - Kéo lên tin nhắn ngay trước lỗi `[400]` đầu tiên (thường là tin nhắn đính kèm ảnh lớn hoặc yêu cầu đọc nhiều file nặng), chọn **Edit / Revert (Sửa / Quay lại mốc này)** để cắt bỏ phần lịch sử vượt trần, sau đó gửi `/compact` để nén gọn ngữ cảnh trước khi làm tiếp.
   - Nếu ngay từ lượt đầu cuộc trò chuyện đã sát trần không thể gọi `/compact`, mở **New Thread (Trò chuyện mới)** và trỏ trực tiếp tới các file đang làm dở trong workspace.
2. **Trên Codex CLI (Terminal / SSH)**:
   - Nếu đang ở trong giao diện TUI và phiên chưa vượt cứng ở lượt trước, chạy `/compact`; nếu `/compact` cũng bị chặn `400`, thoát phiên hiện tại và mở phiên `codex` mới (không `codex resume` lại session ID đã tràn).
3. **Trên Automation / Headless (`codex exec`, OpenClaw delegate, batch script)**:
   - Áp dụng Bước 2 để khóa `tool_output_token_limit` + `model_auto_compact_token_limit` trước khi chạy lại task, đồng thời khởi tạo lượt `codex exec` mới thay vì nối tiếp session đã tràn.

### Bước 2: Khóa Ngưỡng Chống Tràn Trên Mọi Môi Trường Codex

Chọn preset phù hợp (mặc định luôn ưu tiên `universal`):

| Preset | `model_context_window` | `model_auto_compact_token_limit` | `tool_output_token_limit` | `project_doc_max_bytes` | Khi nào dùng |
| :--- | :---: | :---: | :---: | :---: | :--- |
| `universal` *(mặc định)* | `272000` | `180000` | `10000` | `65536` | An toàn tuyệt đối cho **mọi model** (chuyển đổi tự do giữa `gpt-6.2-sol` 500k, `GPT-6.1-terra` 500k, `gpt-6.2-astra` 272k và các model OpenAI/Codex chuẩn mà không bao giờ tràn). |
| `high-500k` | `400000` | `240000` | `12000` | `65536` | Chỉ dùng khi cố định hoàn toàn trên các model có trần $\ge 500.000$ tokens (`gpt-6.2-sol` / `GPT-6.1-terra`). |

Đặt đường dẫn tới script (`<skill-dir>/scripts/apply_codex_context_guard.py`) và chạy theo môi trường:

#### 1. Trên Windows (PowerShell — Codex Extension, Codex Desktop, Codex CLI & Isolated Profiles)

```powershell
# Kiểm tra hiện trạng của profile mặc định hoặc $env:CODEX_HOME hiện tại (dry-run)
python "<skill-dir>\scripts\apply_codex_context_guard.py" --dry-run

# Áp dụng đồng loạt cho mọi user (.codex) VÀ mọi isolated profile (codex-profiles\*\.codex) trên máy
python "<skill-dir>\scripts\apply_codex_context_guard.py" --all-users --apply

# Hoặc chỉ định đích danh một file config.toml cụ thể
python "<skill-dir>\scripts\apply_codex_context_guard.py" --config "C:\duong-dan\.codex\config.toml" --apply
```

#### 2. Trên macOS & Linux (Bash / Zsh — Codex Extension, Desktop, CLI, VPS Host & Isolated Profiles)

```bash
# Kiểm tra hiện trạng cho user / $CODEX_HOME hiện tại
python3 "<skill-dir>/scripts/apply_codex_context_guard.py" --dry-run

# Áp dụng cho user / $CODEX_HOME hiện tại
python3 "<skill-dir>/scripts/apply_codex_context_guard.py" --apply

# Áp dụng cho toàn bộ user (/root/.codex, /home/*/.codex, /Users/*/.codex) VÀ mọi isolated profile (codex-profiles/*/.codex):
python3 "<skill-dir>/scripts/apply_codex_context_guard.py" --all-users --apply
```

#### 3. Đồng bộ đồng thời cả Máy khách lẫn nhiều Máy chủ VPS qua OpenSSH (Từ Windows / macOS / Linux)

Script truyền trực tiếp qua `ssh` mà không cần copy file thủ công lên máy chủ:

```bash
# Kiểm tra đồng loạt cả máy khách hiện tại + các máy chủ Linux/macOS
python "<skill-dir>/scripts/apply_codex_context_guard.py" --include-local --ssh user@your-vps --all-users --dry-run

# Áp dụng đồng loạt sau khi xác nhận dry-run
python "<skill-dir>/scripts/apply_codex_context_guard.py" --include-local --ssh user@your-vps --all-users --apply
```

*(Nếu máy chủ SSH đích chạy Windows OpenSSH Server, thêm `--remote-os windows`; nếu SSH dùng cổng riêng, thêm `--ssh-port <port>`).*

#### 4. Áp dụng cho Codex bên trong Docker Container (Member VPS / Dev Container)

```bash
# Kiểm tra dry-run bên trong container mà không cần chép script vào container
docker exec -i <container-name> python3 - --all-users --dry-run < "<skill-dir>/scripts/apply_codex_context_guard.py"

# Áp dụng bên trong container
docker exec -i <container-name> python3 - --all-users --apply < "<skill-dir>/scripts/apply_codex_context_guard.py"
```

### Bước 3: Nạp Lại Cấu Hình & Nghiệm Thu Theo Từng Môi Trường

1. **Codex Extension trong Antigravity IDE / VS Code** (trên cả cửa sổ Local lẫn cửa sổ Remote-SSH):
   - Nhấn `Ctrl + Shift + P` (macOS: `Cmd + Shift + P`) $\rightarrow$ chạy **`Developer: Reload Window`** (hoặc **`Developer: Restart Extension Host`**) để tiến trình `codex app-server` nạp `config.toml` mới.
   - Nếu sau khi reload xuất hiện thông báo *"This is open in another app. Close it there to continue here."*, dọn writer lock mồ côi trong `~/.codex/thread-writer-locks/` theo skill `fix-codex-antigravity-extension`.
2. **Codex Desktop**:
   - Đóng hoàn toàn ứng dụng (Quit) và mở lại.
3. **Codex CLI & Automation (`codex`, `codex exec`)**:
   - Có hiệu lực ngay lập tức ở lệnh `codex` / `codex exec` kế tiếp (nếu đang mở sẵn một phiên TUI tương tác trên terminal, thoát ra và mở phiên mới).
4. **Nghiệm thu**:
   - Chạy lại script với `--dry-run` (hoặc `--all-users --dry-run` / `--json`) và xác nhận trạng thái báo `ĐÃ CHUẨN (KHÔNG ĐỔI)` (`"changed": false`) trên toàn bộ môi trường mục tiêu.

---

## Tùy Chọn Nâng Cao Cho Máy Chủ AI Gateway / Custom Proxy

Khi người dùng tự vận hành máy chủ AI Gateway / Reverse Proxy (như 9Router hoặc cổng Responses/Chat tương thích OpenAI) và muốn chuẩn hóa phản hồi HTTP `400` (`input_too_large`) về mã chuẩn `"code": "context_length_exceeded"` để mọi Codex client (Extension, Desktop, CLI) phân loại đúng lỗi ở tầng giao thức, đọc chi tiết tại [references/gateway-error-normalization.md](references/gateway-error-normalization.md).
