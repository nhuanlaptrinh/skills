---
name: codex-context-guard
description: "Gỡ kẹt và khóa ngưỡng chống tràn context window (HTTP 400 input_too_large, context_length_exceeded, Failed to start sampling, vượt 500k/272k tokens) cho mọi môi trường Codex: Codex Extension (Antigravity / VS Code, gồm cả isolated CODEX_HOME), Codex Desktop, Codex CLI, codex exec, Remote-SSH VPS và Docker trên Windows, macOS, Linux."
---

# Codex Context Guard

Khóa ngưỡng tự động nén (`auto-compact`) chống lỗi `[400] [input_too_large] The prompt is too long for this model's context window` trên mọi môi trường dùng Codex (Extension, Desktop, CLI, Isolated Profile, Remote-SSH VPS, Docker).

## Nguyên Tắc Bắt Buộc

- Không đọc, in hay sửa `auth.json`, API key, token, model hoặc `base_url`.
- 4 khóa `model_context_window`, `model_auto_compact_token_limit`, `tool_output_token_limit`, `project_doc_max_bytes` phải nằm ở **đầu `config.toml`** (trước mọi `[section]`). Luôn dùng `scripts/apply_codex_context_guard.py` (tự backup `config.toml.bak-*` + kiểm tra TOML), không dùng `echo >> config.toml`.
- Lưu ý: Cửa sổ IDE Local đọc `config.toml` trên **máy khách**; cửa sổ **Remote-SSH** hoặc CLI trên server đọc `config.toml` trên **máy chủ**.

## 0. Tải Nhanh Skill (Nếu Máy Chưa Có Sẵn Local)

Chỉ tải riêng 4 file của skill từ `https://raw.githubusercontent.com/nhuanlaptrinh/skills/main/codex-context-guard/` (`SKILL.md`, `agents/openai.yaml`, `references/gateway-error-normalization.md`, `scripts/apply_codex_context_guard.py`) vào `~/.agents/skills/codex-context-guard` (và `~/.codex/skills/codex-context-guard` nếu cần), không clone toàn bộ repo.

## 1. Gỡ Kẹt Phiên Đang Dính Lỗi `[400] input_too_large`

- **Codex Extension / Desktop**: Không gõ thêm ở cuối luồng $\rightarrow$ kéo lên tin nhắn ngay trước lỗi `[400]` đầu tiên, chọn **Edit / Revert** rồi gửi `/compact` (hoặc mở **New Thread** nếu lượt đầu đã tràn).
- **Codex CLI / Automation (`codex`, `codex exec`)**: Chạy `/compact` hoặc mở phiên mới (không `resume` phiên đã tràn).

## 2. Khóa Ngưỡng Chống Tràn

| Preset | `model_context_window` | `model_auto_compact_token_limit` | `tool_output_token_limit` | `project_doc_max_bytes` | Phạm vi |
| :--- | :---: | :---: | :---: | :---: | :--- |
| `universal` *(mặc định)* | `272000` | `180000` | `10000` | `65536` | An toàn cho mọi model (`gpt-6.2-sol`, `GPT-6.1-terra`, `gpt-6.3-astra`, OpenAI Codex). |
| `high-500k` | `400000` | `240000` | `12000` | `65536` | Chỉ dùng khi cố định model trần $\ge 500\text{k}$ (`Sol` / `Terra`). |

Chạy `python` (Windows) hoặc `python3` (macOS/Linux) với `<skill-dir>/scripts/apply_codex_context_guard.py`:

```bash
# 1. Kiểm tra & áp dụng cho toàn bộ user (.codex) + isolated profile (codex-profiles/*/.codex) trên máy hiện tại:
python3 "<skill-dir>/scripts/apply_codex_context_guard.py" --all-users --dry-run
python3 "<skill-dir>/scripts/apply_codex_context_guard.py" --all-users --apply

# 2. Chỉ định riêng 1 file config.toml:
python3 "<skill-dir>/scripts/apply_codex_context_guard.py" --config "/path/to/.codex/config.toml" --apply

# 3. Đồng bộ cả máy khách + các VPS qua SSH (thêm --remote-os windows hoặc --ssh-port <port> nếu cần):
python3 "<skill-dir>/scripts/apply_codex_context_guard.py" --include-local --ssh user@your-vps --all-users --apply

# 4. Áp dụng vào bên trong Docker container:
docker exec -i <container> python3 - --all-users --apply < "<skill-dir>/scripts/apply_codex_context_guard.py"
```

## 3. Nạp Lại & Nghiệm Thu

- **Antigravity IDE / VS Code** (cả Local & Remote-SSH): `Ctrl+Shift+P` (`Cmd+Shift+P`) $\rightarrow$ **`Developer: Reload Window`** (nếu báo *"This is open in another app..."*, dọn lock mồ côi trong `~/.codex/thread-writer-locks/`).
- **Codex Desktop**: Thoát hẳn và mở lại. **Codex CLI**: Hiệu lực ngay ở phiên mới.
- **Nghiệm thu**: Chạy lại `--all-users --dry-run` xác nhận `ĐÃ CHUẨN (KHÔNG ĐỔI)`.
- *(Tùy chọn cho tự vận hành 9Router / Custom Gateway)*: Chuẩn hóa HTTP `400` về `"code": "context_length_exceeded"` theo [references/gateway-error-normalization.md](references/gateway-error-normalization.md).
