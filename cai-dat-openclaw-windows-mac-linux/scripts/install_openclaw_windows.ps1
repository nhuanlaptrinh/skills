param(
  [string]$Token = "chatbot",
  [int]$Port = 18789,
  [string]$Bind = "loopback",
  [ValidateSet("gpt-6.2-sol", "GPT-6.1-terra", "gpt-6.2-astra")]
  [string]$Model = "gpt-6.2-sol",
  [string]$OpenClawVersion = "",
  [switch]$SkipPythonPip,
  [switch]$SkipCodex,
  [switch]$SkipDeepSeek
)

$ErrorActionPreference = "Stop"
$DashboardUrl = "http://127.0.0.1:$Port/"
$MinOpenClawVersion = "2026.10.6"
$OpenClawVersionExplicit = [bool]$OpenClawVersion
if (-not $OpenClawVersion) {
  $OpenClawVersion = if ($env:OPENCLAW_VERSION) { $env:OPENCLAW_VERSION } else { "2026.11.2" }
  $OpenClawVersionExplicit = [bool]$env:OPENCLAW_VERSION
}
$TokenCodexBaseUrl = "https://codex.anhlaptrinh.vn/v1"
$TokenCodexModelId = @{ "gpt-6.2-sol" = "gpt-6.2-sol"; "gpt-6.1-terra" = "GPT-6.1-terra"; "gpt-6.2-astra" = "gpt-6.2-astra" }[$Model.ToLowerInvariant()]
$TokenCodexProviderId = "token-codex"

function Write-Step {
  param([string]$Message)
  Write-Host ""
  Write-Host "==> $Message"
}

function Refresh-Path {
  $machine = [Environment]::GetEnvironmentVariable("Path", "Machine")
  $user = [Environment]::GetEnvironmentVariable("Path", "User")
  $npmBin = Join-Path $env:APPDATA "npm"
  $env:Path = "$machine;$user;$npmBin"
}

function Add-UserPath {
  param([string]$PathToAdd)
  if (-not (Test-Path $PathToAdd)) {
    return
  }
  $current = [Environment]::GetEnvironmentVariable("Path", "User")
  $parts = @()
  if ($current) {
    $parts = $current -split ";" | Where-Object { $_ }
  }
  if ($parts -notcontains $PathToAdd) {
    $updated = (($parts + $PathToAdd) -join ";")
    [Environment]::SetEnvironmentVariable("Path", $updated, "User")
  }
}

function Require-Winget {
  if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
    throw "winget is required. Install App Installer from Microsoft Store, then run this script again."
  }
}

function Ensure-Node {
  Refresh-Path
  $node = Get-Command node -ErrorAction SilentlyContinue
  if ($node) {
    Write-Host "Node found: $(node -v)"
    Write-Host "npm found: $(npm -v)"
    return
  }

  Require-Winget
  Write-Step "Installing Node.js LTS"
  winget install --id OpenJS.NodeJS.LTS --exact --accept-package-agreements --accept-source-agreements --disable-interactivity
  Refresh-Path
  if (-not (Get-Command node -ErrorAction SilentlyContinue)) {
    throw "Node.js was installed but node is still not available in PATH. Open a new PowerShell window and rerun this script."
  }
  Write-Host "Node installed: $(node -v)"
  Write-Host "npm installed: $(npm -v)"
}

function Assert-SupportedNode {
  $env:OPENCLAW_TARGET_VER = $OpenClawVersion
  node -e '
const [major, minor, patch] = process.versions.node.split(".").map(Number);
const m = (process.env.OPENCLAW_TARGET_VER || "").match(/^(\d{4})\.(\d{1,2})\.(\d{1,2})$/);
if (!m) {
  console.error(`Invalid OpenClawVersion "${process.env.OPENCLAW_TARGET_VER}". Expected YYYY.M.D >= 2026.10.6.`);
  process.exit(2);
}
const [, y, mo, d] = m.map(Number);
if (y < 2026 || (y === 2026 && (mo < 10 || (mo === 10 && d < 6)))) {
  console.error(`Unsupported OpenClaw target ${process.env.OPENCLAW_TARGET_VER}. Must be >= 2026.10.6.`);
  process.exit(2);
}
const needs2422 = (y === 2026 && mo === 10);
const supported = needs2422
  ? ((major === 24 && (minor > 22 || (minor === 22 && patch >= 1))) || major > 26 || (major === 26 && (minor > 12 || (minor === 12 && patch >= 1))))
  : ((major === 24 && minor >= 16) || major > 26 || (major === 26 && minor >= 1));
if (!supported) {
  const req = needs2422 ? ">=24.22.1 <25 || >=26.12.1" : ">=24.16.0 <25 || >=26.1.0";
  console.error(`Unsupported Node.js ${process.versions.node}. OpenClaw ${process.env.OPENCLAW_TARGET_VER} requires ${req}. Install a supported Node.js release, then rerun.`);
  process.exit(1);
}
'
  if ($LASTEXITCODE -ne 0) {
    throw "A supported Node.js release and OpenClaw target >= 2026.10.6 are required."
  }
}

function Get-PythonCommand {
  Refresh-Path
  $python = Get-Command python -ErrorAction SilentlyContinue
  if ($python) {
    return "python"
  }
  $py = Get-Command py -ErrorAction SilentlyContinue
  if ($py) {
    return "py -3"
  }
  return $null
}

function Ensure-PythonPip {
  if ($SkipPythonPip) {
    Write-Host "Skipping Python/pip setup."
    return
  }

  $pythonCmd = Get-PythonCommand
  if (-not $pythonCmd) {
    Require-Winget
    Write-Step "Installing Python for pip"
    winget install --id Python.Python.3.12 --exact --accept-package-agreements --accept-source-agreements --disable-interactivity
    Refresh-Path
    $pythonCmd = Get-PythonCommand
  }

  if (-not $pythonCmd) {
    throw "Python was installed but is still not available in PATH. Open a new PowerShell window and rerun this script."
  }

  Write-Step "Ensuring pip"
  Invoke-Expression "$pythonCmd --version"
  Invoke-Expression "$pythonCmd -m ensurepip --upgrade"
  Invoke-Expression "$pythonCmd -m pip install --upgrade pip"
  Invoke-Expression "$pythonCmd -m pip --version"
}

function Test-OpenClawVersionAtLeast {
  param([string]$InstalledRaw, [string]$MinVer)
  if ($InstalledRaw -notmatch '(?:^|\s)(\d{4})\.(\d{1,2})\.(\d{1,2})(?:\s|\(|$)') { return $false }
  $a = @([int]$Matches[1], [int]$Matches[2], [int]$Matches[3])
  if ($MinVer -notmatch '^(\d{4})\.(\d{1,2})\.(\d{1,2})$') { return $false }
  $b = @([int]$Matches[1], [int]$Matches[2], [int]$Matches[3])
  for ($i = 0; $i -lt 3; $i++) {
    if ($a[$i] -gt $b[$i]) { return $true }
    if ($a[$i] -lt $b[$i]) { return $false }
  }
  return $true
}

function Ensure-OpenClaw {
  Refresh-Path
  Add-UserPath (Join-Path $env:APPDATA "npm")
  Refresh-Path

  $needsInstall = $true
  $existingCommand = Get-Command openclaw -ErrorAction SilentlyContinue
  if ($existingCommand) {
    $existingVersion = (& openclaw --version 2>$null | Out-String).Trim()
    if ($LASTEXITCODE -eq 0 -and $existingVersion -match "(^|\s)$([regex]::Escape($OpenClawVersion))(\s|$)") {
      $needsInstall = $false
      Write-Step "OpenClaw CLI $OpenClawVersion already installed"
    } elseif ($LASTEXITCODE -eq 0 -and (-not $OpenClawVersionExplicit) -and (Test-OpenClawVersionAtLeast -InstalledRaw $existingVersion -MinVer $MinOpenClawVersion)) {
      $needsInstall = $false
      Write-Step "OpenClaw CLI ($existingVersion) already satisfies >= $MinOpenClawVersion"
    } else {
      Write-Step "Updating OpenClaw CLI from $existingVersion to $OpenClawVersion"
    }
  } else {
    Write-Step "Installing OpenClaw CLI $OpenClawVersion"
  }

  if ($needsInstall) {
    npm install --engine-strict -g "openclaw@$OpenClawVersion"
    if ($LASTEXITCODE -ne 0) {
      throw "OpenClaw $OpenClawVersion installation failed; stopping before configuration."
    }
  }
  Refresh-Path

  if (-not (Get-Command openclaw -ErrorAction SilentlyContinue)) {
    throw "OpenClaw was installed but openclaw is not available in PATH. Open a new PowerShell window and rerun this script."
  }
  $versionOutput = (openclaw --version | Out-String).Trim()
  if ($LASTEXITCODE -ne 0) {
    throw "Failed to verify openclaw --version."
  }
  if ($OpenClawVersionExplicit -and ($versionOutput -notmatch "(^|\s)$([regex]::Escape($OpenClawVersion))(\s|$)")) {
    throw "Expected OpenClaw $OpenClawVersion; stopping before configuration."
  }
  if (-not (Test-OpenClawVersionAtLeast -InstalledRaw $versionOutput -MinVer $MinOpenClawVersion)) {
    throw "Expected OpenClaw >= $MinOpenClawVersion; stopping before configuration."
  }
  Write-Host $versionOutput
}

function Configure-CodexChatGptLoginPreference {
  Write-Step "Preparing Codex CLI ChatGPT account preference"
  $codexDir = Join-Path $env:USERPROFILE ".codex"
  $configPath = Join-Path $codexDir "config.toml"
  if (-not (Test-Path $codexDir)) {
    New-Item -ItemType Directory -Path $codexDir | Out-Null
  }
  $content = ""
  if (Test-Path $configPath) {
    $content = Get-Content -Raw $configPath
  }
  if ($content -match '(?m)^forced_login_method\\s*=') {
    $content = [regex]::Replace($content, '(?m)^forced_login_method\\s*=.*$', 'forced_login_method = "chatgpt"')
  } else {
    $content = "forced_login_method = `"chatgpt`"`r`n`r`n$content"
  }
  Set-Content -Path $configPath -Value $content -Encoding UTF8
}

function Configure-OpenClaw {
  Write-Step "Configuring OpenClaw local gateway"
  openclaw onboard --non-interactive --accept-risk --mode local --auth-choice skip --skip-channels --skip-search --skip-skills --install-daemon --skip-health --gateway-bind $Bind --gateway-auth token --gateway-port $Port --gateway-token $Token
  openclaw config set gateway.mode local
  openclaw config set gateway.bind $Bind
  openclaw config set gateway.auth.mode token
  openclaw config set gateway.auth.token $Token
  openclaw config set gateway.port $Port --strict-json
  openclaw config validate
}

function Configure-TokenCodex {
  param(
    [string]$ApiKey
  )

  if ([string]::IsNullOrWhiteSpace($ApiKey)) {
    Write-Host "Token Codex API key not found. Set TOKEN_CODEX_API_KEY, then rerun this script."
    return
  }

  Write-Step "Configuring Token Codex as the default OpenClaw model"
  $configPath = Join-Path $env:USERPROFILE ".openclaw\openclaw.json"
  $scriptPath = Join-Path $env:TEMP "configure-token-codex-$PID.js"
  $previousRuntimeKey = $env:TOKEN_CODEX_API_KEY_RUNTIME
  $previousConfigPath = $env:TOKEN_CODEX_CONFIG_PATH
  $previousBaseUrl = $env:TOKEN_CODEX_BASE_URL_RUNTIME
  $previousModelId = $env:TOKEN_CODEX_MODEL_ID_RUNTIME
  $previousProviderId = $env:TOKEN_CODEX_PROVIDER_ID_RUNTIME

  try {
    $env:TOKEN_CODEX_API_KEY_RUNTIME = $ApiKey
    $env:TOKEN_CODEX_CONFIG_PATH = $configPath
    $env:TOKEN_CODEX_BASE_URL_RUNTIME = $TokenCodexBaseUrl
    $env:TOKEN_CODEX_MODEL_ID_RUNTIME = $TokenCodexModelId
    $env:TOKEN_CODEX_PROVIDER_ID_RUNTIME = $TokenCodexProviderId
    @'
const fs = require('fs');

const configPath = process.env.TOKEN_CODEX_CONFIG_PATH;
const apiKey = process.env.TOKEN_CODEX_API_KEY_RUNTIME;
const baseUrl = process.env.TOKEN_CODEX_BASE_URL_RUNTIME;
const modelId = process.env.TOKEN_CODEX_MODEL_ID_RUNTIME;
const providerId = process.env.TOKEN_CODEX_PROVIDER_ID_RUNTIME;
const primaryModel = `${providerId}/${modelId}`;
const modelIds = ['gpt-6.2-sol', 'GPT-6.1-terra', 'gpt-6.2-astra'];
if (!modelIds.includes(modelId)) throw new Error('Unsupported Token Codex model');
const config = JSON.parse(fs.readFileSync(configPath, 'utf8'));

config.agents ??= {};
config.agents.defaults ??= {};
config.agents.defaults.model = { primary: primaryModel };
config.agents.defaults.models ??= {};
config.agents.defaults.models = Object.fromEntries(
  Object.entries(config.agents.defaults.models).filter(([reference]) => !reference.startsWith(`${providerId}/`))
);
for (const supportedModelId of modelIds) {
  config.agents.defaults.models[`${providerId}/${supportedModelId}`] = {};
}
config.models ??= {};
config.models.mode = 'merge';
config.models.providers ??= {};
config.models.providers[providerId] = {
  baseUrl,
  apiKey,
  api: 'openai-completions',
  models: modelIds.map(supportedModelId => ({ id: supportedModelId, name: supportedModelId }))
};

fs.writeFileSync(configPath, `${JSON.stringify(config, null, 2)}\n`);
'@ | Set-Content -Path $scriptPath -Encoding UTF8
    node $scriptPath
    openclaw config validate
    Write-Host "Token Codex configured: $TokenCodexProviderId/$TokenCodexModelId"
  } finally {
    Remove-Item $scriptPath -Force -ErrorAction SilentlyContinue
    $env:TOKEN_CODEX_API_KEY_RUNTIME = $previousRuntimeKey
    $env:TOKEN_CODEX_CONFIG_PATH = $previousConfigPath
    $env:TOKEN_CODEX_BASE_URL_RUNTIME = $previousBaseUrl
    $env:TOKEN_CODEX_MODEL_ID_RUNTIME = $previousModelId
    $env:TOKEN_CODEX_PROVIDER_ID_RUNTIME = $previousProviderId
  }
}

function Configure-CodexAccount {
  if ($SkipCodex) {
    Write-Host "Skipping Codex/OpenAI account notes."
    return
  }

  Write-Step "Codex/OpenAI account login is manual"
  Write-Host "This installer does not install/run Codex login or OpenClaw Codex provider login."
  Write-Host "After install/upgrade, install/open official Codex CLI when ready, then run:"
  Write-Host "  codex logout"
  Write-Host "  codex login"
  Write-Host "For headless/device flow:"
  Write-Host "  codex login --device-auth"
}

function Configure-Providers {
  if (-not $SkipCodex) {
    Configure-CodexAccount
  }


  $tokenCodexApiKey = $env:TOKEN_CODEX_API_KEY
  if ([string]::IsNullOrWhiteSpace($tokenCodexApiKey)) {
    $tokenCodexApiKey = $env:CUSTOM_PROVIDER_API_KEY
  }
  Configure-TokenCodex -ApiKey $tokenCodexApiKey

  openclaw config set gateway.auth.token $Token
  openclaw config validate
}

function Restart-Gateway {
  Write-Step "Restarting OpenClaw Gateway"
  openclaw gateway restart
  Start-Sleep -Seconds 10
  openclaw gateway status
}

Write-Step "OpenClaw Windows classroom installer"
Write-Host "Dashboard will be: $DashboardUrl"
Write-Host "Gateway token will be: $Token"
Write-Host "OpenClaw version will be: $OpenClawVersion"

Ensure-Node
Assert-SupportedNode
Ensure-PythonPip
Ensure-OpenClaw
Configure-CodexChatGptLoginPreference
Configure-OpenClaw
Configure-Providers
Restart-Gateway

Write-Host ""
Write-Host "DONE"
Write-Host "Dashboard: $DashboardUrl"
Write-Host "Token: $Token"
if (-not $SkipCodex) {
  Write-Host "Codex/OpenAI account login is manual:"
  Write-Host "Install/open official Codex CLI, then run: codex login"
}
$finalTokenCodexApiKey = $env:TOKEN_CODEX_API_KEY
if ([string]::IsNullOrWhiteSpace($finalTokenCodexApiKey)) {
  $finalTokenCodexApiKey = $env:CUSTOM_PROVIDER_API_KEY
}
if (-not [string]::IsNullOrWhiteSpace($finalTokenCodexApiKey)) {
  Write-Host "Primary model: $TokenCodexProviderId/$TokenCodexModelId"
  Write-Host "Base URL: $TokenCodexBaseUrl"
}
