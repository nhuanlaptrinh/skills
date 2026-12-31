---
name: openclaw-9router-overload-recovery
description: Diagnose, install, verify, repair, or roll back the reliable local proxy used when OpenClaw agents receive HTTP 200/SSE responses whose assistant text contains an upstream overload or generic processing-error message. Use for repeated 9Router/Codex error replies, missing retry on successful HTTP responses, Codex account concentration, or model fallback hardening for one agent or all agents on the main VPS.
---

# OpenClaw 9Router Overload Recovery

Recover transient AI failures without forwarding raw upstream error text to Telegram. The proxy recognizes capacity, overload, structured failure, model-not-found, and the exact processing-error template. Named combos are read from SQLite and tried in their exact component order for both Chat Completions and Responses.

## Paths and services

- Project: `/root/Automation/9router/reliable_chat_proxy`
- Proxy service: `openclaw-9router-reliable-proxy.service`
- Upstream 9Router: `http://127.0.0.1:20128`
- Reliable proxy: `http://127.0.0.1:20129`
- OpenClaw config: `/root/.openclaw/openclaw.json`
- 9Router database: `/root/.9router/db/data.sqlite`
- Backups: `/root/_Backups/<timestamp>_openclaw_9router_overload_recovery`

## Safety

- Read the VPS Second AI Brain files and production checklist before changes.
- Obtain explicit authorization before production restart or configuration mutation.
- Never print provider credentials, Telegram tokens, prompts, private messages, or full request bodies.
- Back up `openclaw.json`, the 9Router SQLite database with the SQLite backup API, and affected systemd units.
- Do not call Telegram `getUpdates` while Gateway is running and do not send a real test message without authorization.
- Keep the proxy on loopback. Do not expose port `20129` publicly; if remote member clients need protection, route the existing TLS ingress through the loopback proxy.

## Diagnose

Prove all of the following before applying this recovery:

- OpenClaw transcript contains the exact overload assistant text.
- Provider/model metadata points to the intended 9Router route.
- The transport returned HTTP `200` and `text/event-stream`, so ordinary error fallback did not run.
- Telegram polling, routing, Gateway, CPU, and RAM are healthy.
- Redacted 9Router usage data shows the downstream provider/model and account distribution.
- For model availability failures, check for HTTP `404` with error code `model_not_found`; this is a fallback-triggering condition, not a reason to expose the raw upstream error to OpenClaw.

The proxy intentionally matches only these normalized assistant responses: the known overload variants, `Service temporarily unavailable`, or the complete generic processing-error template with a valid request UUID. Do not broaden the match to arbitrary words such as `error`, because a legitimate assistant answer can contain them.

Successful `text/event-stream` responses are streamed progressively after safe output; lifecycle events and possible error prefixes remain buffered. Once real output/tool calls are sent, a later failure cannot be replayed safely and is logged without duplicating the request. Client disconnects abort the active upstream fetch. Non-streaming responses and upstream statuses remain buffered for classification.

## Dry run

```bash
cd /root/Automation/9router/reliable_chat_proxy
npm test
python3 -m unittest -v test_configure_openclaw.py
python3 -m py_compile configure_9router_routing.py configure_openclaw.py
python3 configure_9router_routing.py
python3 configure_openclaw.py --all-agents
systemd-analyze --user verify openclaw-9router-reliable-proxy.service
```

Dry-run output must show only provider strategy, combo model IDs, local proxy URL, target agent, and model aliases. It must not show API keys.

## Apply

Create a restrictive backup directory first, then run:

```bash
python3 configure_9router_routing.py \
  --apply \
  --backup-dir /root/_Backups/<incident-directory>

install -m 644 openclaw-9router-reliable-proxy.service \
  /root/.config/systemd/user/openclaw-9router-reliable-proxy.service
systemctl --user daemon-reload
systemctl --user restart 9router.service
systemctl --user enable --now openclaw-9router-reliable-proxy.service

python3 configure_openclaw.py --all-agents \
  --apply \
  --backup-dir /root/_Backups/<incident-directory>
openclaw config validate
systemctl --user restart openclaw-gateway.service
```

The reliable proxy reads `/root/.9router/db/data.sqlite` read-only with a 30-second refresh. Named combos use their exact component IDs, with `COMBO_MAX_ATTEMPTS=20` as a safety ceiling; direct non-combo `provider/model` calls (`OVERLOAD_SAME_MODEL_RETRIES=0`, `OVERLOAD_FALLBACK_MODELS=gcli/grok-4.7,ds/deepseek-v4-flash`, `MAX_ATTEMPTS=4`) run the requested model first and, on any upstream failure, fall back immediately to `gcli/grok-4.7` and finally `ds/deepseek-v4-flash`. Nginx API locations `= /v1` and `/v1/` on `codex.anhlaptrinh.vn`, `api-codex.anhlaptrinh.vn`, `tonia.hocvienai.org`, `doitac.anhlaptrinh.vn`, and `cdx.anhlaptrinh.vn` (via `doitac`) point to `20129`; dashboard `/` remains on `8870` (or `8871`/`8872` for partner/storefront apps).

For a single-agent repair, omit `--all-agents` and pass `--agent <agent-id>`.

## Validate

```bash
curl -fsS http://127.0.0.1:20128/api/health
curl -fsS http://127.0.0.1:20129/health
systemctl --user is-active \
  9router.service \
  openclaw-9router-reliable-proxy.service \
  openclaw-gateway.service
openclaw config validate
openclaw channels status --channel telegram --probe --json
journalctl --user -u openclaw-9router-reliable-proxy.service --since "15 minutes ago" -o cat --no-pager
```

Confirm one post-change request uses provider `9rr`, proxy logs `upstream_stream_complete`, `upstream_complete`, or `upstream_retry`, and the exact overload and generic processing-error sentences are absent from new transcript events. Confirm the client receives a normal SSE chunk before upstream `[DONE]`. Do not send a real Telegram test without authorization.

For all-agent changes, also confirm every explicit `agents.entries.*.model` source reference is either `9rr/` or intentionally external, and default text/image models use `9rr/` where they previously used `9r/`.

## Input and output

- Input: OpenAI-compatible `POST /v1/chat/completions` and `POST /v1/responses`; other paths are passed through.
- Output: the first successful non-overload, non-processing-error upstream response.
- Retry order: named combo component IDs exactly as stored in `combos`; direct non-combo calls (`provider/model` or bare non-combo model IDs) run the requested model (`OVERLOAD_SAME_MODEL_RETRIES=0`) and on failure fall back to `gcli/grok-4.7`, then `ds/deepseek-v4-flash` (`MAX_ATTEMPTS=4`, deduplicated if the requested model is already one of those fallbacks).
- Exhaustion: return a sanitized HTTP `503` JSON error; never forward raw overload or generic processing-error assistant text or request IDs.
- Logs: structured metadata only: timestamp, event, attempt, model, status, duration, retry reason. Never log prompt or credentials.

## Rollback

Restore only this incident's files and database backup:

```bash
systemctl --user stop openclaw-gateway.service
systemctl --user disable --now openclaw-9router-reliable-proxy.service
systemctl --user stop 9router.service
install -m 600 /root/_Backups/<incident-directory>/openclaw.json.before \
  /root/.openclaw/openclaw.json
install -m 600 /root/_Backups/<incident-directory>/9router-data.sqlite.before \
  /root/.9router/db/data.sqlite
systemctl --user start 9router.service
systemctl --user start openclaw-gateway.service
openclaw config validate
```

Restore SQLite only while 9Router is stopped. Preserve unrelated later configuration changes; if the incident is old, use a targeted reverse patch instead of copying the whole old config.

After an important change, update `/root/_Second_AI_Brain/06_Nhat_Ky_Thay_Doi.md`.

## Timeout upstream — 2026-09-21

- Reliable proxy mặc định và user unit dùng `REQUEST_TIMEOUT_MS=300000` (300 giây) để không cắt sớm tác vụ PDF/tài liệu nặng.
- Nguồn cấu hình: `/root/Automation/9router/reliable_chat_proxy/server.mjs` và `/root/Automation/9router/reliable_chat_proxy/openclaw-9router-reliable-proxy.service`; user unit active nằm tại `/root/.config/systemd/user/openclaw-9router-reliable-proxy.service`.
- Unit dùng `Wants=9router.service` và `WantedBy=default.target 9router.service` (cập nhật `2026-12-04`) để khi `9router.service` dừng tạm thời lúc bảo trì/VACUUM (`weekly_prune_usage_history.sh`) rồi bật lại, proxy không bị dừng theo và luôn tự động được kéo lên lại cùng `9router.service` (tránh lỗi `502 Bad Gateway` trên port `20129`).
- Nginx `9router.anhlaptrinh.vn` giữ `proxy_read_timeout/proxy_send_timeout=3600s` và route qua `127.0.0.1:20129`.
- Khi thay đổi timeout, backup user unit, source unit, `server.mjs`, 9Router SQLite và OpenClaw config; chạy `npm test`, `node --check`, `systemd-analyze --user verify`, restart riêng proxy rồi kiểm tra `/health`.

## Server-side Context Overflow Guard — 2026-12-08

- Reliable proxy (`127.0.0.1:20129`) tích hợp module `/root/Automation/9router/reliable_chat_proxy/context-guard.mjs` với mặc định `Environment=CONTEXT_GUARD_MODE=proactive` (`250k → 190k`; hỗ trợ `proactive`, `reactive`, `off`), bảo vệ cả `/v1/responses` và `/v1/chat/completions` trên `codex.anhlaptrinh.vn/v1`, `api-codex.anhlaptrinh.vn/v1` và `9router.anhlaptrinh.vn` mà không cần sửa `config.toml` phía máy khách.
- Cơ chế gồm: chủ động thu gọn phiên `> 250,000` tokens về `~190,000` tokens (`context_guard_proactive`, giữ trọn 100% lời dặn `user` qua mọi lượt và bộ đếm token BPE theo lớp ký tự) để chạy thẳng trên Model chính `cx/*` với mức suy luận mặc định Light (`low`). `xhigh`/Extra High chỉ áp dụng khi client hoặc người dùng yêu cầu; chỉ giữ chân thử lại `cx/*` tối đa `1` lần (`1.0s–1.6s`, `RESPONSES_CX_RATE_LIMIT_RETRIES=1`) khi `reset after <= 2.5s` kèm `FAST_PROBE_HEADER_TIMEOUT_MS=45000` (`45s` chờ HTTP headers tương thích với `_peekSseTransientError` của 9Router); tự động thu gọn 5 pha triệt để vừa trần Hop dự phòng (`context_guard_hop_fit` cho `xai/*` 500k và `ds/*` 131k, `cx/gpt-5.4` 1M, không bỏ cuộc sớm trên model chưa biết trần); tự cứu hộ cùng Hop khi gặp HTTP `400` tràn context (`context_guard_reactive_rescue`); và chuẩn hóa lỗi cuối cùng về mã chuẩn OpenAI `code: "context_length_exceeded"` (`context_overflow_normalized`).
- Khi cần kiểm tra, tinh chỉnh hoặc rollback riêng lớp chống tràn context phía server, dùng global skill `/root/.agents/skills/9router-server-context-guard/SKILL.md`.
- Tích hợp kèm module `/root/Automation/9router/reliable_chat_proxy/dsml-bridge.mjs` (Cầu nối tương thích DeepSeek `ds/*` cho Codex Extension `0.171+` / `0.174+` và OpenClaw): tự bung tool `type: "namespace"`, gỡ `reasoning` trên lượt gọi `ds/*` có `tools`, lọc sạch lịch sử cũ trót dính `DSML` (`dsml_history_sanitized`), và tự biên dịch ngược mọi thẻ rò rỉ `<｜DSML｜>` / `<｜｜DSML｜｜>` sang đúng chuẩn OpenAI `custom_tool_call` / `function_call` / `tool_calls` (`dsml_tool_call_transpiled`) mà không bao giờ in chữ `DSML` thô ra màn hình khách. Khi DSML gọi alias namespace như `functions.exec`, bridge chuẩn hóa về tool `exec`; với custom tool input, thứ tự mapping là `input` rồi `command`, sau đó mới dùng fallback tương thích cũ. Thuộc tính phụ như `workdir` không bị đưa vào freeform command.
- Tích hợp xoay chéo Tam giác Codex (`CX_SIBLING_ROTATION=on`, `CX_SIBLING_MODELS=cx/gpt-6.2-sol,cx/gpt-6.1-terra,cx/gpt-6.2-astra`, `CX_SIBLING_HEADER_TIMEOUT_MS=45000`, `CX_SIBLING_PATIENCE_MAX_MS=45000` trong `server.mjs`): tự động xoay hết qua các model anh em cùng họ `cx/*` đang rảnh (lọc bỏ hop lỗi `openai/gpt-6.2-sol` + khử trùng lặp combo) trước khi rơi xuống `xai/*` hoặc `ds/*`. Không dùng chốt cắt ngắn `4.5s` trên hop anh em `cx/*` (tránh cắt oan khi `CodexExecutor._peekSseTransientError` của 9Router giữ HTTP `200` header suốt `10s–40s` xử lý theo mức client yêu cầu), và `cx_sibling_patience_skip` chỉ đếm thời gian tiêu tốn ở các hop phụ `cx/*` (`siblingElapsedMs`, không cộng thời gian chết của Hop 1) để `cx/gpt-6.2-astra` luôn được thử thực tế.

## Image Burst Pacing, Backoff Retry & Native Fallback — 2026-12-09

- Các endpoint tạo/chỉnh ảnh `POST /v1/images/generations` và `POST /v1/images/edits` đi qua hàng đợi tuần tự FIFO trên Reliable Proxy (`IMAGE_MAX_CONCURRENT=1`, `IMAGE_PACING_MIN_MS=1500`, `IMAGE_PACING_MAX_MS=2000`, `IMAGE_QUEUE_MAX_WAIT_MS=300000`): mỗi thời điểm chỉ chạy tối đa `1` ảnh và giữ khoảng nghỉ ngẫu nhiên `1.5s–2.0s` sau khi một ảnh kết thúc trước khi cấp slot cho ảnh kế tiếp (ảnh đầu tiên lúc rảnh vào ngay `0ms`).
- **Retry Backoff thông minh & chuỗi Fallback ảnh (`IMAGE_RETRY_BACKOFF_MS=5000,12000,20000`, `IMAGE_RETRY_MAX_DELAY_MS=25000`, `IMAGE_AUTO_SIZE_FALLBACK=on`, `IMAGE_FALLBACK_MODELS=cx/gpt-image-1.5`)**:
  - Áp dụng cho tất cả mã lỗi tạm thời `429`, `503`, `502`, `500`, `504`, `408`, `425`, `529` và lỗi mạng/timeout (lỗi client `400`/`401`/`403` ở lượt đầu trả về ngay không retry; nếu client ngắt kết nối giữa chừng tự hủy sleep/fetch ngay để nhả slot).
  - Lượt retry giữ nguyên model+size sẽ tôn trọng header `Retry-After` / thời gian `reset after` từ upstream (trần `25s`).
  - Lộ trình 4 bước cho request `cx/gpt-image-2` có truyền `size` cố định (như `1024x1536` / `1536x1024` từ `OpenClawVideoFactory/1.0`):
    1. Lần 1 (`0s`): `cx/gpt-image-2` giữ nguyên `size` gốc.
    2. Lần 2 (`~5s` hoặc theo `Retry-After`): thử lại `cx/gpt-image-2` giữ nguyên `size` gốc (để 9Router xoay sang account Codex thứ 2).
    3. Lần 3 (`12s`, `size_auto_fallback`): thử `cx/gpt-image-2` với `size: "auto"` để 9Router đi thẳng cổng **Codex Native Images API** thay vì bọc vòng qua model chữ `gpt-6-sol` trên `/responses` đang bị `modelLock`.
    4. Lần 4 (`20s`, `model_fallback`): chuyển sang `cx/gpt-image-1.5` (`size: "auto"`) để dùng hạn mức `modelLock_gpt-image-1.5` độc lập (có thể nối thêm model dự phòng ngoài vào `IMAGE_FALLBACK_MODELS` khi bổ sung key mới).
- Các domain đối tác `tonia.hocvienai.org`, `doitac.anhlaptrinh.vn` và `cdx.anhlaptrinh.vn` (proxy qua `doitac`) đều đã chuyển cả `location = /v1` và `location /v1/` từ `127.0.0.1:20128` sang `127.0.0.1:20129` để hưởng toàn bộ lớp bảo vệ retry/fallback/context-guard/image-pacing của Reliable Proxy, triệt tiêu lỗi `HTTP 502` do upstream đóng sớm.

## Direct `provider/model` Fallback to Grok & DeepSeek — 2026-12-16

- Mọi lời gọi thẳng không qua tên combo (`provider/model` như `cx/gpt-6.1-terra`, `gaip/gemini-4-neon`, `xai/*`, `ds/deepseek-chat`... hoặc tên model lẻ không có trong bảng `combos`) trên cả `/v1/chat/completions` và `/v1/responses` đều dùng `OVERLOAD_SAME_MODEL_RETRIES=0`, `OVERLOAD_FALLBACK_MODELS=gcli/grok-4.7,ds/deepseek-v4-flash`, `MAX_ATTEMPTS=4`:
  1. Thử model được chỉ định trước; nếu thành công trả về ngay không đổi hành vi.
  2. Nếu gặp lỗi upstream (`4xx`, `5xx`, timeout header `30s` trên `cx/*`, lỗi mạng, hoặc phản hồi `HTTP 200` chứa mẫu overload/processing-error), chuyển ngay sang `gcli/grok-4.7` (tự thích ứng payload `/v1/responses` qua `prepareGrokCliResponsesPayload` và gọt context nếu cần).
  3. Nếu `gcli/grok-4.7` cũng lỗi, chuyển tiếp về chốt cuối `ds/deepseek-v4-flash` (tự bung `additional_tools`, sửa cặp tool call/output và dịch ngược DSML).

## Combos-Only `/v1/models` & `/v1beta/models` Listing Filter — 2026-12-16

- Mặc định bật `Environment=MODELS_LIST_MODE=combos_only` (hỗ trợ `combos_only` hoặc `all` / `off` để mở lại toàn bộ danh sách ngay lập tức, kèm tùy chọn `MODELS_LIST_HIDE_IDS` phân tách dấu phẩy nếu muốn ẩn combo nội bộ cụ thể) trong `server.mjs`, `combo-routes.mjs` và `openclaw-9router-reliable-proxy.service`:
  - **`GET /v1/models` & `/api/v1/models`**: Chỉ giữ lại các mục Combo (`owned_by === "combo"` và `id` không chứa dấu `/`), ẩn hoàn toàn mọi model `provider/model` (`cx/*`, `gcli/*`, `xai/*`, `ds/*`, `gaip/*`, `bpm/*`, `oc/*`...) khỏi dropdown của IDE/client. Lỗi xác thực (`401`) từ upstream vẫn trả nguyên vẹn.
  - **`GET /v1beta/models` & `/api/v1beta/models`**: Chỉ trả danh sách tên các Combo đang có (`models/<comboName>`), ẩn catalog nội bộ của 9Router.
  - **Tương thích ngược 100% & Bảo toàn trang Admin**: Không chặn chiều thực thi `POST /v1/chat/completions`, `POST /v1/responses`, `POST /v1/images/*`, `POST /v1/audio/*` hay tra cứu đơn lẻ `GET /v1/models/<id>`, nên khách cũ đã cấu hình sẵn `provider/model` vẫn chạy bình thường. API quản trị nội bộ `/api/models`, `/api/providers/*/models`, `/api/combos` của giao diện Admin 9Router giữ nguyên 100%.

## Legacy Model Redirect (`GPT-5.6-luna` -> `GPT-6-luna`) — 2026-12-17

- Mặc định bật `Environment=MODEL_REDIRECTS=gpt-5.6-luna=GPT-6-luna,cx/gpt-5.6-luna=GPT-6-luna,codex/gpt-5.6-luna=GPT-6-luna,openai/gpt-5.6-luna=GPT-6-luna` (so khớp không phân biệt hoa/thường và tự xử lý hậu tố `[1m]`; có thể đặt `MODEL_REDIRECTS=off` để tắt) trong `server.mjs` và `openclaw-9router-reliable-proxy.service`:
  - Khi client gọi `GPT-5.6-luna`, `gpt-5.6-luna`, `cx/GPT-5.6-luna`, `cx/gpt-5.6-luna`, `codex/GPT-5.6-luna`, `codex/gpt-5.6-luna` hoặc `openai/gpt-5.6-luna` trên `/v1/chat/completions`, `/v1/responses`, các endpoint `POST /v1/*` hoặc tra cứu đơn lẻ `GET /v1/models/<id>`, proxy chuyển tiếp trực tiếp sang Combo `GPT-6-luna` (ghi log `model_redirected` không chứa secret) mà không đưa lại `GPT-5.6-luna` vào danh sách công khai `GET /v1/models`.
  - Trường hợp Combo `GPT-6-luna` bị xóa khỏi DB, proxy tự dự phòng qua `gpt-6-luna` hoặc `cx/gpt-6-luna` kèm `OVERLOAD_FALLBACK_MODELS`, triệt tiêu hoàn toàn lỗi `[400] The 'GPT-5.6-luna' model is not supported when using Codex with a ChatGPT account`.

## Zero-Latency (`0ms`) Unknown / Removed Model Fallback to `Codex-Grok` — 2026-12-17

- Mặc định bật `Environment=UNKNOWN_MODEL_FALLBACK_COMBO=Codex-Grok` (có thể đặt `off` để tắt, kèm `MISSING_MODEL_CACHE_TTL_MS=300000`) trong `server.mjs`, `combo-routes.mjs` và `openclaw-9router-reliable-proxy.service` (chạy sau bước ưu tiên `MODEL_REDIRECTS`):
  - **Lớp 1 — Proactive Catalog Pre-Check `0ms` trong RAM (`catalog_unknown_or_removed_model`)**: Proxy tự nạp ngầm danh sách toàn bộ model active từ 9Router (`GET /v1/models` bằng `x-9r-cli-token` lúc khởi động + tự cập nhật liên tục từ luồng `/v1/models` và bảng `combos` + `modelAliases` trong SQLite read-only; khi lệch combo sẽ refresh SQLite tối đa 1 lần/giây để nhận diện combo mới tạo tức thì). Mọi lời gọi tới Combo đã gỡ (`ds-v4-flash`, `alt-cdx-6-astra`, `gemini-4-neon`, `gpt-5.4`, `GPT-5.6`...) hoặc model không tồn tại (`9r/...`, `gemini/...`, `cx/model-la`...) được chuyển hướng **ngay lập tức trong `~0.02ms` tại RAM sang Combo `Codex-Grok`** (`cx/gpt-6.3-astra[1m]` -> `gcli/grok-4.7`) ngay ở `attempt=1`, không tốn `2.8s` gọi thử upstream lỗi và không chạm vào `/v1/embeddings`, `/v1/audio/*`, `/v1/images/*`.
  - **Lớp 2 & 3 — Reactive `0ms`-Wait Catch-All + Negative Cache 5 phút (`unknown_model_reactive_fallback` / `negative_cache_missing_model`)**: Nếu một model có trong catalog nhưng vừa bị upstream ngưng hỗ trợ (trả `model_not_found`, `is not supported when using Codex`, `Invalid model format`, `No active credentials for provider:...`), proxy bỏ qua hoàn toàn thời gian chờ rate-limit hold (`0ms` sleep), chèn ngay `Codex-Grok` vào hop kế tiếp để trả lời thành công, đồng thời đưa tên model lỗi vào Negative Cache 5 phút trong RAM để mọi request sau đó chuyển thẳng sang `Codex-Grok` ở `0ms`.

## Grok (`gcli/*`, `xai/*`) Overload Fast-Failover to Model 2 — 2026-12-17

- Mặc định bật 3 chốt tự nhảy sang Model 2 trong `server.mjs` và `openclaw-9router-reliable-proxy.service` (chỉ kích hoạt khi hop Grok còn Model 2 dự phòng phía sau; nếu Grok là hop cuối cùng như trong `Codex-Grok` thì giữ nguyên không cắt sớm):
  1. **Chốt 1 — Timeout chờ chữ / tool-call thực tế đầu tiên (`GCLI_FIRST_OUTPUT_TIMEOUT_MS=15000`, `15s`)**: Vì `9router` trả `HTTP 200 text/event-stream` header ngay (`~0.3s`) cho `gcli/*` rồi âm thầm stream `reasoning_content` hoặc xếp hàng trước khi sinh chữ thật, bộ đếm `15s` chạy cho tới khi `ResponseProbe.canCommit()` xác nhận có chữ trả lời hoặc tool-call thực tế đầu tiên. Quá `15s` chưa ra chữ thật (`0 byte` gửi về client), proxy ngắt Grok (`outcome: "gcli_first_output_timeout"`) và chuyển ngay sang Model 2 (`cx/gpt-6.3-astra` / `cx/gpt-6.2-sol`); ngay khi đã ra chữ thật trong `< 15s`, bộ đếm tự hủy để câu trả lời dài không bao giờ bị cắt ngang.
  2. **Chốt 2 — Timeout Non-Stream (`GCLI_NONSTREAM_FIRST_HOP_TIMEOUT_MS=25000`, `25s`) & Chống đứng hình gom custom-tool (`GCLI_PRECOMMIT_IDLE_TIMEOUT_MS=20000`, `20s`)**: Request `stream: false` quá `25s` chưa trả xong JSON sẽ ngắt (`gcli_nonstream_timeout`) để qua Model 2; request `/v1/responses` đang buffer custom tool (`exec`, `apply_patch`) nếu đứng hình `20s` không nhả thêm chunk SSE mới sẽ ngắt (`gcli_precommit_idle_timeout`) để qua Model 2.
  3. **Chốt 3 — Tràn tải chủ động `0ms` theo số luồng đồng thời (`GCLI_MAX_INFLIGHT=10`)**: Khi pool `gcli/*` (`grok-cli`) đang có sẵn `>= 10` request chạy đồng thời, request thứ `11` trở đi không phải xếp hàng chờ `15s` mà tràn thẳng sang Model 2 ở `0ms` (`gcli_inflight_overflow`), tự giải phóng slot trong `finally` khi request hoàn tất (đặt `0` để tắt).

## Option 1A — Enforce 100% Chat/Responses Through Combos (`COMBO_ONLY_MODE=match_or_fallback`) — 2026-12-17

- Mặc định bật `Environment=COMBO_ONLY_MODE=match_or_fallback` (hỗ trợ `match_or_fallback` / `1a`, `strict_fallback` / `1b`, hoặc `off`) trong `server.mjs` và `openclaw-9router-reliable-proxy.service` với độ trễ xử lý `~0.01ms` trong RAM (`0ms` chờ mạng):
  1. **Khớp đúng tên Combo active** (hoặc ưu tiên `MODEL_REDIRECTS` như `GPT-5.6-luna` -> `GPT-6-luna`): chạy đúng Combo đó.
  2. **Khách gọi thẳng `provider/model` hoặc tên khác hoa/thường** (`cx/gpt-6.1-terra`, `gpt-6.1-terra`, `9r/GPT-6.1-terra`, `cx/gpt-6.2-sol`, `cx/gpt-6.3-astra[1m]`, `xai/grok-4.7`...): tự bóc tiền tố `provider/` và hậu tố (`[1m]`, `-high`, `-review`, `-build-fast`...) để ánh xạ trực tiếp vào **Combo trùng tên** (`direct_provider_mapped_to_combo` / `case_mapped_to_combo`) ngay từ `attempt=1`, đảm bảo 100% tuân theo thứ tự model anh điều phối trên giao diện Combo 9Router.
  3. **Mọi `provider/model` hoặc model lẻ không có Combo tương ứng** (`ds/deepseek-chat`, `gaip/gemini-4-carbon`, `bpm/*`, `oc/*`, `ds-v4-flash`...): chuyển thẳng sang Combo mặc định `Codex-Grok` (`direct_provider_fallback_combo` / `non_combo_fallback_combo`) ở `0ms`.
  4. **Vùng an toàn giữ nguyên**: Không áp dụng cho `/v1/images/*`, `/v1/audio/*`, `/v1/embeddings` và toàn bộ `/api/*` quản trị / Test Model của trang Admin 9Router.
