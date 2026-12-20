---
name: 9router-grok-fallback-fixes
description: >-
  Cài đặt, kiểm tra và sửa lỗi khi dùng Grok (grok-cli gcli/* qua gói SuperGrok,
  hoặc xai/* qua API trả phí) làm model dự phòng trong combo 9router đứng sau
  reliable proxy. Gồm các lỗi đã gặp trên VPS1 từ 8/12 đến 13/12/2026
  (reasoning_effort, additional_tools 422, 4xx không chuyển tiếp, kết nối bị tắt,
  402 hết số dư Grok Build, 403 spending limit, 429 free-usage-exhausted), cách
  đưa Grok lên trước DeepSeek, đổi thứ tự ưu tiên tài khoản Grok, kiểm tra bằng
  request nhỏ và log, và cách rollback. Áp dụng cho mọi VPS chạy 9router kèm
  reliable proxy.
---

# Grok làm model dự phòng sau 9router: cài đặt, lỗi đã biết và cách sửa

Skill này ghi lại cách để Grok chạy ổn làm model dự phòng khi Codex quá tải, dựa trên **code đang chạy thật trên VPS1** (đối chiếu ngày 13/12/2026, 9router 0.6.1). Số dòng ghi trong skill là của bản VPS1 lúc đó; trên VPS khác hoặc sau khi nâng cấp hãy **tìm theo tên hàm hoặc nội dung code**, không tin số dòng.

## 0. Quy tắc an toàn

- Không in key, token, mật khẩu, cookie. Đọc DB 9router chỉ bằng python3 `mode=ro`.
- Mọi thay đổi combo, tài khoản, code proxy hoặc restart chỉ làm khi chủ hệ thống đồng ý rõ ràng.
- Luôn sao lưu combo, danh sách kết nối Grok và DB trước khi đổi (mục 3).
- Đổi combo và tài khoản qua API của 9router (helper `nr.js`), không ghi thẳng vào SQLite.

## 1. Kiến trúc

```
client -> nginx -> reliable proxy (cổng 20129) -> 9router (cổng 20128) -> Codex / Grok / DeepSeek
```

- Proxy đọc thứ tự combo từ DB 9router (chỉ đọc) và thử lần lượt từng model trong combo. Trên VPS1 code ở `/root/Automation/9router/reliable_chat_proxy/`, service user `openclaw-9router-reliable-proxy`.
- Proxy tự nạp lại combo mỗi `COMBO_REFRESH_MS` (VPS1: 30000, tức 30 giây). Đổi combo **không cần restart**.
- DB 9router: thường là `/root/.9router/db/data.sqlite` (trên VPS1 đúng đường này).
- Hai loại kết nối Grok trong 9router:
  - `xai` (prefix model `xai/`): xai API trả phí theo credit.
  - `grok-cli` (prefix model `gcli/`, gọi `cli-chat-proxy.grok.com`): dùng gói SuperGrok, trừ vào quota Grok Build / SuperGrok.
- Trên VPS1 từ khoảng 01:06 ngày 10/12 (giờ VN) các combo chuyển sang dùng `gcli/grok-4.7`, không còn `xai/` trong combo nào. Kết nối `xai` vẫn còn nhưng đang lỗi 403 spending limit.

## 2. Kiểm tra hiện trạng (chỉ đọc)

```bash
# proxy và 9router
systemctl --user status openclaw-9router-reliable-proxy --no-pager
systemctl --user cat openclaw-9router-reliable-proxy | grep -E "Environment=(PORT|UPSTREAM_BASE_URL|COMBO_DB_PATH|COMBO_REFRESH_MS|STRIP_REASONING)"
grep '"version"' /usr/lib/node_modules/9router/package.json

# code proxy đã có các bản sửa cho Grok chưa (xem mục 4)
P=/root/Automation/9router/reliable_chat_proxy
grep -n "function stripXaiReasoning\|prefix === \"xai\") stripXai\|prepareGrokCliResponsesPayload(currentHopPayload)\|const canFallback4xx\|gcli_unknown_item_type" $P/server.mjs
grep -n "export function prepareGrokCliResponsesPayload\|GCLI_ALLOWED_INPUT_TYPES =" $P/dsml-bridge.mjs
```

Tài khoản Grok và combo (chỉ đọc):

```bash
python3 - <<'PY'
import sqlite3, json
db = sqlite3.connect("file:/root/.9router/db/data.sqlite?mode=ro", uri=True)
for cid, prov, email, active, prio, data in db.execute(
        "select id, provider, email, isActive, priority, data from providerConnections where provider in ('grok-cli','xai') order by provider, priority"):
    j = json.loads(data)
    print(prov, email, "active=", active, "priority=", prio, "test=", j.get("testStatus"),
          "err=", j.get("errorCode"), (j.get("lastError") or "")[:90], cid)
for name, models in db.execute("select name, models from combos order by name"):
    print(name, models)
PY
```

## 3. Sao lưu trước khi đổi

```bash
D=/root/grokcli-switch; STAMP=$(date +%Y%m%d-%H%M)
mkdir -p $D
python3 - "$D" "$STAMP" <<'PY'
import sqlite3, json, sys
d, s = sys.argv[1], sys.argv[2]
src = sqlite3.connect("file:/root/.9router/db/data.sqlite?mode=ro", uri=True)
dst = sqlite3.connect(f"{d}/data.sqlite.bak-{s}-grok"); src.backup(dst); dst.close()
combos = [dict(id=i, name=n, models=json.loads(m)) for i, n, m in src.execute("select id, name, models from combos")]
json.dump(combos, open(f"{d}/combos.bak-{s}-grok.json", "w"), indent=1, ensure_ascii=False)
conns = [dict(id=i, provider=p, email=e, isActive=a, priority=pr) for i, p, e, a, pr in src.execute(
    "select id, provider, email, isActive, priority from providerConnections where provider in ('grok-cli','xai')")]
json.dump(conns, open(f"{d}/grok-connections.bak-{s}.json", "w"), indent=1)
print("backup ok", s, "combos", len(combos), "grok conns", len(conns))
PY
```

File backup chỉ chứa metadata (không có token) nhưng vẫn để quyền root.

## 4. Các lỗi Grok đã gặp và bản sửa trong code

### 4.1 Ngày 8/12: `reasoning_effort` làm xai báo 400

- Triệu chứng: hop `xai/grok-4.7` trả 400 "This model does not support `reasoning_effort` value `none`".
- Bản sửa trong proxy (chỉ áp cho prefix `xai`):
  - `stripXaiReasoning()` ở `server.mjs:1646-1677`: bỏ `reasoning_effort` với mọi giá trị, và bỏ `reasoning.effort` trên `/v1/responses`; ghi log `reasoning_stripped` với `provider: "xai"`.
  - `stripXaiToolChoiceWithoutTools()` ở `server.mjs:1690-1709`: bỏ `tool_choice` (và `parallel_tool_calls`) khi request không có tools; log `tool_choice_stripped`.
  - Gọi trong `buildAttemptPayload()` ở `server.mjs:1716-1717`: `if (prefix === "xai") ...`.
- **Lưu ý quan trọng:** hai hàm này **không áp cho `gcli/`**. Với `gcli/`, chính 9router xử lý: executor grok-cli chuyển `reasoning_effort` sang `reasoning.effort` rồi `delete b.reasoning_effort`, và bỏ `tool_choice` khi không có tools. Trên VPS1 log không có lỗi `reasoning_effort` nào ở hop `gcli/`. Nếu VPS khác dùng `xai/` thì phải có bản sửa của proxy.
- Thêm: `STRIP_REASONING=tools_chat` bỏ `reasoning_effort/reasoning/thinking` cho mọi model trên `/v1/chat/completions` khi có tools (`applyStripReasoning`, `server.mjs:1772`), nhưng không áp cho `/v1/responses`.

### 4.2 Ngày 8/12: kết nối xai bị tắt, mọi hop Grok báo 404

- Triệu chứng trong log proxy: `model_not_found`, nội dung `No active credentials for provider: xai` (trên VPS1 gặp 116 lần ngày 8/12). Khi đó chỉ còn DeepSeek dự phòng.
- Cách kiểm tra: xem `isActive` của kết nối (mục 2). 9router chỉ chọn kết nối có `isActive = 1`.
- Cách sửa: bật lại qua API `updateConnection(id, { isActive: true })` (mục 4.5), rồi `testProvider(id)`.

### 4.3 Ngày 9/12: grok-cli báo 422 vì `additional_tools`

- Triệu chứng: `[422] ... input[0]: unknown item type "additional_tools"`. Client Codex (Responses-Lite) gửi danh sách tools dưới dạng một item `input` kiểu `additional_tools`, grok-cli không đọc được.
- Bản sửa: `prepareGrokCliResponsesPayload()` trong `dsml-bridge.mjs:272-345`, được gọi cho hop `gcli` trên `/v1/responses` tại `server.mjs:1047-1061` (log `gcli_payload_adapted`). Hàm này:
  1. Đưa tools trong `additional_tools` lên `tools` cấp cao nhất (`promoteAdditionalTools`, `dsml-bridge.mjs:234`), bỏ item `additional_tools`.
  2. Đổi tool kiểu `custom` (ví dụ `exec`) thành function tool có 1 tham số chuỗi `input`.
  3. Đổi lịch sử `custom_tool_call` / `custom_tool_call_output` thành `function_call` / `function_call_output`.
  4. Bỏ các kiểu item grok-cli không đọc được, chỉ giữ `message`, `function_call`, `function_call_output` (`GCLI_ALLOWED_INPUT_TYPES`, `dsml-bridge.mjs:257`). Trên VPS1 log cho thấy hay bỏ `reasoning` (reasoning mã hóa của Codex) và `agent_message`.
  5. Bỏ trường `internal_chat_message_metadata_passthrough` trong item message.
  6. Nếu sau khi lọc không còn tools thì bỏ luôn `tool_choice` và `parallel_tool_calls`.
- Chiều trả về: `restoreGrokCliCustomToolCalls()` (`dsml-bridge.mjs:384`, gọi tại `server.mjs:1322-1342`, log `gcli_custom_tool_call_restored`) đổi `function_call` của tool custom về lại `custom_tool_call` để Codex chạy được `exec`.
- Lưới an toàn: nếu vẫn gặp 422 `unknown item type` ở `gcli`, `xaiIncompatible400Kind()` (`server.mjs:794-800`) đánh dấu `gcli_unknown_item_type` để chuyển hop kế tiếp (log `xai_400_fallback`). Trên VPS1 lỗi này chỉ còn thấy ngày 9/12 trước khi sửa.
- Lưu ý: phần thích ứng này chỉ chạy trên `/v1/responses`. Request `/v1/chat/completions` được 9router tự chuyển sang dạng Responses cho grok-cli.

### 4.4 Ngày 9/12: lỗi 4xx (402, 403...) bị trả thẳng cho khách

- Trước đây proxy chỉ chuyển hop khi gặp một số mã nhất định, nên 402/403 của Grok bị trả về client.
- Bản sửa: `server.mjs:1429-1439`. Mọi mã `400 <= status < 500` đều chuyển sang hop kế tiếp; với 4xx khác 429 thì bỏ qua hop trùng cùng model. Nếu là hop cuối thì mới trả lỗi đó cho client.
- Test liên quan: `server.test.mjs` các test "all upstream 4xx fall back...", "4xx on a later combo hop...", "non-combo 4xx skips...". Trên VPS1 `node --test server.test.mjs` đạt 68/68 ngày 13/12.

### 4.5 Ngày 9/12 và 10/12: chuyển từ xai API sang SuperGrok (grok-cli), và tài khoản bị tắt vì 402

- Ngày 9/12 kết nối `xai` báo 403 `personal-team-blocked:spending-limit`. Đã chuyển combo sang `gcli/grok-4.7` (grok-cli, gói SuperGrok). Trên VPS1 có 2 tài khoản grok-cli: `infopyan@` và `nguyenvannhuan90123@`.
- Ngày 10/12 tài khoản grok-cli `infopyan@` báo 402 `Grok Build usage balance exhausted`, sau đó thấy `isActive = 0` trong các bản backup DB. Lịch sử ghi là "bị tắt"; em chưa tìm thấy trong code 9router 0.6.1 chỗ nào tự đặt `isActive = false`, nên có thể đã bị tắt bằng tay. Khi kiểm tra vẫn phải xem `isActive`.
- Ngày 11/12 còn gặp nhiều 503 ở hop gcli với nội dung gốc `[429] subscription:free-usage-exhausted` (hết lượt miễn phí trong gói, reset theo cửa sổ 24 giờ).
- Bật lại và kiểm tra (chỉ khi chủ đồng ý), dùng helper trong `references/`:

```bash
cd /root/grokcli-switch     # nơi đặt nr.js và các helper (trên VPS1)
node grok-connections.js                      # liệt kê kết nối Grok
node grok-enable.js <connectionId>            # bật isActive=true rồi test mọi kết nối Grok
node grok-priority.js                          # xem priority
node grok-priority.js apply <idƯuTiên1> <idƯuTiên2>
```

- Thứ tự tài khoản: 9router sắp kết nối theo `priority` tăng dần (số nhỏ dùng trước). Nếu provider không đặt chiến lược riêng thì mặc định là `fill-first`, tức luôn dùng tài khoản đầu danh sách còn dùng được, hết lượt mới sang tài khoản sau. `grok-cli` trên VPS1 không có chiến lược riêng nên chạy fill-first. Trên VPS1 từ 14:47 ngày 13/12: `infopyan@` priority 1, `nguyenvannhuan90123@` priority 2.
- Lưu ý: nút test của grok-cli coi 402 là "vẫn kết nối được nhưng hết credit" (`acceptStatuses: [402]`), nên test đạt chưa chứng minh còn quota. Phải gửi request thật (mục 6).

### 4.6 Đưa Grok lên trước DeepSeek trong combo

- `references/grokfirst.js` (bản tổng quát của `/root/grokcli-switch/grokfirst.js` trên VPS1): với mỗi combo có `ds/deepseek-v4-flash` và ít nhất một model Grok, chuyển các model Grok xuống ngay trước DeepSeek. Không thêm, không bớt model, giữ Codex đứng đầu. Combo có DeepSeek nhưng không có Grok thì giữ nguyên và liệt kê ra.

```bash
cd /root/grokcli-switch
node grokfirst.js plan       # chỉ xem, không đổi
node grokfirst.js apply      # đổi (sau khi đã sao lưu và được đồng ý)
node grokfirst.js restore    # trả về đúng thứ tự trong file backup
```

- Trên VPS1 lúc 14:41 ngày 13/12 đã áp dụng cho 23 combo. Sau đó một thay đổi khác đưa `cx/gpt-6.3-astra` lên đầu nhiều combo, nên `restore` của grokfirst sẽ ghi đè cả thay đổi đó. Trước khi restore phải xem `plan` và so với backup.
- Sau khi đổi, chờ tối đa `COMBO_REFRESH_MS` (30 giây) để proxy nạp lại; log có `combo_routes_loaded`.

### 4.7 Ngày 16/12: Fallback tự động cho mọi lời gọi thẳng `provider/model` (không qua combo)

- Khi client truyền trực tiếp `provider/model` (ví dụ `cx/gpt-6.1-terra`, `cx/gpt-5.6-sol`, `gaip/gemini-4-neon`, `ds/deepseek-chat`...) hoặc tên model không nằm trong bảng `combos`, proxy áp dụng cấu hình mặc định trong `server.mjs` và `openclaw-9router-reliable-proxy.service`:
  - `OVERLOAD_SAME_MODEL_RETRIES=0`
  - `OVERLOAD_FALLBACK_MODELS=gcli/grok-4.7,ds/deepseek-v4-flash`
  - `MAX_ATTEMPTS=4`
- Thứ tự chạy trên cả `/v1/chat/completions` và `/v1/responses`: thử đúng `provider/model` khách gọi trước; nếu lỗi (`4xx`/`5xx`/overload/header timeout 30s/lỗi mạng) thì nhảy ngay sang `gcli/grok-4.7`, và nếu `gcli/grok-4.7` cũng lỗi thì chốt cuối ở `ds/deepseek-v4-flash` (tự khử trùng lặp nếu khách vốn gọi thẳng `gcli/grok-4.7` hoặc `ds/deepseek-v4-flash`).

## 5. Những điểm chưa có hoặc chưa xác nhận trong code

- Proxy **không** bỏ `reasoning_effort` cho `gcli/` (chỉ cho `xai/`). Hiện dựa vào 9router tự chuyển đổi; nếu đổi phiên bản 9router thì kiểm tra lại.
- Không thấy code 9router tự tắt (`isActive=false`) tài khoản grok-cli khi gặp 402.
- Lỗi 401 `API key required for remote API access` hay thấy ở hop gcli là do **client gửi request không có key 9router** (gọi từ xa), không phải lỗi tài khoản Grok.

## 6. Kiểm tra sau khi sửa

1. Gửi một request nhỏ qua proxy bằng key tạm, rồi xóa key (`references/tiny-test.js`, giống `astra-test.js` trên VPS1):

```bash
cd /root/grokcli-switch
node tiny-test.js gcli/grok-4.7 20129        # gọi thẳng Grok
node tiny-test.js grok-4.7 20129             # qua combo chỉ có Grok
```

2. Xem log proxy (journal ghi giờ UTC, đổi sang giờ VN bằng cách cộng 7):

```bash
journalctl --user -u openclaw-9router-reliable-proxy --since "-15 min" --no-pager -o short-iso \
  | grep -E '"event":"(upstream_hop|upstream_retry|gcli_payload_adapted|xai_400_fallback|reasoning_stripped|tool_choice_stripped)"' \
  | grep -E 'gcli/|xai/|grok' | cut -c1-400
```

- `upstream_hop` cho biết model nào trả lời, mã và `outcome`.
- `upstream_retry` cho biết hop nào lỗi và chuyển sang model nào (`nextModel`), kèm `reason`.

3. Xem tài khoản Grok nào đã trả lời (bảng `usageHistory` chỉ ghi lần thành công):

```bash
python3 - <<'PY'
import sqlite3
db = sqlite3.connect("file:/root/.9router/db/data.sqlite?mode=ro", uri=True)
for r in db.execute("""select timestamp, provider, model, connectionId, status from usageHistory
                       where provider in ('grok-cli','xai') order by timestamp desc limit 20"""):
    print(r)
PY
```

## 7. Bảng xử lý lỗi

| Dấu hiệu ở hop Grok | Nguyên nhân | Cách xử lý |
|---|---|---|
| 400 `does not support reasoning_effort value none` (xai) | Request mang `reasoning_effort` | Kiểm tra `stripXaiReasoning` và dòng `prefix === "xai"` trong `buildAttemptPayload` |
| 400 `tool_choice was set ... no tools` (xai) | Có `tool_choice` nhưng không có tools | Kiểm tra `stripXaiToolChoiceWithoutTools` |
| 400 `Duplicate function definition provided` (xai) | Tools bị trùng tên | Proxy nhận diện `duplicate_function_definition` và chuyển hop kế tiếp |
| 404 `No active credentials for provider: xai` / `grok-cli` | Kết nối bị tắt hoặc chưa có | Xem `isActive`, bật lại bằng `updateConnection(id,{isActive:true})`, rồi test |
| 422 `unknown item type "additional_tools"` (gcli) | Client Codex gửi `additional_tools` | Kiểm tra `prepareGrokCliResponsesPayload` có được gọi cho hop gcli trên `/v1/responses` không |
| 402 `Grok Build usage balance exhausted` | Hết số dư Grok Build của tài khoản đó | Kiểm tra tài khoản còn lại; nạp hoặc chờ reset; bật lại kết nối nếu đang tắt |
| 403 `personal-team-blocked:spending-limit` (xai) | Hết credit xai API | Dùng `gcli/` (SuperGrok) thay cho `xai/` trong combo |
| 503 ở proxy, gốc là `[429] subscription:free-usage-exhausted` | Hết lượt trong gói, reset theo 24 giờ | Để combo chuyển sang DeepSeek; kiểm tra tài khoản Grok thứ hai |
| 401 `API key required for remote API access` | Client không gửi key 9router | Không phải lỗi Grok; kiểm tra client |
| Grok không bao giờ được gọi | Combo không có Grok, hoặc Grok đứng sau model luôn thành công | Xem thứ tự combo (mục 2) |

## 8. Rollback

- Thứ tự combo: `node grokfirst.js restore` (dùng file backup đã ghi trong script), hoặc ghi lại từng combo từ file `combos.bak-*.json` qua `updateCombo`. Chờ 30 giây cho proxy nạp lại.
- Tài khoản: đặt lại `isActive` và `priority` theo `grok-connections.bak-*.json` bằng `updateConnection`.
- Code proxy (chỉ khi đã sửa code): chép lại file `*.bak-*` tương ứng, `node --check server.mjs`, chạy `node --test server.test.mjs`, rồi restart proxy **chỉ khi chủ đồng ý**.
- Chỉ khôi phục cả file DB khi thật sự cần, vì DB còn chứa dữ liệu mới của khách; ưu tiên rollback qua API.

## 9. File tham khảo trong thư mục skill

- `references/nr.js`: nạp client API của 9router CLI.
- `references/grokfirst.js`: plan/apply/restore thứ tự Grok trước DeepSeek.
- `references/grok-connections.js`: liệt kê kết nối Grok (không in secret).
- `references/grok-enable.js`: bật một kết nối và test.
- `references/grok-priority.js`: xem/đặt priority.
- `references/tiny-test.js`: gửi request nhỏ qua key tạm rồi xóa key.
- `references/code-grok.md`: trích đoạn code proxy liên quan tới Grok trên VPS1.
