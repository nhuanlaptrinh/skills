---
name: bat-node-windows-openclaw
description: Configure a Windows OpenClaw node to reconnect automatically after Windows logon through an SSH local tunnel to a Gateway, and move an existing node file to the Gateway when file.fetch fails. Use when Antigravity on a Windows machine must connect that machine as a full-permission node, hide the tunnel, and start it when the user logs on, or when a JPEG on that node must be delivered to Zalo.
---

# Windows OpenClaw node with automatic reconnect

Use this skill when Antigravity is running on the Windows computer that should become the node. The outcome is a hidden, retrying SSH tunnel and the OpenClaw-generated node task. Both start when that Windows user logs on under the same interactive profile that owns the SSH key and device token.

## Required inputs

Collect these values for the target Gateway. Do not reuse values from another machine.

- Gateway public host or IP
- Gateway SSH port
- SSH account
- OpenClaw Gateway port, normally `18789`
- Local tunnel port (defaults to the Gateway port; choose another free port if it is already occupied)
- Gateway bind host as seen from SSH (normally `127.0.0.1`; use `-RemoteGatewayHost` for a non-local bind)
- Node display name, using the Windows computer name
- Gateway token, only when the node is not already paired
- The Windows account that will stay logged on and own the node (normally the interactive user)

Do not put a private key, password, token, or fixed host address into this skill. The private key is created on the Windows machine and stays there. Only its public key is copied to the Gateway SSH account.

## Important behavior

- The tunnel is local to the Windows machine. The node connects to `127.0.0.1:<gateway-port>`.
- Both tasks run at logon as the same non-SYSTEM Windows account because the SSH key and OpenClaw device token belong to that profile. `SYSTEM` is not a supported node account: it has no interactive user profile and cannot reuse the user's token or desktop.
- If a management tool invokes the installer as `SYSTEM`, the installer must stop. Sign in as the Windows account that will own the node, or create a dedicated non-SYSTEM service account, sign in once to create its profile, and install there. Do not silently mix a SYSTEM tunnel with a user node.
- Use hidden `wscript.exe` launchers. The tunnel batch retries 10 seconds after SSH drops.
- Do not replace the node launcher created by `openclaw node install`. It creates `%USERPROFILE%\.openclaw\node.cmd` and `node.vbs` with the complete `node run` command. A wrapper that only launches `openclaw.ps1` is invalid and will not connect a node.
- Use `BatchMode=yes` so Task Scheduler never waits for a password.
- Install the node with `--all-commands` and `--auth-from-env`.
- OpenClaw may still withhold direct file-write commands such as `file.write`, `file.create`, `dir.fetch`, and `dir.list`. Report that as a platform safety limit, not as an installation failure.
- A Windows node can advertise `file.fetch` only after its updated command surface is approved. Approval does not make `file.fetch` reliable: the invoke can disconnect or time out. Do not keep retrying it.
- Do not enable Windows auto-logon unless the user explicitly asks. Auto-logon stores a Windows credential.
- Approve a new device on the Gateway only after the user authorizes that Windows machine.
- The installer uses `%LOCALAPPDATA%\OpenClaw` by default, so a standard Windows user does not need to create `C:\OpenClaw` or run PowerShell as administrator.
- The SSH key is deliberately unencrypted for unattended reconnect; create one key per Windows machine and never copy its private half. If organizational policy requires passphrases, use a separate approved credential/service design instead of putting a password in a task.
- `ONLOGON` means after the selected user signs in. A user-profile node cannot authenticate before that account has a profile. If the machine must operate before any user logon, that is a separate headless design: pair a separately named SYSTEM/service-account node and accept that it cannot access the user's desktop. This skill does not create that design implicitly.

## Procedure for Antigravity

1. On the Windows machine, verify `openclaw`, `ssh.exe`, `ssh-keygen.exe`, `schtasks.exe`, and `wscript.exe` exist. The OpenClaw CLI version must match the Gateway version. Check that the chosen local port is free and that Windows networking is online.
2. Run `scripts/Install-OpenClawWindowsNode.ps1` in the logged-on user session. Supply the Gateway host, SSH port, SSH user, Gateway port, display name, and Gateway token when pairing is required. Add `-LocalPort` when the default local port is occupied, or `-RemoteGatewayHost` when the Gateway is not listening on remote loopback. Do not run it as `SYSTEM`.
3. Read only the line between `PUBLIC_KEY_BEGIN` and `PUBLIC_KEY_END`. Install that public key in the Gateway SSH account. Never read or transmit the private key file.
4. If the script stops because the tunnel is not ready, rerun the same command after the public key is installed. The script reuses the existing key.
5. On the Gateway, inspect `openclaw devices list` and `openclaw nodes status --json`. Approve only the pending device whose display name matches this Windows machine.
6. Validate in this order.
   - `Test-NetConnection 127.0.0.1 -Port <local-port>` returns `TcpTestSucceeded : True`.
   - `openclaw node status` reports the node runtime as running.
   - Both scheduled tasks show the same Windows user and logon trigger. The node task action must point to `%USERPROFILE%\\.openclaw\\node.vbs`/`node.cmd` and its command must contain `node run`.
   - Gateway-side `openclaw nodes status --json` reports `paired: true`, `connected: true`, and `approvalState: approved`.
   - Ask the bot to run `hostname` on the named node. The result must equal the Windows computer name.

### When the machine is controlled as SYSTEM

`SYSTEM` is a service identity, not the Windows user that should own this node. The installer deliberately refuses it. Create/use a dedicated non-SYSTEM Windows account, sign in once, and run the installer in that account's session. If pre-logon operation is mandatory, design a separate headless node with its own service-account/SYSTEM profile, SSH key, device approval, and display name; never mix it with the user's node.
## Reusable script

Run this in the Windows user session that should own the node.

```powershell
& .\scripts\Install-OpenClawWindowsNode.ps1 `
  -GatewayHost '<gateway-public-host>' `
  -SshPort 2214 `
  -SshUser '<ssh-user>' `
  -GatewayPort 18789 `
  -LocalPort 18789 `
  -NodeDisplayName "Windows Node ($env:COMPUTERNAME)" `
  -GatewayToken '<gateway-token-if-needed>'
```

The script writes the tunnel files under `%LOCALAPPDATA%\OpenClaw` by default. Pass `-InstallDir` to select another user-writable directory. `openclaw node install` owns the node files under `%USERPROFILE%\\.openclaw`.

- `gateway-tunnel.cmd` contains the retrying SSH forward.
- `gateway-tunnel.vbs` starts that forward without a visible console.
- `%USERPROFILE%\\.openclaw\\node.cmd` and `node.vbs` start the OpenClaw node without a visible console.
- Scheduled tasks are `OpenClaw Gateway Tunnel` and the task generated by `openclaw node install`, normally `OpenClaw Node`.

### Reuse on another Windows machine

The installer is idempotent for the SSH key and tunnel task. Run it once, copy only the printed public key to the Gateway, then run the exact same command again. It reuses the key and does not create a second node wrapper. For an existing installation, validate instead of reinstalling:

```powershell
& .\scripts\Install-OpenClawWindowsNode.ps1 `
  -GatewayHost '<gateway-public-host>' -SshUser '<ssh-user>' `
  -NodeDisplayName "Windows Node ($env:COMPUTERNAME)" -LocalPort 18789 -ValidateOnly
```

`-ValidateOnly` checks the current execution identity, private-key presence, generated `node.cmd`, node task action, and local tunnel port. If the task points to `C:\OpenClaw\node-hidden.vbs` or a bare `openclaw.ps1`, rerun `openclaw node install ... --force` from the logged-on user and validate again. It intentionally refuses to repair a task owned by another account; remove a legacy `SYSTEM` task from an elevated Task Scheduler session only after confirming it is obsolete.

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
- The node is paired but disconnected. Confirm both tasks run as the same logged-on non-SYSTEM user, then check the SSH public key and approved device. A task owned by `SYSTEM` is not repaired or reused by this skill.
- A console window appears. The task action must be `wscript.exe`, not `cmd.exe` directly.
- A laptop on battery does not start. Remove AC-power conditions from both tasks.
- Inspect an old node with `openclaw nodes status` before removing or pairing another device.
