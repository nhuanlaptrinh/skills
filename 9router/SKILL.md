---
name: 9router
description: "Unified 9Router AI gateway skill (OpenAI/Anthropic-compatible REST) for chat/code-gen, image generation, TTS, STT, embeddings, web search, and web fetch. Use whenever the user mentions 9Router, NINEROUTER_URL, or needs chat, image, audio, embedding, search, or URL fetch via 9Router."
---

# 9Router

Local/remote AI gateway exposing OpenAI-compatible REST. One key, many providers, auto-fallback.

## Setup

```bash
export NINEROUTER_URL="http://localhost:20128"      # or VPS / tunnel URL
export NINEROUTER_KEY="sk-..."                      # from Dashboard → Keys (only if requireApiKey=true)
```

All requests: `${NINEROUTER_URL}/v1/...` with header `Authorization: Bearer ${NINEROUTER_KEY}` (omit if auth disabled).

Verify: `curl $NINEROUTER_URL/api/health` → `{"ok":true}`

## Discover models

For the local Token Codex service at `https://codex.anhlaptrinh.vn/v1`, the current chat-model choices are `gpt-6.2-sol` (default), `GPT-6.1-terra`, and `gpt-6.3-astra`. Keep these exact case-sensitive IDs in new instructions and configurations, and verify the selected model through `/v1/models`. This list applies to Token Codex; other providers and media capabilities use their own discovered catalogs. Updating this skill does not change existing runtime configuration. The website uses the exact API IDs for display names and copyable examples alike. Label `gpt-6.2-sol` as the default for new installations.

```bash
curl $NINEROUTER_URL/v1/models                  # chat/LLM (default)
curl $NINEROUTER_URL/v1/models/image            # image-gen
curl $NINEROUTER_URL/v1/models/tts              # text-to-speech
curl $NINEROUTER_URL/v1/models/embedding        # embeddings
curl $NINEROUTER_URL/v1/models/web              # web search + fetch (entries have `kind` field)
curl $NINEROUTER_URL/v1/models/stt              # speech-to-text
curl $NINEROUTER_URL/v1/models/image-to-text    # vision
```

Use `data[].id` as `model` field in requests. Combos appear with `owned_by:"combo"`.

Response shape:
```json
{ "object": "list", "data": [
  { "id": "openai/gpt-5", "object": "model", "owned_by": "openai", "created": 1735000000 },
  { "id": "tavily/search", "object": "model", "kind": "webSearch", "owned_by": "tavily", "created": 1735000000 }
]}
```

## Capability guides (local references)

Read the matching local reference inside `/root/.agents/skills/9router/references/` when implementing a capability:

| Capability | Endpoint | Local Reference |
|---|---|---|
| Chat / code-gen | `POST /v1/chat/completions` or `/v1/messages` | `references/chat.md` |
| Image generation | `POST /v1/images/generations` | `references/image.md` |
| Text-to-speech (TTS) | `POST /v1/audio/speech` | `references/tts.md` |
| Speech-to-text (STT) | `POST /v1/audio/transcriptions` | `references/stt.md` |
| Embeddings | `POST /v1/embeddings` | `references/embeddings.md` |
| Web search | `POST /v1/search` | `references/web-search.md` |
| Web fetch (URL → markdown) | `POST /v1/web/fetch` | `references/web-fetch.md` |

## Errors

- 401 → set/refresh `NINEROUTER_KEY` (Dashboard → Keys)
- 400 `Invalid model format` → check `model` exists in `/v1/models/<kind>`
- 503 `All accounts unavailable` → wait `retry-after` or add another provider account

## GPT-6.2 pricing on this VPS (2026-11-18)

Native Standard overrides: codex/openai GPT-6.2 Astra and Sol plus openai/text-embedding-3-small. Source: https://developers.openai.com/api/docs/pricing. See /root/_Backups/9router_pricing_20261118T095104Z/README.md for 0.5.119's non-duplicating reasoning override. Native long-context correction installed on disk in /usr/lib/node_modules/9router/app/.next-cli-build/server/chunks/9100.js after checking the vendor hash and isolated raw/daily writes. It takes effect on the next normal process start; no restart is required or scheduled for the billing portals. A package upgrade may replace this file: verify against the new version rather than reapplying an old bundle. Historical native raw/daily costs were left unchanged. The ALT and partner portals already account for successful zero-cost rows and short-priced calls above 272,000 input tokens; do not bill customers twice. For dry-run/verification, maintenance and rollback evidence see /root/_Backups/9router62_billing_20261118T095846Z/README.md. No Fast/Ultrafast or 12h write surcharges without actual usage evidence.

## Upgrade to 0.6.3 & Preserved Custom Patches (2026-12-16)

- Global package upgraded from `0.6.1` to `0.6.3` (`npm i -g 9router@latest --prefer-online`, backup at `/root/_Backups/20261216T170100Z_9router_upgrade_0.6.1_to_0.6.3/`).
- Codex client version `0.177.1` (previously patched in `0.6.1`) is included natively in `0.6.3`.
- Custom Codex `gpt-image-2` billing hook (`/*gpt-image-cost-0.053*/`, setting `a.cost = 0.053` on successful `codex` `gpt-image-2` `/v1/images/generations` records) was ported cleanly onto `0.6.3`'s `/usr/lib/node_modules/9router/app/.next-cli-build/server/chunks/9100.js` (`node --check` verified; clean original saved at `9100.js.0.6.3.orig` in the backup directory). Always verify and re-apply this hook after any future `npm i -g 9router` upgrade.
- Reliable Chat Proxy custom changes (including the `POST /v1/images/edits` -> `/v1/images/generations` translation added 2026-12-28) live outside the npm package in `/root/Automation/9router/reliable_chat_proxy/`. Before and after any 9router upgrade or proxy restore, run the inventory checklist in `/root/.agents/skills/9router-upgrade-preserve-patches/SKILL.md` to confirm every custom change is still present.
