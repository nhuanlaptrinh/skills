[CmdletBinding()]
param(
  [Parameter(Mandatory = $true)] [string] $GatewayHost,
  [int] $SshPort = 2214,
  [Parameter(Mandatory = $true)] [string] $SshUser,
  [int] $GatewayPort = 18789,
  [Parameter(Mandatory = $true)] [string] $NodeDisplayName,
  [string] $PrivateKeyPath = '',
  [string] $GatewayToken = '',
  [string] $TaskUser = '',
  [string] $TaskName = 'OpenClaw Gateway Tunnel',
  [string] $NodeTaskName = 'OpenClaw Node',
  [string] $InstallDir = 'C:\OpenClaw'
)

$ErrorActionPreference = 'Stop'

function Require-Command([string] $Name) {
  if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) {
    throw "Required command not found: $Name"
  }
}

Require-Command 'ssh.exe'
Require-Command 'ssh-keygen.exe'
Require-Command 'schtasks.exe'
Require-Command 'openclaw'

if ([string]::IsNullOrWhiteSpace($PrivateKeyPath)) {
  $PrivateKeyPath = Join-Path $env:USERPROFILE '.ssh\openclaw_node_ed25519'
}
if ([string]::IsNullOrWhiteSpace($TaskUser)) {
  $TaskUser = "$env:USERDOMAIN\$env:USERNAME"
}

New-Item -ItemType Directory -Path $InstallDir -Force | Out-Null
$keyDir = Split-Path -Parent $PrivateKeyPath
New-Item -ItemType Directory -Path $keyDir -Force | Out-Null

if (-not (Test-Path -LiteralPath $PrivateKeyPath -PathType Leaf)) {
  & ssh-keygen.exe -t ed25519 -N '""' -C "windows-node-$env:COMPUTERNAME" -f $PrivateKeyPath
  if ($LASTEXITCODE -ne 0) { throw "Could not create SSH key: $PrivateKeyPath" }
}
$publicKeyPath = "$PrivateKeyPath.pub"
if (-not (Test-Path -LiteralPath $publicKeyPath -PathType Leaf)) {
  throw "Public key not found: $publicKeyPath"
}
icacls $PrivateKeyPath /inheritance:r /grant:r "${env:USERNAME}:(R)" | Out-Null

$ssh = Join-Path $env:SystemRoot 'System32\OpenSSH\ssh.exe'
$cmdPath = Join-Path $InstallDir 'gateway-tunnel.cmd'
$vbsPath = Join-Path $InstallDir 'gateway-tunnel.vbs'
$nodeVbsPath = Join-Path $InstallDir 'node-hidden.vbs'
$key = (Resolve-Path -LiteralPath $PrivateKeyPath).Path

$cmdLines = @(
  '@echo off',
  'setlocal',
  ':retry',
  ('"{0}" -o IdentitiesOnly=yes -o PreferredAuthentications=publickey -o BatchMode=yes -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 -o ServerAliveCountMax=3 -o StrictHostKeyChecking=accept-new -N -L 127.0.0.1:{1}:127.0.0.1:{1} -p {2} -i "{3}" {4}@{5}' -f $ssh, $GatewayPort, $SshPort, $key, $SshUser, $GatewayHost),
  'timeout /t 10 /nobreak >nul',
  'goto retry'
)
Set-Content -LiteralPath $cmdPath -Value $cmdLines -Encoding ASCII

$vbsLines = @(
  'Set shell = CreateObject("WScript.Shell")',
  ('shell.Run "cmd.exe /d /c ""{0}""", 0, False' -f $cmdPath)
)
Set-Content -LiteralPath $vbsPath -Value $vbsLines -Encoding ASCII

$nodeCommand = (Get-Command openclaw).Source
$nodeLines = @(
  'Set shell = CreateObject("WScript.Shell")',
  ('shell.Run "cmd.exe /d /c ""{0}""", 0, False' -f $nodeCommand)
)
Set-Content -LiteralPath $nodeVbsPath -Value $nodeLines -Encoding ASCII

$tunnelAction = "wscript.exe `"$vbsPath`""
& schtasks.exe /Delete /TN $TaskName /F 2>$null | Out-Null
& schtasks.exe /Create /TN $TaskName /SC ONLOGON /RU $TaskUser /IT /RL HIGHEST /F /TR $tunnelAction | Out-Host
if ($LASTEXITCODE -ne 0) { throw "Could not create scheduled task $TaskName" }
& schtasks.exe /Run /TN $TaskName | Out-Host

Write-Host "Created $cmdPath"
Write-Host "Created $vbsPath"
Write-Host "Started task $TaskName"
Write-Host 'PUBLIC_KEY_BEGIN'
Get-Content -LiteralPath $publicKeyPath
Write-Host 'PUBLIC_KEY_END'
Write-Host 'Install the printed public key on the Gateway SSH account, then continue.'

$deadline = (Get-Date).AddSeconds(30)
$connected = $false
while ((Get-Date) -lt $deadline) {
  $probe = Test-NetConnection -ComputerName 127.0.0.1 -Port $GatewayPort -WarningAction SilentlyContinue
  if ($probe.TcpTestSucceeded) { $connected = $true; break }
  Start-Sleep -Seconds 3
}
if (-not $connected) {
  throw "Tunnel is not ready on 127.0.0.1:$GatewayPort. Install the public key, then rerun this script."
}

if (-not [string]::IsNullOrWhiteSpace($GatewayToken)) {
  $env:OPENCLAW_GATEWAY_TOKEN = $GatewayToken
}
& openclaw node install --host 127.0.0.1 --port $GatewayPort --display-name $NodeDisplayName --all-commands --auth-from-env --force
if ($LASTEXITCODE -ne 0) { throw 'openclaw node install failed' }

$nodeAction = "wscript.exe `"$nodeVbsPath`""
& schtasks.exe /End /TN $NodeTaskName 2>$null | Out-Null
& schtasks.exe /Create /TN $NodeTaskName /SC ONLOGON /RU $TaskUser /IT /RL HIGHEST /F /TR $nodeAction | Out-Host
if ($LASTEXITCODE -ne 0) { throw "Could not create scheduled task $NodeTaskName" }
& schtasks.exe /Run /TN $NodeTaskName | Out-Host
Start-Sleep -Seconds 5
& openclaw node status
Write-Host 'Node task runs at Windows user logon with highest privileges and no visible window.'
Write-Host 'It cannot run before logon because the device token belongs to this Windows user profile.'
