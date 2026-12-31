---
name: 9router-server-context-guard
description: "Cài đặt, vận hành, kiểm thử, tinh chỉnh hoặc rollback lớp chống tràn context phía server (mặc định Proactive 250k→190k chạy thẳng trên Model chính + giữ trọn 100% lời dặn của khách + Fast-Probe 4.5s + Fallback Hop-Fit + Reactive Rescue 5 pha + chuẩn hóa mã lỗi OpenAI context_length_exceeded) trên hệ thống codex.anhlaptrinh.vn / 9Router Reliable Proxy (127.0.0.1:20129) mà không cần cấu hình config.toml trên máy khách hàng."
---

# 9Router Server-Side Context Guard (`codex.anhlaptrinh.vn`)

Bảo vệ toàn bộ khách hàng gọi API qua `https://codex.anhlaptrinh.vn/v1`, `https://api-codex.anhlaptrinh.vn/v1` và `https://9router.anhlaptrinh.vn` khỏi lỗi tràn cửa sổ ngữ cảnh (`HTTP 400 [input_too_large]`, `context_length_exceeded`, `prompt is too long`, `413 Request body too large`) **ngay từ phía máy chủ**, đồng thời giữ phiên làm việc không tự ép mức suy luận cao ở phía máy chủ. Client Codex mặc định dùng **Light** (`low`), còn `xhigh`/Extra High chỉ chạy khi client hoặc người dùng yêu cầu rõ.

## Khi nào sử dụng

- Khi khách hàng dùng Codex Extension (Antigravity / VS Code), Codex Desktop, Codex CLI, OpenClaw, Cursor, Cline hoặc OpenAI SDK qua `codex.anhlaptrinh.vn/v1` chạy phiên chat dài (`> 250k`, `> 500k` hoặc `> 1M` tokens).
- Khi cần kiểm tra log thu gọn chủ động (`context_guard_proactive`), chuyển chế độ `CONTEXT_GUARD_MODE` (`proactive` / `reactive` / `off`), tinh chỉnh ngưỡng `250k → 190k` hoặc Fast-Probe `4.5s`, chạy unit test, triển khai lên VPS khác dùng kiến trúc `9Router + reliable_chat_proxy`, hoặc rollback an toàn.

## Đường dẫn & Thành phần hệ thống

- Thư mục project: `/root/Automation/9router/reliable_chat_proxy`
- Module chống tràn: `/root/Automation/9router/reliable_chat_proxy/context-guard.mjs`
- Module cầu nối DeepSeek & dịch ngược DSML: `/root/Automation/9router/reliable_chat_proxy/dsml-bridge.mjs`
- Server proxy tích hợp: `/root/Automation/9router/reliable_chat_proxy/server.mjs`
- Bộ kiểm thử tự động: `/root/Automation/9router/reliable_chat_proxy/server.test.mjs`
- Systemd unit nguồn: `/root/Automation/9router/reliable_chat_proxy/openclaw-9router-reliable-proxy.service`
- Systemd user unit active: `/root/.config/systemd/user/openclaw-9router-reliable-proxy.service`
- Cổng lắng nghe: `http://127.0.0.1:20129` (đứng trước `9router.service` tại `http://127.0.0.1:20128`)
- Ingress Nginx đi qua lớp bảo vệ này:
  - `/etc/nginx/sites-available/codex.anhlaptrinh.vn` (`/v1`, `/v1/` -> `127.0.0.1:20129`)
  - `/etc/nginx/sites-available/api-codex.anhlaptrinh.vn` (`/v1`, `/v1/` -> `127.0.0.1:20129`)
  - `/etc/nginx/sites-available/9router.anhlaptrinh.vn` (`/` -> `127.0.0.1:20129`)

## Cơ chế hoạt động (`CONTEXT_GUARD_MODE=proactive` mặc định: `250k → 190k`)

1. **Chủ động thu gọn `> 250k → ~190k` để chạy thẳng trên Model chính `cx/*` (`Proactive Primary-Model Compaction`)**:
   - Mọi phiên chat dưới `250,000` tokens đi qua nguyên vẹn `100%` từng byte.
   - Ngay khi phiên chat vượt `250,000` tokens (dưới mốc `272k` bị OpenAI nhân đôi đơn giá/quota long-context), proxy chủ động lược bỏ rác log tool trung gian cũ về `~190,000` tokens **trước khi gửi lên Hop 1** (`cx/gpt-6.2-sol`, `cx/gpt-6.1-terra`, `cx/gpt-6.2-astra`...). Nhờ đó phiên dài `300k–1.5M+` tokens vẫn chạy ổn định với mức suy luận mặc định **Light** (`low`) mà không đốt cạn TPM. `xhigh`/Extra High chỉ áp dụng khi client hoặc người dùng yêu cầu.
2. **Giữ trọn 100% lời dặn của khách qua mọi lượt (`buildDroppedUserInstructionsDigest`)**:
   - Khi lược bỏ các bước tool trung gian cũ, proxy tự trích xuất và giữ lại biên niên sử **toàn bộ các tin nhắn `role: "user"`** từ đầu tới giữa cuộc trò chuyện (giữ cả phần đầu và phần cuối của tin nhắn dài chứa `<environment_context>` trên IDE), nên Model chính không bao giờ quên yêu cầu gốc lẫn các thay đổi yêu cầu giữa chừng.
3. **Đếm token BPE theo lớp ký tự & chuẩn hóa bảng trần Model (`estimateStringTokens` + `getModelContextBudget`)**:
   - Phân tách dấu câu code/JSON dày đặc (`* 0.72`), chữ số (`/ 2.2`), chữ cái ASCII (`/ 3.6`), khoảng trắng (`/ 4.5`), tiếng Việt có dấu / Unicode đa byte (`* 0.85`), và ảnh chụp màn hình Base64 (`1,600` vision tokens/ảnh).
   - Bảng trần khớp catalog 9Router `0.5.123`: `cx/*` (gồm cả `cx/gpt-5.4`, `cx/gpt-5.5`, `cx/gpt-5.6-*`, `cx/gpt-6*`) = `1,000,000` tokens; `gpt-5.4-mini` / `nano` = `400,000`; `xai/*` = `500,000` (target `395k`); `ds/*` = `131,072` (target `95k`); model chưa rõ sức chứa trả `null` để không bao giờ bỏ cuộc sớm.
4. **Fast-Probe Header Timeout `4.5s` & Tối đa 1 lần thử lại ngắn (`Point 2 Fix`)**:
   - Trên `/v1/responses`, proxy **chỉ** giữ chân thử lại `cx/*` tối đa **`1` lần** (`RESPONSES_CX_RATE_LIMIT_RETRIES=1`, chờ `1.0s–1.6s`) khi upstream báo rõ `reset after <= 2.5s` (`RESPONSES_CX_SHORT_RESET_MAX_MS=2500`). Nếu thiếu `reset after` hoặc cooldown `> 2.5s`, proxy chuyển sang Hop dự phòng ngay lập tức (`0ms` chờ).
   - Lượt thử lại áp dụng **`FAST_PROBE_HEADER_TIMEOUT_MS=4500` (`4.5s`) chỉ tính tới khi nhận HTTP headers**: nếu 9Router bị kẹt xoay vòng qua dàn account hết quota lâu hơn `4.5s`, proxy ngắt ngay (`fast_probe_timeout`) để chuyển sang `xai/grok-4.7` (triệt tiêu tình trạng khách chờ vô ích `7s–23s`). Ngay khi nhận được HTTP `200` headers, bộ đếm `4.5s` được hủy lập tức để luồng suy nghĩ theo mức client yêu cầu stream trọn vẹn. Client mặc định là **Light** (`low`), còn `Extra High` chỉ áp dụng khi được yêu cầu.
5. **Thuật toán cắt 5 pha triệt để 100% + Fallback Hop-Fit + Reactive Rescue + Không bỏ cuộc sớm**:
   - **Pha 1**: Gọt phần giữa tool output cũ, `custom_tool_call.input` (`apply_patch` diff cũ), `reasoning_content` cũ và ảnh/file Base64 cũ; giữ nguyên `6` cụm lượt gần nhất.
   - **Pha 2 (`Fill-to-Budget Sliding Window`)**: Cửa sổ trượt lấp đầy ngân sách theo cụm nguyên tử `[reasoning + call + output]` (không bao giờ để mồ côi `call_id` / `tool_call_id`) kèm bảng tổng hợp toàn bộ lời dặn của khách. Nếu gặp một cụm lượt gần có tool output / diff / log quá lớn không nhét vừa phần ngân sách còn lại, Proxy **tự động gọt phần giữa của riêng cụm lượt đó ngay tại chỗ** (thay vì `break` bỏ cuộc sớm) rồi tiếp tục lùi lên giữ thêm các lượt trước đó cho tới khi lấp đầy sát mục tiêu (`~165k–188k`).
   - **Pha 3**: Cắt phần giữa các tool output & `custom_tool_call.input` quá lớn còn lại.
   - **Pha 4**: Chia ngân sách ký tự cho **tổng số item thực tế** (xử lý gọn cả lượt có `25–50+` tool chạy song song và cả `text` / `input_text` / `output_text`).
   - **Pha 5 (`Hard-Fit Guarantee`)**: Chỉ khi một cụm `tool_step` đơn lẻ chứa `function_call.arguments` JSON khổng lồ vượt cả ngân sách đích mới tóm tắt nguyên tử cụm `tool_step` đó sang text an toàn (tuyệt đối **không bao giờ chạm hay xóa nhóm `reasoning_only`** để bảo toàn chữ ký `encrypted_content`).
   - Nếu vẫn nhảy sang Hop dự phòng hoặc gặp lỗi tràn từ upstream: tự chạy `context_guard_hop_fit`, `context_guard_reactive_rescue` (tối đa `2` pass khi có tiến triển), luôn thử tiếp các Hop chưa biết trần (`null`) hoặc có trần lớn hơn ở phía sau trong Combo, và chuẩn hóa lỗi cuối cùng về chuẩn OpenAI `code: "context_length_exceeded"`.
6. **Cầu nối tương thích DeepSeek & Tự dịch ngược `DSML → OpenAI Tool Call` (`dsml-bridge.mjs`)**:
   - Khi request gọi hoặc fallback sang `ds/*`: tự động bung phẳng nhóm tool `type: "namespace"` của Codex `0.171+` / `0.174+`, lược các tool server-only không tên (`tool_search`), và tắt `reasoning` / `reasoning_effort` ở các lượt có `tools` để tránh xung đột sinh thẻ `<｜｜DSML｜｜>`.
   - Tự dọn sạch các thẻ `<｜DSML｜>` / `<｜｜DSML｜｜>` cũ bị dính trong tin nhắn `assistant` của lịch sử gửi lên (`dsml_history_sanitized`) để các phiên đang dở không bị ngộ nhận mất kết nối tool.
   - Nếu `ds/*` vẫn sinh ra thẻ `<｜DSML｜>` / `<｜｜DSML｜｜>` trong luồng trả lời, Proxy tự giữ trong bộ đệm (không để lọt chữ `DSML` ra màn hình khách) và biên dịch trực tiếp sang gói sự kiện `custom_tool_call` (`exec`, `apply_patch`...) hoặc `function_call` / `tool_calls` chuẩn OpenAI (`dsml_tool_call_transpiled`).
7. **Xoay chéo Tam giác Codex `sol ↔ terra ↔ astra` tận dụng tối đa quota Codex (`applyCxSiblingRotation`)**:
   - Mặc định bật `CX_SIBLING_ROTATION=on` với `CX_SIBLING_MODELS=cx/gpt-6.2-sol,cx/gpt-6.1-terra,cx/gpt-6.2-astra`: mọi Combo có model chính thuộc họ `cx/*` tự động xoay hết qua cả 3 model anh em cùng họ OpenAI Codex (`sol → terra → astra`, hoặc `astra → terra → sol`) đồng thời lọc bỏ hop chết `openai/gpt-6.2-sol` (`404`) và khử trùng lặp combo lồng nhau trước khi mới phải rơi xuống `xai/*` hay `ds/*`.
   - Các hop anh em `cx/*` dự phòng (`index > 0`) được gọi ngay lập tức (`0ms` chờ) không cộng dồn thời gian sleep của Hop 1, đồng thời tự động áp chốt chặn **`FAST_PROBE_HEADER_TIMEOUT_MS=4500` (`4.5s` chờ HTTP headers; hủy ngay khi nhận `200` headers để không cắt luồng suy nghĩ dài)** và **ngân sách kiên nhẫn `CX_SIBLING_PATIENCE_MAX_MS=15000`** (nếu khách đã chờ `>= 15s` ở Hop 1 thì chỉ thăm dò tối đa 1 hop anh em `4.5s` rồi chuyển thẳng xuống model dự phòng siêu tốc, triệt tiêu hiện tượng cộng dồn `20s + 20s + 20s`).

## Biến môi trường cấu hình

Khai báo trong `openclaw-9router-reliable-proxy.service`:

| Biến môi trường | Mặc định | Ý nghĩa |
|---|---|---|
| `CONTEXT_GUARD_MODE` | `proactive` | `proactive` (mặc định: vượt `250k` gọt về `190k` chạy thẳng trên Model chính), `reactive` (chỉ gọt khi nhảy Hop nhỏ hoặc bị báo lỗi `400`), hoặc `off` (tắt). |
| `CONTEXT_GUARD_PROACTIVE_TRIGGER_TOKENS` | `250000` | Ngưỡng token kích hoạt thu gọn chủ động cho Model chính (dưới mốc `272k` x2 giá của OpenAI). |
| `CONTEXT_GUARD_PROACTIVE_TARGET_TOKENS` | `190000` | Ngân sách token mục tiêu sau khi thu gọn chủ động (chừa `~60k` khoảng thở cho các lượt kế tiếp). |
| `CONTEXT_GUARD_PRESERVE_RECENT_TURNS` | `6` | Số cụm lượt gần nhất được giữ nguyên không gọt ở Pha 1. |
| `CONTEXT_GUARD_TOOL_HEAD_CHARS` | `1600` | Số ký tự đầu giữ lại khi lược bớt tool output cũ. |
| `CONTEXT_GUARD_TOOL_TAIL_CHARS` | `1000` | Số ký tự cuối giữ lại khi lược bớt tool output cũ. |
| `CONTEXT_GUARD_MAX_REACTIVE_RESCUES_PER_HOP` | `2` | Số pass cứu hộ `Reactive Rescue` tối đa trên cùng một Hop khi upstream báo tràn. |
| `RESPONSES_CX_RATE_LIMIT_RETRIES` | `1` | Số lần thử lại tối đa trên cùng Hop `cx/*` cho `/v1/responses` khi có `reset after <= 2.5s`. |
| `RESPONSES_CX_SHORT_RESET_MAX_MS` | `2500` | Chỉ thử lại `cx/*` khi upstream báo rõ `reset after <= 2500ms`; thiếu timer hoặc `> 2.5s` sẽ fallback ngay. |
| `RESPONSES_CX_HOLD_MIN_MS` | `1000` | Thời gian chờ tối thiểu (ms) trước lượt probe lại `cx/*` (`1.0s`). |
| `RESPONSES_CX_HOLD_MAX_MS` | `1600` | Thời gian chờ tối đa (ms) trước lượt probe lại `cx/*` (`1.6s`). |
| `FAST_PROBE_HEADER_TIMEOUT_MS` | `45000` | Giới hạn `45s` chờ HTTP headers ở lượt retry Hop 1 sau rate-limit ngắn (đủ cho `CodexExecutor._peekSseTransientError` của 9Router xử lý theo mức client yêu cầu trước khi nhả header `200`. Client Codex mặc định là Light (`low`)). |
| `CX_SIBLING_HEADER_TIMEOUT_MS` | `45000` | Ngưỡng bảo hiểm riêng `45s` chờ HTTP headers trên các hop anh em `cx/*` dự phòng (`0` = tắt; không dùng ngưỡng ngắn `4.5s` để tránh cắt oan `terra`/`sol` khi 9Router đang buffer header trong lúc client đang xử lý; log `cx_sibling_header_timeout` nếu treo thật). |
| `CX_SIBLING_ROTATION` | `on` (`auto`) | Tự động xoay chéo qua bộ model anh em cùng họ `cx/*` trước khi rơi xuống provider ngoài (`xai/*`, `ds/*`), kèm lọc hop chết `openai/gpt-6.2-sol` và khử trùng lặp combo. |
| `CX_SIBLING_MODELS` | `cx/gpt-6.2-sol,cx/gpt-6.1-terra,cx/gpt-6.2-astra` | Danh sách các model `cx/*` anh em dùng để xoay chéo tận dụng tối đa quota Codex. |
| `CX_SIBLING_PATIENCE_MAX_MS` | `45000` | Ngân sách thời gian chờ tối đa (`45s`) **chỉ tính riêng phần thời gian đã tiêu tốn ở các hop phụ `cx/*`** (`siblingElapsedMs`, không cộng thời gian chết của Hop 1) để đảm bảo `cx/gpt-6.2-astra` luôn được thử khi Hop 2 báo lỗi nhanh (`cx_sibling_patience_skip`). |

## Kiểm thử & Dry-Run (Không chạm production đang chạy)

```bash
cd /root/Automation/9router/reliable_chat_proxy
node --check dsml-bridge.mjs
node --check response-guard.mjs
node --check context-guard.mjs
node --check server.mjs
node --check server.test.mjs
npm test
python3 -m unittest -v test_configure_openclaw.py
systemd-analyze --user verify openclaw-9router-reliable-proxy.service
```

Toàn bộ `npm test` (`66/66` tests) chạy trên mock server cục bộ cổng ngẫu nhiên (`127.0.0.1:0`), không gọi model thật và không tiêu tốn quota.

## Triển khai & Áp dụng cấu hình

Luôn đọc tài liệu trong `/root/_Second_AI_Brain/` và backup vào `/root/_Backups/` trước khi áp dụng:

```bash
BACKUP_DIR="/root/_Backups/$(date -u +%Y%m%dT%H%M%SZ)_proxy_context_guard"
mkdir -p "$BACKUP_DIR" && chmod 700 "$BACKUP_DIR"
cp -a /root/Automation/9router/reliable_chat_proxy/context-guard.mjs \
      /root/Automation/9router/reliable_chat_proxy/server.mjs \
      /root/Automation/9router/reliable_chat_proxy/server.test.mjs \
      /root/Automation/9router/reliable_chat_proxy/openclaw-9router-reliable-proxy.service \
      "$BACKUP_DIR/"
cp -a /root/.config/systemd/user/openclaw-9router-reliable-proxy.service \
      "$BACKUP_DIR/openclaw-9router-reliable-proxy.service.active.before"

install -m 644 /root/Automation/9router/reliable_chat_proxy/openclaw-9router-reliable-proxy.service \
  /root/.config/systemd/user/openclaw-9router-reliable-proxy.service
systemctl --user daemon-reload
systemctl --user restart openclaw-9router-reliable-proxy.service
sleep 1
```

Chỉ restart riêng `openclaw-9router-reliable-proxy.service`; **không** cần restart `9router.service`, `altcp-dashboard.service` hay Docker member containers.

## Nghiệm thu & Theo dõi Log

```bash
systemctl --user is-active 9router.service openclaw-9router-reliable-proxy.service
curl -fsS http://127.0.0.1:20128/api/health
curl -fsS http://127.0.0.1:20129/health
curl -fsS https://codex.anhlaptrinh.vn/api/health
curl -fsS https://api-codex.anhlaptrinh.vn/api/health

# Theo dõi các sự kiện Context Guard & Fast-Probe trực tiếp trên journal (chỉ gồm metadata, không chứa prompt/key):
journalctl --user -u openclaw-9router-reliable-proxy.service --since "30 minutes ago" -o cat --no-pager \
  | grep -E 'proxy_started|context_guard_|responses_cx_rate_limit_hold|fast_probe_timeout|context_overflow_normalized'
```

Ý nghĩa các sự kiện log JSON:
- `proxy_started`: xác nhận `"contextGuardMode":"proactive"`, `"contextGuardProactiveTriggerTokens":250000`, `"contextGuardProactiveTargetTokens":190000`, `"responsesCxRateLimitRetries":1`, `"fastProbeHeaderTimeoutMs":45000`, `"cxSiblingHeaderTimeoutMs":45000`, `"cxSiblingPatienceMaxMs":45000`.
- `context_guard_proactive`: chủ động thu gọn phiên `> 250k` về `<= 190k` để chạy thẳng trên Model chính `cx/*` (kèm `fillRatio`).
- `context_guard_under_target`: cảnh báo tự động khi kết quả nén thấp hơn `50%` mục tiêu (`fillRatio < 0.5`, ví dụ phiên chỉ chứa file Base64 cũ đã được gỡ bỏ) để tiện giám sát chất lượng ngữ cảnh.
- `responses_cx_rate_limit_hold` / `fast_probe_timeout` / `cx_sibling_header_timeout` / `cx_sibling_patience_skip`: thử lại Hop 1 `cx/*` tối đa 1 lần khi `reset <= 2.5s`; các hop anh em `cx/*` dùng ngưỡng riêng `45s` tương thích `_peekSseTransientError` của 9Router và chỉ tính `siblingElapsedMs` (không cộng thời gian chết của Hop 1) để `astra` không bị bỏ qua oan.
- `context_guard_hop_fit`: tự động gọt vừa trần Hop dự phòng (`xai/*`, `ds/*`).
- `context_guard_reactive_rescue`: tự động gọt và thử lại khi gặp lỗi `400` tràn context từ upstream.
- `context_overflow_normalized`: chuẩn hóa lỗi tràn cuối cùng về `code: "context_length_exceeded"`.

## Rollback nhanh

1. **Chuyển nhanh về chế độ `reactive` hoặc `off` không cần lùi code**: Đặt `Environment=CONTEXT_GUARD_MODE=reactive` (hoặc `off`) trong `/root/.config/systemd/user/openclaw-9router-reliable-proxy.service`, chạy `systemctl --user daemon-reload && systemctl --user restart openclaw-9router-reliable-proxy.service`.
2. **Khôi phục hoàn toàn từ bản backup**:
   ```bash
   cp -a "$BACKUP_DIR/context-guard.mjs" /root/Automation/9router/reliable_chat_proxy/context-guard.mjs
   cp -a "$BACKUP_DIR/server.mjs" /root/Automation/9router/reliable_chat_proxy/server.mjs
   cp -a "$BACKUP_DIR/openclaw-9router-reliable-proxy.service.active.before" \
     /root/.config/systemd/user/openclaw-9router-reliable-proxy.service
   systemctl --user daemon-reload
   systemctl --user restart openclaw-9router-reliable-proxy.service
   sleep 1 && curl -fsS http://127.0.0.1:20129/health
   ```

## Quy tắc an toàn bắt buộc

- Tuyệt đối không log nội dung prompt, câu trả lời của khách, header `Authorization`, API key (`sk-...`), email hoặc thông tin nhận diện cá nhân.
- Không mở cổng `20129` ra Internet công cộng (chỉ bind `127.0.0.1:20129` sau Nginx TLS).
- Sau mọi thay đổi quan trọng, cập nhật `/root/_Second_AI_Brain/projects/openclaw_9router_reliable_chat_proxy.md` và `/root/_Second_AI_Brain/06_Nhat_Ky_Thay_Doi.md`.
