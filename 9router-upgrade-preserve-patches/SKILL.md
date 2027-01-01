---
name: 9router-upgrade-preserve-patches
description: Kiểm kê, giữ lại và áp lại các tùy biến riêng của 9router (gói npm /usr/lib/node_modules/9router) và Reliable Chat Proxy (/root/Automation/9router/reliable_chat_proxy, service openclaw-9router-reliable-proxy, cổng 20129) trên VPS1 khi nâng cấp 9router, cài lại gói, khôi phục code proxy hoặc sửa proxy. Gồm bản đồ tùy biến (cái gì bị ghi đè, cái gì còn), chuyển đổi POST /v1/images/edits sang /v1/images/generations (image-edits-translate.mjs), checklist trước/sau nâng cấp, lệnh kiểm tra và đường dẫn rollback. Dùng khi chuẩn bị nâng cấp 9router, sau nâng cấp thấy mất tính năng tùy biến, hoặc khi OpenClaw báo lỗi chỉnh ảnh HTTP 400 "Invalid Server Action request.".
---

# Giữ các tùy biến 9router & Reliable Chat Proxy khi nâng cấp

Skill này ghi lại **các thay đổi tùy biến đang chạy thật trên VPS1** cho 9router và Reliable Chat Proxy, để lần nâng cấp phiên bản sau không làm mất. Đối chiếu lần đầu ngày **2026-12-28** (9router `0.6.3`); cập nhật nâng cấp **2027-01-02** (9router `0.6.13`).

Luồng request: client (OpenClaw member, Codex, đối tác) -> nginx `codex.anhlaptrinh.vn` / `api-codex.anhlaptrinh.vn` / `9router.anhlaptrinh.vn` (`/v1`, `/v1/`) -> Reliable Chat Proxy `127.0.0.1:20129` -> 9router `127.0.0.1:20128`.

## Nguyên tắc
- **Chỉ đọc** ở bước kiểm kê. Nâng cấp gói, restart service hay sửa code production **phải được chủ sở hữu đồng ý rõ ràng**.
- Không in/ghi API key, token, mật khẩu, nội dung request của khách.
- Tìm tùy biến theo **nội dung** (tên file module, marker, tên `logEvent`, tên biến `Environment=`), không dựa vào số dòng — số dòng đổi sau mỗi lần sửa.
- Không xóa backup trong `/root/_Backups/`.
- Sau mỗi thay đổi quan trọng: cập nhật skill này (thêm dòng vào bảng bên dưới) và `/root/_Second_AI_Brain/projects/openclaw_9router_reliable_chat_proxy.md`, `/root/_Second_AI_Brain/06_Nhat_Ky_Thay_Doi.md`. Chỉ `git commit`/`git push` kho skill khi chủ yêu cầu.

## Đường dẫn
- Gói 9router: `/usr/lib/node_modules/9router` (phiên bản: `grep '"version"' /usr/lib/node_modules/9router/package.json`), DB `/root/.9router/db/data.sqlite`.
- Proxy: `/root/Automation/9router/reliable_chat_proxy/` — `server.mjs` + các module `combo-routes.mjs`, `context-guard.mjs`, `dsml-bridge.mjs`, `ds-tool-pairs.mjs`, `quota-keys.mjs`, `response-guard.mjs`, `image-edits-translate.mjs`.
- Service: user unit `openclaw-9router-reliable-proxy.service` (nguồn trong thư mục proxy, bản active tại `/root/.config/systemd/user/openclaw-9router-reliable-proxy.service`), `PORT=20129`, `UPSTREAM_BASE_URL=http://127.0.0.1:20128`.
- Nginx: `/etc/nginx/sites-available/codex.anhlaptrinh.vn` (`location = /v1`, `location /v1/` -> `127.0.0.1:20129`; `/v1/videos/` -> `127.0.0.1:8870`), tương tự `api-codex.anhlaptrinh.vn`, `9router.anhlaptrinh.vn`.

## Bản đồ tùy biến

| # | Tùy biến | Nằm ở đâu | Nâng cấp có làm mất? | Kiểm tra còn hay không |
|---|---|---|---|---|
| 1 | Hook tính phí Codex `gpt-image-2` (`/*gpt-image-cost-0.053*/`, `a.cost = 0.053`) | `/usr/lib/node_modules/9router/app/.next-cli-build/server/chunks/3192.js` (0.6.13; trước là `9100.js` ở 0.6.3) + auto-apply qua `ExecStartPre` `/root/.9router-patches/gpt-image-cost/exec-start-pre.sh` | **MẤT** khi `npm i -g 9router`, tự áp lại khi restart nếu anchor còn khớp | `/root/.9router-patches/gpt-image-cost/apply.sh status` (phải báo `already-patched`) |
| 1b | Remap `reasoning_effort` -> `reasoning.effort` cho `oair` (`/*oair-reasoning-effort*/`) | `/usr/lib/node_modules/9router/app/.next-cli-build/server/chunks/5330.js` và `6492.js` (0.6.13) + auto-apply qua `ExecStartPre` `/root/.9router-patches/oair-reasoning-effort/exec-start-pre.sh` | **MẤT** khi `npm i -g 9router`, tự áp lại khi restart nếu anchor còn khớp | `/root/.9router-patches/oair-reasoning-effort/apply.sh status` (phải báo `already-patched`) |
| 2 | Chỉnh giá GPT-6.2 / long-context 272k | Đã có sẵn native trong 9router `0.6.13` (`539.js`, `6763.js`, `8920.js`) | Không cần vá thủ công từ `0.6.13`; kiểm tra lại nếu nâng bản lớn | mục "GPT-6.2 pricing on this VPS" trong skill `9router` |
| 3 | Reliable Chat Proxy và toàn bộ module của nó | `/root/Automation/9router/reliable_chat_proxy/` (ngoài gói npm) | **Thường còn** khi nâng 9router; **MẤT** nếu chép đè/khôi phục thư mục proxy từ bản cũ hoặc backup cũ | danh sách module ở mục "Đường dẫn"; `grep -c image-edits-translate server.mjs` |
| 4 | Chuyển `POST /v1/images/edits` -> `POST /v1/images/generations` (2026-12-28) | `image-edits-translate.mjs` + khối gọi trong `server.mjs` | Như #3 | xem mục riêng bên dưới |
| 5 | Hàng đợi ảnh FIFO, pacing, retry/fallback ảnh (`IMAGE_*`) | `server.mjs` + unit | Như #3 | `systemctl --user cat openclaw-9router-reliable-proxy \| grep IMAGE_` |
| 6 | Context guard phía server (`CONTEXT_GUARD_MODE=proactive`) | `context-guard.mjs`, `server.mjs`, unit | Như #3 | skill `9router-server-context-guard` |
| 7 | DSML bridge / sửa cặp tool DeepSeek | `dsml-bridge.mjs`, `ds-tool-pairs.mjs` | Như #3 | `node --test ds-tool-pairs.test.mjs` |
| 8 | Fallback Grok, 3 chốt quá tải Grok, xoay anh em `cx/*` | `server.mjs`, `dsml-bridge.mjs`, unit | Như #3 | skill `9router-grok-fallback-fixes` |
| 9 | `MODELS_LIST_MODE=combos_only`, `MODEL_REDIRECTS`, `UNKNOWN_MODEL_FALLBACK_COMBO`, `COMBO_ONLY_MODE=match_or_fallback`, chặn key hết quota (`quota-keys.mjs`) | `server.mjs`, `combo-routes.mjs`, `quota-keys.mjs`, unit | Như #3; **mất cấu hình** nếu unit active bị thay bằng bản cũ | `systemctl --user cat openclaw-9router-reliable-proxy \| grep -E "MODELS_LIST_MODE\|MODEL_REDIRECTS\|UNKNOWN_MODEL_FALLBACK_COMBO\|COMBO_ONLY_MODE"`; chi tiết trong `openclaw-9router-overload-recovery` |
| 10 | Nginx route `/v1` qua `20129` | file site nginx | Còn, trừ khi sửa lại nginx | `grep -n "proxy_pass" /etc/nginx/sites-available/codex.anhlaptrinh.vn` |
| 11 | Combo, key, provider trong DB 9router | `/root/.9router/db/data.sqlite` | Còn (dữ liệu), nhưng bản mới có thể migrate DB | sao lưu DB bằng SQLite backup API trước khi nâng cấp |

## Chuyển đổi `POST /v1/images/edits` -> `POST /v1/images/generations` (2026-12-28)

**Vì sao có:** OpenClaw (công cụ `image_generate` khi **chỉnh ảnh có ảnh gốc**) gửi `POST /v1/images/edits` dạng `multipart/form-data` (part `image[]`). 9router `0.6.3` chỉ có `/v1/images/generations`, không có route `/v1/images/edits`, nên request rơi vào Next.js và bị trả **HTTP 400 `Invalid Server Action request.`** (gặp trên member `05_hothanhsang`, Zalo). `/v1/images/generations` của 9router đã tự chạy chế độ edit khi JSON có `image` / `images`.

**Cách hoạt động:** trong `server.mjs`, trước hàng đợi ảnh, nếu `req.method === "POST"` và `isImageEditsPath(req.url)` (`/v1/images/edits`, `/api/v1/images/edits`, có/không dấu `/` cuối, giữ query string):
- `multipart/form-data`: đọc các file part `image`, `image[]`, `image[N]`, `images`, `images[]` và chuyển thành data URL `data:<mime>;base64,...` (mime lấy từ part, nếu không có thì đoán theo magic bytes PNG/JPEG/WEBP/GIF, mặc định PNG). Part `mask` / `mask_image` / `maskImage` thành `mask`. Các field chữ khác giữ nguyên; `n`, `output_compression`, `partial_images` đổi sang số.
- `application/json`: chuẩn hóa `image` / `images` (chuỗi base64 trần thành data URL PNG; giữ nguyên data URL và `http(s)` URL).
- 1 ảnh -> `image`; nhiều ảnh -> `images`. Body rỗng được coi là JSON `{}`. Content-Type khác -> `415`; multipart/JSON hỏng -> `400` (log `image_edits_translate_failed`).
- Sau đó đổi URL sang `/v1/images/generations`, đặt `Content-Type: application/json`, log `image_edits_translated` (`source`, `imageCount`), rồi đi tiếp qua hàng đợi/retry ảnh như request tạo ảnh bình thường (`IMAGE_PATH_RE` vẫn khớp cả `edits` lẫn `generations`).
- Mọi route khác không đổi. Áp dụng chung cho tất cả VPS thành viên đi qua `codex.anhlaptrinh.vn/v1`.

**Triển khai:** restart `openclaw-9router-reliable-proxy` lúc 13:42:56 ngày 2026-12-28 (UTC+7). Đã kiểm chứng thật: chỉnh ảnh từ `05_hothanhsang` qua `/v1/images/edits` trả HTTP 200.

**Backup trước thay đổi:** `/root/_Backups/reliable_chat_proxy-images-edits-20261228T064240Z/` (gồm `server.mjs` và `openclaw-9router-reliable-proxy.service` trước khi sửa; `image-edits-translate.mjs` là file mới nên không có bản cũ).

## Kiểm kê chỉ-đọc (trước và sau nâng cấp)

```bash
grep '"version"' /usr/lib/node_modules/9router/package.json
/root/.9router-patches/gpt-image-cost/apply.sh status
/root/.9router-patches/oair-reasoning-effort/apply.sh status
P=/root/Automation/9router/reliable_chat_proxy
ls $P/*.mjs | grep -v test
grep -n "image-edits-translate" $P/server.mjs
grep -c "isImageEditsPath(req.url)" $P/server.mjs
systemctl --user cat openclaw-9router-reliable-proxy | grep -E "^Environment=" | sed -E "s/^Environment=([A-Z_0-9]+)=.*/\1/" | tr "\n" " "
grep -n "proxy_pass" /etc/nginx/sites-available/codex.anhlaptrinh.vn
```

Lưu kết quả kiểm kê trước nâng cấp vào thư mục backup để so sánh sau nâng cấp.

## Checklist nâng cấp
1. Kiểm kê chỉ-đọc như trên, ghi lại phiên bản 9router hiện tại.
2. Sao lưu: `mkdir -m 700 /root/_Backups/9router_upgrade_<UTC_TS>`, chép cả thư mục proxy (`cp -a /root/Automation/9router/reliable_chat_proxy "$BACKUP/"`), unit active, `/usr/lib/node_modules/9router`, và DB SQLite bằng backup API.
3. Nâng cấp (chỉ khi chủ đồng ý).
4. Kiểm kê lại; nếu mất #1 thì áp lại hook tính phí theo skill `9router`. Nếu 9router bản mới **đã có sẵn** `/v1/images/edits` thì lớp chuyển đổi vẫn dùng được (nó chuyển sang `generations`), chỉ gỡ khi chủ yêu cầu.
5. Nếu code proxy bị thay: chép lại các module tùy biến từ backup và áp lại từng khối theo nội dung, rồi chạy kiểm tra bên dưới.
6. Chỉ restart `openclaw-9router-reliable-proxy.service` khi chủ đồng ý; không cần restart container member.

## Kiểm tra

```bash
cd /root/Automation/9router/reliable_chat_proxy
node --check server.mjs && node --check image-edits-translate.mjs
npm test                                   # node --test server.test.mjs quota-keys.test.mjs
node --test ds-tool-pairs.test.mjs missing-model.test.mjs
systemctl --user status openclaw-9router-reliable-proxy --no-pager
curl -fsS http://127.0.0.1:20129/health
journalctl --user -u openclaw-9router-reliable-proxy --since "30 minutes ago" -o cat --no-pager | grep -E "image_edits_translated|image_edits_translate_failed"
```

Kiểm tra chuyển đổi multipart mà không gọi upstream thật (không tốn credit):

```bash
cd /root/Automation/9router/reliable_chat_proxy
node --input-type=module -e '
import { translateImageEditsRequest, rewriteEditsUrlToGenerations } from "./image-edits-translate.mjs";
const fd = new FormData();
fd.set("model", "cx/gpt-image-2"); fd.set("prompt", "test"); fd.set("n", "1");
fd.append("image[]", new Blob([Buffer.from("89504e470d0a1a0a", "hex")], { type: "image/png" }), "a.png");
const req = new Request("http://x/", { method: "POST", body: fd });
const r = await translateImageEditsRequest(Buffer.from(await req.arrayBuffer()), req.headers.get("content-type"));
const j = JSON.parse(r.body.toString());
console.log(r.ok, r.source, r.imageCount, j.image?.slice(0, 22), typeof j.n, rewriteEditsUrlToGenerations("/v1/images/edits"));
'
# kỳ vọng: true multipart 1 data:image/png;base64, number /v1/images/generations
```

5 test chuyển đổi lúc triển khai nằm ở `/tmp/rcp-edits-test/image-edits-translate.test.mjs` (thư mục tạm, có thể bị xóa; chưa đưa vào `npm test` của proxy). Nếu còn: `cd /tmp/rcp-edits-test && node --test image-edits-translate.test.mjs`.

Kiểm tra đầu-cuối qua proxy (chỉ khi chủ đồng ý, vì có tốn credit ảnh): gửi `POST https://codex.anhlaptrinh.vn/v1/images/edits` dạng multipart có `image[]`, `prompt`, `model=cx/gpt-image-2` bằng key của member qua biến môi trường; không được còn lỗi `Invalid Server Action request.`.

## Rollback lớp chuyển đổi `/v1/images/edits`

Chỉ làm khi chủ đồng ý (cần restart proxy):

```bash
B=/root/_Backups/reliable_chat_proxy-images-edits-20261228T064240Z
P=/root/Automation/9router/reliable_chat_proxy
cp -a $P/server.mjs $P/server.mjs.before-rollback-$(date -u +%Y%m%dT%H%M%SZ)
cp -a $B/server.mjs $P/server.mjs
cd $P && node --check server.mjs
systemctl --user restart openclaw-9router-reliable-proxy.service
sleep 1 && curl -fsS http://127.0.0.1:20129/health
```

Sau rollback, `image-edits-translate.mjs` không còn được import (có thể để lại). Nếu sau lần triển khai này proxy đã có thay đổi khác, dùng reverse patch riêng thay vì chép đè cả `server.mjs` cũ.

## Ghi chú nâng cấp 0.6.3 -> 0.6.13 (2027-01-02)
- `gpt-image-cost` (`/root/.9router-patches/gpt-image-cost/apply.py`): từ `0.6.13`, `saveUsage` chuyển từ `9100.js` sang `3192.js` và hàm tính phí được inline thành async IIFE (`return console.error("Error calculating cost:",a),0}}(a.provider,a.model,a.tokens);let e=a.tokens||{},g=e.prompt_tokens||e.input_tokens||0`). `apply.py` đã được cập nhật hỗ trợ cả anchor `0.6.13+` lẫn `0.6.3`.
- `oair-reasoning-effort` (`/root/.9router-patches/oair-reasoning-effort/apply.py`): từ `0.6.13`, `transformRequest` có thêm xử lý `forceNonEmptyContentModels`, bọc kết quả qua `(0,o._3)(...)` và nằm ở 2 chunk (`5330.js`, `6492.js`). `apply.py` đã được cập nhật để vá đủ cả 2 chunk.
- Giá GPT-6.2 Astra/Sol kèm `long_context` (threshold `272e3`) đã có sẵn native trong `0.6.13`, không cần vá bundle thủ công.
- `/v1/images/edits`: bản `0.6.13` vẫn chỉ có `/v1/images/generations`, nên lớp chuyển đổi `image-edits-translate.mjs` trong Reliable Chat Proxy vẫn cần giữ nguyên.
- Backup nâng cấp: `/root/_Backups/9router_upgrade_0.6.13_20270101T203024Z/`.
