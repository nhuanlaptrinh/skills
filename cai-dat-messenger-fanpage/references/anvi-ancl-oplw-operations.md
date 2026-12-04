# Vận hành chi tiết Messenger Fanpage ANVI, ANCL, OPLW


---

# messenger-anvi-fanpage

Use when operating, checking, starting, or updating the Facebook Messenger auto-reply bot for the ANVI course Fanpage.

## Project

- Project path: `/root/Automation/facebook/01_Mess_Fanpage/01_mes_op_anvi`
- App package: `app/`
- Local port: `8811`
- Local health check: `http://127.0.0.1:8811/health`
- Knowledge root: `/root/Data/second_brain/Second_Brain/01_chuong_trinh_dao_tao/31_domain_anvi`
- Course website: `https://anvi.anhlaptrinh.vn/`
- SQLite DB: `/root/Automation/facebook/01_Mess_Fanpage/01_mes_op_anvi/data/conversations.db`
- Primary AI backend: OpenClaw Chat Completions at `http://127.0.0.1:18789/v1/chat/completions`
- Secondary AI backend: DeepSeek Chat Completions from the ANVI website environment
- OpenClaw agent: `openclaw/messenger-anvi`
- OpenClaw model: `9r/GPT-5.6-luna`
- OpenClaw workspace: `/root/.openclaw/workspace_messenger_anvi`

## Safety Rules

- Do not print or commit real values from `.env`, Meta tokens, app secrets, admin keys, DeepSeek keys, cookies, or private credentials.
- Do not send real Messenger messages unless the user explicitly asks to test live sending.
- Before editing nginx, systemd, cron, or production config, back up the original file to `/root/_Backups`.
- Start the service only after `META_PAGE_ID` and `META_PAGE_ACCESS_TOKEN` are confirmed to belong to the ANVI Fanpage.
- Keep this skill updated if project path, port, webhook route, run command, or input/output logic changes.
- The bot auto-pauses a customer conversation after a human/Page reply echo; do not disable this safety unless explicitly requested.

## Dry Run / Local Checks

```bash
cd /root/Automation/facebook/01_Mess_Fanpage/01_mes_op_anvi
/usr/bin/python3 -m unittest discover -s tests
/usr/bin/python3 - <<'PY'
from app.knowledge import load_knowledge
print(len(load_knowledge()))
PY
```

## Manual Run

```bash
cd /root/Automation/facebook/01_Mess_Fanpage/01_mes_op_anvi
/usr/bin/python3 -m uvicorn app.main:app --host 127.0.0.1 --port 8811
```

Health check:

```bash
curl http://127.0.0.1:8811/health
```

## Systemd

Unit path:

```bash
/etc/systemd/system/01_mes_op_anvi.service
```

Start only after ANVI Fanpage credentials are set and approved:

```bash
systemctl start 01_mes_op_anvi.service
systemctl status 01_mes_op_anvi.service --no-pager -l
```

Enable auto-start only after production verification:

```bash
systemctl enable 01_mes_op_anvi.service
```

## Webhook / Nginx

Expected public route:

```text
https://mess-op.anhlaptrinh.vn/webhook/facebook
```

Proxy target:

```text
http://127.0.0.1:8811/webhook/facebook
```

## Inputs

- Meta webhook events from the ANVI Fanpage.
- Meta `message_echoes` webhook events to detect human/Page replies and pause bot auto-replies for `HUMAN_PAUSE_MINUTES` minutes, default `60`.
- ANVI knowledge Markdown/TXT files under the knowledge root.
- DeepSeek configuration from `/root/Apps/course_websites/10Web_BH/31_domain_anvi/.env` if present.
- Meta credentials and admin key from the project `.env`.
- OpenClaw gateway token read locally from `/root/.openclaw/openclaw.json`; the project does not duplicate this token in `.env`.

## Outputs

- Messenger replies through Meta Send API.
- Conversation state and processed event IDs in SQLite.
- Timed manual takeover state in SQLite column `conversations.manual_pause_until`.
- Service logs in `journalctl -u 01_mes_op_anvi.service` after systemd start.

## Human Takeover Behavior

- Configure `META_APP_ID` when available so the webhook can ignore bot-origin echoes by app ID.
- Bot Send API messages include metadata `01_mes_op_anvi:auto_reply`; echoes with this metadata are ignored.
- Human/Page echo text is saved with role `human`, then that PSID is skipped until the pause window expires.
- No cron is required to resume; the next customer message after `manual_pause_until` is eligible for auto-reply.

## OpenClaw AI Behavior

- `app/chatbot.py` first calls model `openclaw/messenger-anvi`.
- Each Messenger PSID is SHA-256 hashed before being used as the OpenClaw `user` session key.
- OpenClaw agent `messenger-anvi` uses model `9r/GPT-5.6-luna`, workspace isolation, tool profile `minimal`, and denies runtime/filesystem/browser/messaging tools.
- If OpenClaw fails, times out, returns an HTTP/provider/JSON error, or returns an empty answer, the bot retries the same prompt through DeepSeek.
- Only if both OpenClaw and DeepSeek fail or are unavailable does the Messenger bot send the configured fallback message and wait for staff.
- Validate before production restart with `openclaw config validate --json`, `/usr/bin/python3 -m unittest discover -s tests`, and a direct `answer_question()` smoke test that does not call Meta Send API.

---

# messenger-ancl-fanpage

Use when operating, checking, starting, or updating the Facebook Messenger auto-reply bot for the ANCL course Fanpage.

## Project

- Project path: `/root/Automation/facebook/01_Mess_Fanpage/01_mes_op_ancl`
- App package: `app/`
- Local port: `8813`
- Local health check: `http://127.0.0.1:8813/health`
- Knowledge root: `/root/Data/second_brain/Second_Brain/01_chuong_trinh_dao_tao/19_domain_ancl`
- Course website: `https://ancl.anhlaptrinh.vn/`
- SQLite DB: `/root/Automation/facebook/01_Mess_Fanpage/01_mes_op_ancl/data/conversations.db`
- Primary AI backend: OpenClaw Chat Completions at `http://127.0.0.1:18789/v1/chat/completions`
- Secondary AI backend: DeepSeek Chat Completions from the ANCL website environment
- OpenClaw agent: `openclaw/messenger-ancl`
- OpenClaw model: `9r/GPT-5.6-luna`
- OpenClaw workspace: `/root/.openclaw/workspace_messenger_ancl`

## Safety Rules

- Do not print or commit real values from `.env`, Meta tokens, app secrets, admin keys, DeepSeek keys, cookies, or private credentials.
- Do not send real Messenger messages unless the user explicitly asks to test live sending.
- Before editing nginx, systemd, cron, or production config, back up the original file to `/root/_Backups`.
- Start the service only after `META_PAGE_ID` and `META_PAGE_ACCESS_TOKEN` are confirmed to belong to the ANCL Fanpage.
- Keep this skill updated if project path, port, webhook route, run command, or input/output logic changes.
- The bot auto-pauses a customer conversation after a human/Page reply echo; do not disable this safety unless explicitly requested.
- Keep the OpenClaw gateway on loopback; do not expose its operator bearer token publicly or copy it into project documentation.

## Dry Run / Local Checks

```bash
cd /root/Automation/facebook/01_Mess_Fanpage/01_mes_op_ancl
/usr/bin/python3 -m unittest discover -s tests
/usr/bin/python3 - <<'PY'
from app.knowledge import load_knowledge
print(len(load_knowledge()))
PY
```

## Manual Run

```bash
cd /root/Automation/facebook/01_Mess_Fanpage/01_mes_op_ancl
/usr/bin/python3 -m uvicorn app.main:app --host 127.0.0.1 --port 8813
```

Health check:

```bash
curl http://127.0.0.1:8813/health
```

## Systemd

Unit path:

```bash
/etc/systemd/system/01_mes_op_ancl.service
```

Start only after ANCL Fanpage credentials are set and approved:

```bash
systemctl start 01_mes_op_ancl.service
systemctl status 01_mes_op_ancl.service --no-pager -l
```

Enable auto-start only after production verification:

```bash
systemctl enable 01_mes_op_ancl.service
```

## Webhook / Nginx

Expected public route:

```text
https://synalt.anhlaptrinh.vn/messenger-ancl/webhook/facebook
```

Proxy target:

```text
http://127.0.0.1:8813/webhook/facebook
```

## Inputs

- Meta webhook events from the ANCL Fanpage.
- Meta `message_echoes` webhook events to detect human/Page replies and pause bot auto-replies for `HUMAN_PAUSE_MINUTES` minutes, default `60`.
- ANCL knowledge Markdown/TXT files under the knowledge root.
- DeepSeek configuration from `/root/Apps/course_websites/10Web_BH/19_domain_ancl/.env` if present.
- Meta credentials and admin key from the project `.env`.
- OpenClaw gateway token read locally from `/root/.openclaw/openclaw.json`; the project does not duplicate this token in `.env`.

## Outputs

- Messenger replies through Meta Send API.
- Conversation state and processed event IDs in SQLite.
- Timed manual takeover state in SQLite column `conversations.manual_pause_until`.
- Service logs in `journalctl -u 01_mes_op_ancl.service` after systemd start.

## Human Takeover Behavior

- Configure `META_APP_ID` when available so the webhook can ignore bot-origin echoes by app ID.
- Bot Send API messages include metadata `01_mes_op_ancl:auto_reply`; echoes with this metadata are ignored.
- Human/Page echo text is saved with role `human`, then that PSID is skipped until the pause window expires.
- No cron is required to resume; the next customer message after `manual_pause_until` is eligible for auto-reply.

## OpenClaw AI Behavior

- `app/chatbot.py` first calls model `openclaw/messenger-ancl`.
- Each Messenger PSID is SHA-256 hashed before being used as the OpenClaw `user` session key.
- OpenClaw agent `messenger-ancl` uses model `9r/GPT-5.6-luna`, workspace isolation, tool profile `minimal`, and denies runtime/filesystem/browser/messaging tools.
- If OpenClaw fails, times out, returns an HTTP/provider/JSON error, or returns an empty answer, the bot retries the same prompt through DeepSeek.
- Only if both OpenClaw and DeepSeek fail or are unavailable does the Messenger bot send the configured fallback message and wait for staff.
- Validate before production restart with `openclaw config validate --json`, `/usr/bin/python3 -m unittest discover -s tests`, and a direct `answer_question()` smoke test that does not call Meta Send API.

---

# messenger-oplw-fanpage

Use when operating, checking, starting, or updating the Facebook Messenger auto-reply bot for the OPLW course Fanpage.

## Current Operational State — Paused

- On `2026-10-20 08:17 UTC`, the owner requested a temporary stop of all automatic replies for this project.
- `01_mes_op_oplw.service` is stopped and disabled. Do not start, enable, or restart it unless the owner explicitly requests resuming replies.
- This pauses the entire OPLW webhook backend, including conversation-history processing. Incoming webhook forwarding to port `8812` fails while paused; Meta may retry delivery. Other Messenger services and the shared dispatcher remain untouched.
- Backup of the original unit, previous service state, skill, and project note: `/root/_Backups/pause_messenger_oplw_20261020T081729Z/`.

Read-only status check:

```bash
systemctl show 01_mes_op_oplw.service --property=ActiveState,SubState,UnitFileState,MainPID
ss -ltnp '( sport = :8812 )'
```

Pause again if explicitly requested:

```bash
systemctl disable --now 01_mes_op_oplw.service
```

Resume only after an explicit owner request; this immediately allows real Messenger replies and restores startup on boot:

```bash
systemctl enable --now 01_mes_op_oplw.service
systemctl show 01_mes_op_oplw.service --property=ActiveState,SubState,UnitFileState,MainPID
curl --fail --silent --show-error http://127.0.0.1:8812/health
```

## Project

- Project path: `/root/Automation/facebook/01_Mess_Fanpage/01_mes_op_oplw`
- App package: `app/`
- Local port: `8812`
- Local health check: `http://127.0.0.1:8812/health`
- Knowledge root: `/root/Data/second_brain/Second_Brain/01_chuong_trinh_dao_tao/03_domain_oplw`
- Course website: `https://oplw.anhlaptrinh.vn/`
- Done-for-you assistant service: `https://dvtl.anhlaptrinh.vn/`
- SQLite DB: `/root/Automation/facebook/01_Mess_Fanpage/01_mes_op_oplw/data/conversations.db`
- Primary AI backend: OpenClaw Chat Completions at `http://127.0.0.1:18789/v1/chat/completions`
- Secondary AI backend: DeepSeek Chat Completions from the OPLW website environment
- OpenClaw agent: `openclaw/messenger-oplw`
- OpenClaw model: `9r/GPT-5.6-luna`
- OpenClaw workspace: `/root/.openclaw/workspace_messenger_oplw`

## Safety Rules

- Do not print or commit real values from `.env`, Meta tokens, app secrets, admin keys, DeepSeek keys, cookies, or private credentials.
- Do not send real Messenger messages unless the user explicitly asks to test live sending.
- Before editing nginx, systemd, cron, or production config, back up the original file to `/root/_Backups`.
- Prefer checking `/health`, logs, and service status before making changes.
- Keep this skill updated if project path, port, webhook route, run command, or input/output logic changes.
- The bot auto-pauses a customer conversation after a human/Page reply echo; do not disable this safety unless explicitly requested.

## Dry Run / Local Checks

```bash
cd /root/Automation/facebook/01_Mess_Fanpage/01_mes_op_oplw
/usr/bin/python3 -m unittest discover -s tests
/usr/bin/python3 - <<'PY'
from app.knowledge import load_knowledge
print(len(load_knowledge()))
PY
```

## Manual Run

```bash
cd /root/Automation/facebook/01_Mess_Fanpage/01_mes_op_oplw
/usr/bin/python3 -m uvicorn app.main:app --host 127.0.0.1 --port 8812
```

Health check:

```bash
curl http://127.0.0.1:8812/health
```

## Systemd

Unit template:

```bash
/root/Automation/facebook/01_Mess_Fanpage/01_mes_op_oplw/deploy/01_mes_op_oplw.service
```

Install or update only after checking credentials and backing up an existing unit if present:

```bash
cp /root/Automation/facebook/01_Mess_Fanpage/01_mes_op_oplw/deploy/01_mes_op_oplw.service /etc/systemd/system/01_mes_op_oplw.service
systemctl daemon-reload
systemctl status 01_mes_op_oplw.service --no-pager
```

Start only when Meta credentials in project `.env` are real and approved:

```bash
systemctl start 01_mes_op_oplw.service
systemctl status 01_mes_op_oplw.service --no-pager -l
```

## Webhook / Nginx

Expected public route:

```text
https://synalt.anhlaptrinh.vn/messenger-oplw/webhook/facebook
```

Proxy target:

```text
http://127.0.0.1:8812/webhook/facebook
```

Nginx snippet template:

```bash
/root/Automation/facebook/01_Mess_Fanpage/01_mes_op_oplw/deploy/nginx-mess-op.conf.example
```

## Inputs

- Meta webhook events from the OPLW Fanpage.
- Meta `message_echoes` webhook events to detect human/Page replies and pause bot auto-replies for `HUMAN_PAUSE_MINUTES` minutes, default `60`.
- OPLW knowledge Markdown/TXT files under the knowledge root.
- DeepSeek configuration from `/root/Apps/course_websites/10Web_BH/03_domain_oplw/.env` if present.
- Meta credentials and admin key from the project `.env`.
- OpenClaw gateway token read locally from `/root/.openclaw/openclaw.json`; the project does not duplicate this token in `.env`.

## Outputs

- Messenger replies through Meta Send API.
- Conversation state and processed event IDs in SQLite.
- Timed manual takeover state in SQLite column `conversations.manual_pause_until`.
- Service logs in `journalctl -u 01_mes_op_oplw.service` after systemd install/start.

## Done-For-You Assistant Offer

- If a customer does not want to study, lacks time to study, or asks Anh Lập Trình to build a private assistant, state that the done-for-you service costs `5 triệu đồng` per assistant.
- State that the assistant can accept commands through Zalo or Telegram.
- Send `https://dvtl.anhlaptrinh.vn/` for service details.
- Do not confuse this full assistant price with small custom support or add-on implementation priced around `1 triệu đồng`.
- Source of truth: `01_du_lieu_website_chatbot_oplw_anhlaptrinh_vn/03_du_lieu_chatbot_tu_van.md` under the knowledge root and `app/chatbot.py`.

## Human Takeover Behavior

- Configure `META_APP_ID` when available so the webhook can ignore bot-origin echoes by app ID.
- Bot Send API messages include metadata `01_mes_op_oplw:auto_reply`; echoes with this metadata are ignored.
- Human/Page echo text is saved with role `human`, then that PSID is skipped until the pause window expires.
- No cron is required to resume; the next customer message after `manual_pause_until` is eligible for auto-reply.

## OpenClaw AI Behavior

- `app/chatbot.py` first calls model `openclaw/messenger-oplw`.
- Each Messenger PSID is SHA-256 hashed before being used as the OpenClaw `user` session key.
- OpenClaw agent `messenger-oplw` uses model `9r/GPT-5.6-luna`, workspace isolation, tool profile `minimal`, and denies runtime/filesystem/browser/messaging tools.
- If OpenClaw fails, times out, returns an HTTP/provider/JSON error, or returns an empty answer, the bot retries the same prompt through DeepSeek.
- Only if both OpenClaw and DeepSeek fail or are unavailable does the Messenger bot send the configured fallback message and wait for staff.
- Validate before production restart with `openclaw config validate --json`, `/usr/bin/python3 -m unittest discover -s tests`, and a direct `answer_question()` smoke test that does not call Meta Send API.

## Admin Actions

Pause one PSID:

```bash
curl -X POST -H "X-Admin-Key: ADMIN_API_KEY" \
  http://127.0.0.1:8812/admin/conversations/PSID/pause
```

Resume one PSID:

```bash
curl -X POST -H "X-Admin-Key: ADMIN_API_KEY" \
  http://127.0.0.1:8812/admin/conversations/PSID/resume
```

Reload knowledge:

```bash
curl -X POST -H "X-Admin-Key: ADMIN_API_KEY" \
  http://127.0.0.1:8812/admin/knowledge/reload
```
