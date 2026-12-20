# Trích đoạn code proxy liên quan tới Grok (VPS1, 13/12/2026)

Nguồn: `/root/Automation/9router/reliable_chat_proxy/`. sha256 `server.mjs` = `e13126af...9985`, `dsml-bridge.mjs` = `b8d2d169...ea65`.
Chỉ để đối chiếu. Không chép đè lên code của VPS khác; hãy so từng hàm.

## server.mjs:794-807  nhận diện lỗi Grok để chuyển hop

```js
function xaiIncompatible400Kind(response, body, model) {
  // gcli/* (grok-cli, cli-chat-proxy.grok.com) 422s: request items it cannot parse
  // (e.g. input item type "additional_tools" from Codex clients). Fall through to the next hop.
  if (response?.status === 422 && providerPrefix(model) === "gcli") {
    const t422 = Buffer.isBuffer(body) ? body.toString("utf8") : String(body ?? "");
    return /unknown item type/i.test(t422) ? "gcli_unknown_item_type" : null;
  }
  if (response?.status !== 400 || providerPrefix(model) !== "xai") return null;
  const text = Buffer.isBuffer(body) ? body.toString("utf8") : String(body ?? "");
  for (const [kind, re] of XAI_INCOMPATIBLE_400_PATTERNS) {
    if (re.test(text)) return kind;
  }
  return null;
}
```

## server.mjs:1040-1061  thích ứng payload cho hop gcli trên /v1/responses

```js
    let gcliCustomToolNames = null;
    if (isResponsesApi && providerPrefix(model) === "ds") {
      const promoted = promoteAdditionalTools(currentHopPayload);
      if (promoted.changed) {
        currentHopPayload = promoted.payload;
        logEvent("additional_tools_promoted", { attempt: index + 1, comboName, model, promotedCount: promoted.promotedCount });
      }
    } else if (isResponsesApi && providerPrefix(model) === "gcli") {
      const adapted = prepareGrokCliResponsesPayload(currentHopPayload);
      if (adapted.changed) {
        currentHopPayload = adapted.payload;
        gcliCustomToolNames = adapted.customToolNames.size > 0 ? adapted.customToolNames : null;
        logEvent("gcli_payload_adapted", {
          attempt: index + 1,
          comboName,
          model,
          toolCount: Array.isArray(adapted.payload?.tools) ? adapted.payload.tools.length : 0,
          customToolNames: [...adapted.customToolNames],
          droppedTypes: adapted.droppedTypes,
        });
      }
    }
```

## server.mjs:1322-1342  đổi tool custom trả về từ grok-cli

```js
        if (gcliCustomToolNames && response.ok && !streamState.committed && !res.headersSent) {
          const restored = restoreGrokCliCustomToolCalls({
            responseBody,
            contentType: effectiveContentType,
            isStream: Boolean(parsedBody.stream),
            customToolNames: gcliCustomToolNames,
            model: currentHopPayload?.model || parsedBody.model,
          });
          if (restored) {
            responseBody = restored.body;
            effectiveContentType = restored.contentType;
            logEvent("gcli_custom_tool_call_restored", {
              attempt: index + 1,
              comboName,
              model,
              stream: Boolean(parsedBody.stream),
              callCount: restored.callCount,
              toolNames: restored.toolNames,
            });
          }
        }
```

## server.mjs:1429-1439  mọi 4xx chuyển sang hop kế tiếp

```js
        // Every upstream 4xx (400/401/402/403/404/422/429/...) moves on to the next hop, like 5xx.
        // A 4xx never retries the SAME model again (skip duplicate same-model hops, e.g. the
        // non-combo OVERLOAD_SAME_MODEL_RETRIES copy), unless it is a 429, which keeps the
        // existing same-model retry behaviour.
        const clientError4xx = response.status >= 400 && response.status < 500;
        let nextHopIndex = index + 1;
        if (clientError4xx && response.status !== 429) {
          while (nextHopIndex < attemptModels.length && attemptModels[nextHopIndex] === model) nextHopIndex += 1;
        }
        const canFallback4xx = clientError4xx && nextHopIndex < attemptModels.length;
        if ((reason || overloadContent || processingErrorContent || retryableStatus || modelNotFound || toolsReasoningRejected || xaiIncompatible || canFallback4xx) && canRetry && nextHopIndex < attemptModels.length) {
```

## server.mjs:1640-1717  bỏ reasoning_effort / tool_choice cho hop xai

```js
// xai/* hops (e.g. xai/grok-4.7) reject `reasoning_effort` (observed:
// 400 "This model does not support `reasoning_effort` value `none`"), whether
// xai is the first hop or a fallback hop. Strip it per hop, for every value,
// on every path, independent of STRIP_REASONING and of tools. On
// /v1/responses the nested `reasoning.effort` form is stripped too (other
// reasoning keys are kept).
function stripXaiReasoning(next, model, req) {
  const fields = [];
  if (Object.prototype.hasOwnProperty.call(next, "reasoning_effort")) {
    delete next.reasoning_effort;
    fields.push("reasoning_effort");
  }
  const reasoning = next.reasoning;
  if (reasoning && typeof reasoning === "object" && !Array.isArray(reasoning)
    && Object.prototype.hasOwnProperty.call(reasoning, "effort")) {
    const rest = { ...reasoning };
    delete rest.effort;
    if (Object.keys(rest).length) {
      next.reasoning = rest;
      fields.push("reasoning.effort");
    } else {
      delete next.reasoning;
      fields.push("reasoning");
    }
  }
  if (fields.length) {
    reasoningStripCount += 1;
    logEvent("reasoning_stripped", {
      count: reasoningStripCount,
      fields,
      path: String(req.url || "/").split("?")[0] || "/",
      model,
      provider: "xai",
      scope: "hop",
    });
  }
  return next;
}

// xai/* hops reject `tool_choice` when the request carries no tools (observed
// 400 "Invalid request content: A tool_choice was set on the request but no
// tools were specified."), e.g. on /v1/responses fallback hops. Per hop, on
// every path: if tool_choice is present and tools is missing/empty, drop
// tool_choice (and parallel_tool_calls if present).
function hasNonEmptyTools(body) {
  return Array.isArray(body?.tools) && body.tools.length > 0;
}

let xaiToolChoiceStripCount = 0;

function stripXaiToolChoiceWithoutTools(next, model, req) {
  if (!Object.prototype.hasOwnProperty.call(next, "tool_choice")) return next;
  if (hasNonEmptyTools(next)) return next;
  const fields = ["tool_choice"];
  delete next.tool_choice;
  if (Object.prototype.hasOwnProperty.call(next, "parallel_tool_calls")) {
    delete next.parallel_tool_calls;
    fields.push("parallel_tool_calls");
  }
  xaiToolChoiceStripCount += 1;
  logEvent("tool_choice_stripped", {
    count: xaiToolChoiceStripCount,
    fields,
    path: String(req.url || "/").split("?")[0] || "/",
    model,
    provider: "xai",
    scope: "hop",
  });
  return next;
}

function buildAttemptPayload(parsedBody, model, req, config) {
  const next = { ...parsedBody, model };
  if (providerPrefix(model) === "oair" && isResponsesPath(req.url)) applyOairResponsesReasoning(next);
  const prefix = providerPrefix(model);
  if (prefix === "oair" || prefix === "openai") stripOfficialUnsupportedSampling(next);
  if (prefix === "xai") stripXaiReasoning(next, model, req);
  if (prefix === "xai") stripXaiToolChoiceWithoutTools(next, model, req);
```

## dsml-bridge.mjs:255-345  prepareGrokCliResponsesPayload

```js
}

const GCLI_ALLOWED_INPUT_TYPES = new Set(["message", "function_call", "function_call_output"]);

function customInputToArguments(input) {
  return JSON.stringify({ input: typeof input === "string" ? input : JSON.stringify(input ?? "") });
}

/**
 * Adapts a /v1/responses payload for grok-cli (`gcli/*`, cli-chat-proxy.grok.com), which
 * only accepts message / reasoning / function_call / function_call_output style items:
 * - promotes `additional_tools` into top-level `tools` (flattened),
 * - converts `custom` tools to function tools with a single string `input` parameter,
 * - converts history `custom_tool_call(_output)` items to `function_call(_output)`,
 * - drops item types grok cannot parse (e.g. OpenAI-encrypted `reasoning`).
 * Returns { payload, changed, customToolNames:Set, droppedTypes:{} }.
 */
export function prepareGrokCliResponsesPayload(payload) {
  const customToolNames = new Set();
  if (!payload || typeof payload !== "object") return { payload, changed: false, customToolNames, droppedTypes: {} };
  const promoted = promoteAdditionalTools(payload);
  let changed = promoted.changed;
  const next = { ...promoted.payload };

  if (Array.isArray(next.tools)) {
    const flat = flattenNamedTools(next.tools);
    if (flat.length !== next.tools.length) changed = true;
    next.tools = flat.map((t) => {
      if (t.type !== "custom") return t;
      changed = true;
      const name = t.name.trim();
      customToolNames.add(name);
      const fmt = [t.format?.syntax, t.format?.definition].filter(Boolean).join("\n");
      return {
        type: "function",
        name,
        description: [String(t.description || ""), fmt ? `Freeform input format:\n${fmt}` : ""].filter(Boolean).join("\n\n"),
        parameters: {
          type: "object",
          properties: { input: { type: "string", description: "Raw freeform input for this tool" } },
          required: ["input"],
          additionalProperties: false,
        },
      };
    });
    if (next.tools.length === 0) {
      delete next.tools;
      delete next.tool_choice;
      delete next.parallel_tool_calls;
    }
  }

  const droppedTypes = {};
  if (Array.isArray(next.input)) {
    const out = [];
    for (const item of next.input) {
      if (!item || typeof item !== "object") { out.push(item); continue; }
      const type = item.type || (typeof item.role === "string" ? "message" : "");
      if (type === "custom_tool_call") {
        changed = true;
        if (typeof item.name === "string") customToolNames.add(item.name);
        out.push({ type: "function_call", call_id: item.call_id, name: item.name, arguments: customInputToArguments(item.input) });
        continue;
      }
      if (type === "custom_tool_call_output") {
        changed = true;
        out.push({
          type: "function_call_output",
          call_id: item.call_id,
          output: typeof item.output === "string" ? item.output : JSON.stringify(item.output ?? ""),
        });
        continue;
      }
      if (!GCLI_ALLOWED_INPUT_TYPES.has(type)) {
        changed = true;
        droppedTypes[type || "unknown"] = (droppedTypes[type || "unknown"] || 0) + 1;
        continue;
      }
      if (type === "message" && Object.prototype.hasOwnProperty.call(item, "internal_chat_message_metadata_passthrough")) {
        changed = true;
        const { internal_chat_message_metadata_passthrough: _drop, ...rest } = item;
        out.push(rest);
        continue;
      }
      out.push(item);
    }
    next.input = out;
  }

  return { payload: changed ? next : payload, changed, customToolNames, droppedTypes };
}
```

## 9router 0.6.1: executor grok-cli tự xử lý reasoning_effort (trích từ bundle đã minify)

```js
delete b.reasoning_effort   // grok-cli executor chuyển reasoning_effort sang reasoning.effort rồi xóa trường cũ
```
