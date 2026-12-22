---
name: bat-node-windows-openclaw
description: Configure a Windows OpenClaw node to reconnect automatically after Windows logon through an SSH local tunnel to a Gateway, and move an existing node file to the Gateway when file.fetch fails. Use when Antigravity on a Windows machine must connect that machine as a full-permission node, hide the tunnel, and start it when the user logs on, or when a JPEG on that node must be delivered to Zalo.
---

# Windows OpenClaw node with automatic reconnect

Use this skill when Antigravity is running on the Windows computer that should become the node. The outcome is a hidden, retrying SSH tunnel and a hidden OpenClaw node task. Both start when that Windows user logs on and run with the highest privileges available to the user.

## Required inputs

Collect these values for the target Gateway. Do not reuse values from another machine.

- Gateway public host or IP
- Gateway SSH port
- SSH account
- OpenClaw Gateway port, normally `18789`
- Node display name, using the Windows computer name
- Gateway token, only when the node is not already paired

Do not put a private key, password, token, or fixed host address into this skill. The private key is created on the Windows machine and stays there. Only its public key is copied to the Gateway SSH account.

## Important behavior

- The tunnel is local to the Windows machine. The node connects to `127.0.0.1:<gateway-port>`.
- Both tasks run at user logon because the SSH key and OpenClaw device token belong to that Windows profile.
- Do not run the node task as `SYSTEM`. That account cannot read the device token in the user profile, so the node stays disconnected.
- Use hidden `wscript.exe` launchers. The tunnel batch retries 10 seconds after SSH drops.
- Use `BatchMode=yes` so Task Scheduler never waits for a password.
- Install the node with `--all-commands` and `--auth-from-env`.
- OpenClaw may still withhold direct file-write commands such as `file.write`, `file.create`, `dir.fetch`, and `dir.list`. Report that as a platform safety limit, not as an installation failure.
- A Windows node can advertise `file.fetch` only after its updated command surface is approved. Approval does not make `file.fetch` reliable: the invoke can disconnect or time out. Do not keep retrying it.
- Do not enable Windows auto-logon unless the user explicitly asks. Auto-logon stores a Windows credential.
- Approve a new device on the Gateway only after the user authorizes that Windows machine.

## Procedure for Antigravity

1. On the Windows machine, verify `openclaw`, `ssh.exe`, `ssh-keygen.exe`, and `schtasks.exe` exist. The OpenClaw CLI version must match the Gateway version.
2. Run `scripts/Install-OpenClawWindowsNode.ps1` in the logged-on user session. Supply the Gateway host, SSH port, SSH user, Gateway port, display name, and Gateway token when pairing is required.
3. Read only the line between `PUBLIC_KEY_BEGIN` and `PUBLIC_KEY_END`. Install that public key in the Gateway SSH account. Never read or transmit the private key file.
4. If the script stops because the tunnel is not ready, rerun the same command after the public key is installed. The script reuses the existing key.
5. On the Gateway, inspect `openclaw devices list` and `openclaw nodes status --json`. Approve only the pending device whose display name matches this Windows machine.
6. Validate in this order.
   - `Test-NetConnection 127.0.0.1 -Port <gateway-port>` returns `TcpTestSucceeded : True`.
   - `openclaw node status` reports the node runtime as running.
   - Both scheduled tasks show the Windows user, highest privileges, and logon trigger.
   - Gateway-side `openclaw nodes status --json` reports `paired: true`, `connected: true`, and `approvalState: approved`.
   - Ask the bot to run `hostname` on the named node. The result must equal the Windows computer name.

## Reusable script

Run this in the Windows user session that should own the node.

```powershell
& .\scripts\Install-OpenClawWindowsNode.ps1 `
  -GatewayHost '<gateway-public-host>' `
  -SshPort 2214 `
  -SshUser '<ssh-user>' `
  -GatewayPort 18789 `
  -NodeDisplayName "Windows Node ($env:COMPUTERNAME)" `
  -GatewayToken '<gateway-token-if-needed>'
```

The script writes these files under `C:\OpenClaw`.

- `gateway-tunnel.cmd` contains the retrying SSH forward.
- `gateway-tunnel.vbs` starts that forward without a visible console.
- `node-hidden.vbs` starts the OpenClaw node without a visible console.
- Scheduled tasks are `OpenClaw Gateway Tunnel` and `OpenClaw Node`.

## Move a file from the Windows node

Use this when a file already exists on the Windows node and must reach the Gateway, including a JPEG that Zalo still needs to send. Do not use a new screenshot tool when antivirus blocks it and the existing image is valid.

1. Run Windows commands with `node.invoke` and `system.run`, using `cmd /c` or `python -c`. Do not use `nodes invoke` for `system.run`; that CLI rejects it.
2. Locate the file with a narrow `dir` command and record its exact byte count. If `file.fetch` is denied, approve the pending command surface for this paired node with `openclaw nodes approve <requestId>`, then test one fetch.
3. When `file.fetch` disconnects or times out, stop using it. On the node, Base64-encode the exact file to `%TEMP%` and print its length. Read that text in 3,500-character slices, one slice per invoke. If a slice disconnects, retry only that slice.
4. Join the slices, decode them, and accept the copy only when its byte count and format match the source. A JPEG must start with `FF D8` and end with `FF D9`.
5. Delete the node's temporary encoded file after verification. Keep the original unless the user asks to delete it.

`file.fetch` can also return `NO_POLICY` because file-transfer is deny-by-default. Do not add a file-transfer policy while the Windows fetch itself is hanging. The chunked transfer above does not need one.

For a Zalo group, stage the verified file under the Gateway config media outbound directory, normally `/root/.openclaw/media/outbound`. Files in `/tmp`, the state media directory, or the agent workspace can be rejected for that session. Send with `openclaw message send --channel zalouser --target group:<numeric-group-id> --media <staged-file>`. A bare numeric target is not a group send.

Accept the send only when `deliveryStatus` is `sent`, the receipt has a non-empty media `messageId`, and `threadId` or `conversationId` equals the group id. A timeout or missing receipt is not sent. Do not send the same file again until that receipt is checked.

## Troubleshooting

- `TcpTestSucceeded : False` means the tunnel or public-key authorization failed. Test SSH manually with `-v`, then check the host, port, and installed public key.
- SSH asks for a password. Confirm the key has no passphrase and the task uses `BatchMode=yes`. Do not save a password in the task.
- The node is paired but disconnected. Confirm the node task runs as the logged-on user, not `SYSTEM`, and restart it after the tunnel is ready.
- A console window appears. The task action must be `wscript.exe`, not `cmd.exe` directly.
- A laptop on battery does not start. Remove AC-power conditions from both tasks.
- Inspect an old node with `openclaw nodes status` before removing or pairing another device.
