[CmdletBinding()]
param(
  [Parameter(Mandatory = $true)] [string] $GatewayHost,
  [int] $SshPort = 2214,
  [Parameter(Mandatory = $true)] [string] $SshUser,
  [int] $GatewayPort = 18789,
  [int] $LocalPort = 0,
  [string] $RemoteGatewayHost = '127.0.0.1',
  [Parameter(Mandatory = $true)] [string] $NodeDisplayName,
  [string] $PrivateKeyPath = '',
  [string] $GatewayToken = '',
  [string] $OpenClawPath = '',
  [string] $TaskUser = '',
  [string] $TaskName = 'OpenClaw Gateway Tunnel',
  [string] $NodeTaskName = 'OpenClaw Node',
  [string] $InstallDir = '',
  [switch] $ValidateOnly
)

$ErrorActionPreference = 'Stop'

function Require-Command([string] $Name) {
  if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) {
    throw "Required command not found: $Name"
  }
}

function Get-AccountSid([string] $Account) {
  try {
    return ([System.Security.Principal.NTAccount]$Account).Translate([System.Security.Principal.SecurityIdentifier]).Value
  } catch {
    return $null
  }
}

function Get-TaskPrincipalSid($Task) {
  if (-not $Task -or [string]::IsNullOrWhiteSpace($Task.Principal.UserId)) { return $null }
  if ($Task.Principal.UserId -match '^S-') { return $Task.Principal.UserId }
  return Get-AccountSid $Task.Principal.UserId
}

function Assert-TaskRunsAsCurrentUser($Task, [string] $Name) {
  if (-not $Task) { throw "Scheduled task not found: $Name" }
  $expectedSid = $currentSid
  $actualSid = Get-TaskPrincipalSid $Task
  if (-not $expectedSid -or -not $actualSid -or $expectedSid -ne $actualSid) {
    throw "Task '$Name' must run as $currentUser, not '$($Task.Principal.UserId)'. SYSTEM is deliberately not supported."
  }
  $allowedLogonTypes = @('Interactive', 'InteractiveToken', 'InteractiveOrPassword', 'S4U')
  if ($Task.Principal.LogonType -notin $allowedLogonTypes) {
    throw "Task '$Name' has unsupported logon type '$($Task.Principal.LogonType)'. It must be an interactive task for $currentUser."
  }
}

function Set-ReliableTaskSettings([string] $Name) {
  $settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -RestartCount 3 `
    -RestartInterval (New-TimeSpan -Minutes 1) `
    -ExecutionTimeLimit (New-TimeSpan -Seconds 0) `
    -MultipleInstances IgnoreNew
  Set-ScheduledTask -TaskName $Name -Settings $settings -ErrorAction Stop | Out-Null
}

function Wait-PortFree([int] $Port, [int] $Seconds = 10) {
  $until = (Get-Date).AddSeconds($Seconds)
  do {
    # A listener on 0.0.0.0 or :: also occupies the requested loopback port.
    $listeners = @(Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)
    if ($listeners.Count -eq 0) { return }
    Start-Sleep -Milliseconds 500
  } while ((Get-Date) -lt $until)
  $details = foreach ($listener in $listeners) {
    $process = Get-CimInstance Win32_Process -Filter "ProcessId = $($listener.OwningProcess)" -ErrorAction SilentlyContinue
    "PID $($listener.OwningProcess): $($process.CommandLine)"
  }
  throw "Local port *:$Port is already occupied. Stop the reported process or choose -LocalPort another free port.`n$($details -join [Environment]::NewLine)"
}

Require-Command 'ssh.exe'
Require-Command 'ssh-keygen.exe'
Require-Command 'schtasks.exe'
Require-Command 'Get-NetTCPConnection'

if ([string]::IsNullOrWhiteSpace($PrivateKeyPath)) {
  $PrivateKeyPath = Join-Path $env:USERPROFILE '.ssh\openclaw_node_ed25519'
}
$identity = [System.Security.Principal.WindowsIdentity]::GetCurrent()
$currentUser = $identity.Name
$currentSid = $identity.User.Value
if ($currentSid -eq 'S-1-5-18' -or $currentUser -match '(?i)(^|\\)SYSTEM$') {
  throw 'This skill never runs the tunnel or node as SYSTEM. Sign in as the Windows user that will own the node, or create a dedicated non-SYSTEM service account, sign in once to create its profile, and run this installer there.'
}
if ([string]::IsNullOrWhiteSpace($TaskUser)) {
  $TaskUser = $currentUser
}

if ([string]::IsNullOrWhiteSpace($OpenClawPath)) {
  $openClawCommand = Get-Command openclaw -ErrorAction SilentlyContinue
  if (-not $openClawCommand) {
    throw "OpenClaw CLI was not found for $currentUser. Install it globally or pass -OpenClawPath with the full path to openclaw.cmd/openclaw.ps1."
  }
  $OpenClawPath = $openClawCommand.Source
} elseif (-not (Test-Path -LiteralPath $OpenClawPath -PathType Leaf)) {
  throw "OpenClawPath does not exist: $OpenClawPath"
}

$taskUserSid = Get-AccountSid $TaskUser
if (-not $taskUserSid -or $taskUserSid -ne $currentSid) {
  throw "TaskUser must resolve to the logged-on installer identity ($currentUser). SYSTEM and other accounts are not supported."
}
if ([string]::IsNullOrWhiteSpace($InstallDir)) { $InstallDir = Join-Path $env:LOCALAPPDATA 'OpenClaw' }
if ($LocalPort -eq 0) { $LocalPort = $GatewayPort }
if ($SshPort -lt 1 -or $SshPort -gt 65535) { throw "SshPort must be between 1 and 65535" }
if ($GatewayPort -lt 1 -or $GatewayPort -gt 65535) { throw "GatewayPort must be between 1 and 65535" }
if ($LocalPort -lt 1 -or $LocalPort -gt 65535) { throw "LocalPort must be between 1 and 65535" }
foreach ($value in @($GatewayHost, $RemoteGatewayHost, $SshUser, $NodeDisplayName)) {
  if ([string]::IsNullOrWhiteSpace($value) -or $value -match '[\"`r`n;&|<>^%]') {
    throw 'Gateway host, remote host, SSH user, and node display name must be non-empty and contain no shell metacharacters or newlines.'
  }
}
foreach ($pathValue in @($PrivateKeyPath, $InstallDir)) {
  if ($pathValue -match '["`r`n;&|<>^%]') { throw 'PrivateKeyPath and InstallDir may not contain quotes, newlines, or shell metacharacters.' }
}
foreach ($taskValue in @($TaskName, $NodeTaskName)) {
  if ([string]::IsNullOrWhiteSpace($taskValue) -or $taskValue -match '["/\\\[\]:;|=,]') {
    throw 'Task names must be non-empty and use only ordinary Task Scheduler name characters.'
  }
}

New-Item -ItemType Directory -Path $InstallDir -Force | Out-Null
$keyDir = Split-Path -Parent $PrivateKeyPath
New-Item -ItemType Directory -Path $keyDir -Force | Out-Null

$ssh = (Get-Command ssh.exe -ErrorAction Stop).Source
$sshKeygen = (Get-Command ssh-keygen.exe -ErrorAction Stop).Source
$schtasks = (Get-Command schtasks.exe -ErrorAction Stop).Source
$wscript = (Get-Command wscript.exe -ErrorAction Stop).Source
$cmdPath = Join-Path $InstallDir 'gateway-tunnel.cmd'
$vbsPath = Join-Path $InstallDir 'gateway-tunnel.vbs'
$nodeCmdPath = Join-Path $env:USERPROFILE '.openclaw\node.cmd'
$nodeVbsPath = Join-Path $env:USERPROFILE '.openclaw\node.vbs'

if ($ValidateOnly) {
  if (-not (Test-Path -LiteralPath $PrivateKeyPath -PathType Leaf)) { throw "Private key not found: $PrivateKeyPath" }
  try { $null = Get-Content -LiteralPath $PrivateKeyPath -TotalCount 1 -ErrorAction Stop } catch { throw "Private key is not readable by ${currentUser}: $PrivateKeyPath" }
  if (-not (Test-Path -LiteralPath "$PrivateKeyPath.pub" -PathType Leaf)) { throw "Public key not found: $PrivateKeyPath.pub" }
  & $sshKeygen -y -P '' -f $PrivateKeyPath 2>$null | Out-Null
  if ($LASTEXITCODE -ne 0) { throw "The private key has a passphrase or is invalid. Use a dedicated unencrypted key for an unattended task: $PrivateKeyPath" }
  if (-not (Test-Path -LiteralPath $nodeCmdPath -PathType Leaf)) { throw "OpenClaw node command not found: $nodeCmdPath" }
  if (-not (Test-Path -LiteralPath $nodeVbsPath -PathType Leaf)) { throw "OpenClaw node launcher not found: $nodeVbsPath" }
  $nodeText = Get-Content -LiteralPath $nodeCmdPath -Raw
  if ($nodeText -notmatch '\bnode\s+run\b') { throw "Invalid node.cmd: it does not contain 'node run'. Reinstall with openclaw node install." }
  $nodeTask = Get-ScheduledTask -TaskName $NodeTaskName -ErrorAction SilentlyContinue
  $tunnelTask = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
  Assert-TaskRunsAsCurrentUser $nodeTask $NodeTaskName
  Assert-TaskRunsAsCurrentUser $tunnelTask $TaskName
  $nodeActionText = ($nodeTask.Actions | ForEach-Object { "$($_.Execute) $($_.Arguments)" }) -join ' '
  $tunnelActionText = ($tunnelTask.Actions | ForEach-Object { "$($_.Execute) $($_.Arguments)" }) -join ' '
  if ($nodeActionText -notmatch '(?i)\.openclaw\\node\.(vbs|cmd)') { throw "Node task points to an invalid launcher: $nodeActionText" }
  if ($tunnelActionText -notmatch [regex]::Escape($vbsPath)) { throw "Tunnel task points to an invalid launcher: $tunnelActionText" }
  Write-Host "VALID: user=$currentUser; node task action=$nodeActionText; tunnel task action=$tunnelActionText"
  $probe = Test-NetConnection -ComputerName 127.0.0.1 -Port $LocalPort -WarningAction SilentlyContinue
  Write-Host "Tunnel port $LocalPort reachable: $($probe.TcpTestSucceeded)"
  if (-not $probe.TcpTestSucceeded) { exit 2 }
  exit 0
}

if (-not (Test-Path -LiteralPath $PrivateKeyPath -PathType Leaf)) {
  & $sshKeygen -t ed25519 -N '' -C "windows-node-$env:COMPUTERNAME" -f $PrivateKeyPath
  if ($LASTEXITCODE -ne 0) { throw "Could not create SSH key: $PrivateKeyPath" }
}
$publicKeyPath = "$PrivateKeyPath.pub"
if (-not (Test-Path -LiteralPath $publicKeyPath -PathType Leaf)) {
  throw "Public key not found: $publicKeyPath"
}
& $sshKeygen -y -P '' -f $PrivateKeyPath 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) { throw "The private key has a passphrase or is invalid. Use a dedicated unencrypted key for an unattended task: $PrivateKeyPath" }
icacls $PrivateKeyPath /inheritance:r /grant:r "*$currentSid`:(R)" | Out-Null
if ($LASTEXITCODE -ne 0) { throw "Could not restrict private-key permissions: $PrivateKeyPath" }
$key = (Resolve-Path -LiteralPath $PrivateKeyPath).Path

$cmdLines = @(
  '@echo off',
  'setlocal',
  ':retry',
  ('"{0}" -o IdentitiesOnly=yes -o PreferredAuthentications=publickey -o BatchMode=yes -o ConnectTimeout=15 -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 -o ServerAliveCountMax=3 -o StrictHostKeyChecking=accept-new -N -L 127.0.0.1:{1}:{2}:{3} -p {4} -i "{5}" {6}@{7}' -f $ssh, $LocalPort, $RemoteGatewayHost, $GatewayPort, $SshPort, $key, $SshUser, $GatewayHost),
  'timeout /t 10 /nobreak >nul',
  'goto retry'
)
Set-Content -LiteralPath $cmdPath -Value $cmdLines -Encoding ASCII

$vbsLines = @(
  'Set shell = CreateObject("WScript.Shell")',
  ('shell.Run "cmd.exe /d /c ""{0}""", 0, False' -f $cmdPath)
)
Set-Content -LiteralPath $vbsPath -Value $vbsLines -Encoding ASCII

$tunnelAction = "`"$wscript`" `"$vbsPath`""
$existingTunnelTask = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if ($existingTunnelTask) {
  $existingTunnelSid = Get-TaskPrincipalSid $existingTunnelTask
  if (-not $existingTunnelSid -or $existingTunnelSid -ne $currentSid) {
    throw "Existing task '$TaskName' belongs to '$($existingTunnelTask.Principal.UserId)', not $currentUser. SYSTEM/other-account tasks are not reused; remove the legacy task from an elevated prompt after confirming it is obsolete."
  }
  & $schtasks /End /TN $TaskName 2>$null | Out-Null
  & $schtasks /Delete /TN $TaskName /F 2>$null | Out-Null
  if ($LASTEXITCODE -ne 0) { throw "Could not remove existing scheduled task $TaskName" }
}
Wait-PortFree $LocalPort
$scheduleArgs = @('/Create','/TN',$TaskName,'/SC','ONLOGON','/DELAY','0000:30','/RU',$TaskUser,'/IT','/RL','LIMITED','/F','/TR',$tunnelAction)
& $schtasks @scheduleArgs | Out-Host
if ($LASTEXITCODE -ne 0) { throw "Could not create scheduled task $TaskName" }
$tunnelTask = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
Assert-TaskRunsAsCurrentUser $tunnelTask $TaskName
$tunnelActionText = ($tunnelTask.Actions | ForEach-Object { "$($_.Execute) $($_.Arguments)" }) -join ' '
if ($tunnelActionText -notmatch [regex]::Escape($vbsPath)) {
  throw "Tunnel task points to an invalid launcher: $tunnelActionText"
}
Set-ReliableTaskSettings $TaskName
if ($LASTEXITCODE -ne 0) { throw "Could not create scheduled task $TaskName" }
& $schtasks /Run /TN $TaskName | Out-Host
if ($LASTEXITCODE -ne 0) { throw "Could not start scheduled task $TaskName" }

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
  $probe = Test-NetConnection -ComputerName 127.0.0.1 -Port $LocalPort -WarningAction SilentlyContinue
  if ($probe.TcpTestSucceeded) { $connected = $true; break }
  Start-Sleep -Seconds 3
}
if (-not $connected) {
  throw "Tunnel is not ready on 127.0.0.1:$LocalPort. Install the printed public key on the Gateway, then rerun this script."
}

if (-not [string]::IsNullOrWhiteSpace($GatewayToken)) {
  $env:OPENCLAW_GATEWAY_TOKEN = $GatewayToken
}
  & $OpenClawPath node install --host 127.0.0.1 --port $LocalPort --display-name $NodeDisplayName --all-commands --auth-from-env --force
if ($LASTEXITCODE -ne 0) { throw 'openclaw node install failed' }

if (-not (Test-Path -LiteralPath $nodeCmdPath -PathType Leaf) -or -not (Test-Path -LiteralPath $nodeVbsPath -PathType Leaf)) {
  throw "OpenClaw did not create its node launcher under $env:USERPROFILE\.openclaw"
}
$nodeText = Get-Content -LiteralPath $nodeCmdPath -Raw
if ($nodeText -notmatch '\bnode\s+run\b') {
  throw "Invalid generated node.cmd: it does not contain 'node run'. Refusing to create a broken node task."
}
$nodeTask = Get-ScheduledTask -TaskName $NodeTaskName -ErrorAction SilentlyContinue
Assert-TaskRunsAsCurrentUser $nodeTask $NodeTaskName
$nodeActionText = ($nodeTask.Actions | ForEach-Object { "$($_.Execute) $($_.Arguments)" }) -join ' '
if ($nodeActionText -notmatch '(?i)\.openclaw\\node\.(vbs|cmd)') {
  throw "OpenClaw created an invalid node task action: $nodeActionText"
}
Set-ReliableTaskSettings $NodeTaskName
& $schtasks /Run /TN $NodeTaskName | Out-Host
if ($LASTEXITCODE -ne 0) { throw "Could not start scheduled task $NodeTaskName" }
Start-Sleep -Seconds 5
& $OpenClawPath node status
Write-Host "Node task uses OpenClaw's generated $nodeVbsPath and runs as $TaskUser at logon (never SYSTEM)."
Write-Host 'It cannot run before logon because the device token belongs to this Windows user profile.'
